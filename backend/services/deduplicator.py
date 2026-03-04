"""
Deduplication Service.

Deduplication Strategy:
──────────────────────
1. Exact Match: SHA-256 content hash (source + external_id)
   - O(1) lookup via database index
   - Catches identical records from the same source

2. Fuzzy Match: Jaccard similarity on title + address tokens
   - Threshold: 0.85 (configurable)
   - Catches cross-source duplicates with slight variations

3. Temporal Window: Records within 24h of first_seen are considered
   duplicates if they match on key fields
   - Prevents re-ingesting recently processed records

4. Merge Strategy:
   - Keep the earliest record as the "canonical" entry
   - Update mutable fields (price, status, days_on_market) from newer records
   - Track price changes in PriceHistory table
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy.orm import Session

from models import Listing, PriceHistory

logger = logging.getLogger(__name__)


class Deduplicator:
    """Handles detection and resolution of duplicate records."""

    FUZZY_THRESHOLD = 0.85
    TEMPORAL_WINDOW_HOURS = 24

    def __init__(self, db: Session):
        self.db = db

    # ── Exact Hash Dedup ──────────────────────────────────────────────────

    def find_exact_duplicate(self, content_hash: str) -> Optional[Listing]:
        """Look up existing listing by content hash."""
        return self.db.query(Listing).filter(
            Listing.content_hash == content_hash
        ).first()

    def check_batch_hashes(self, hashes: List[str]) -> Set[str]:
        """Return set of content_hashes that already exist in DB."""
        existing = self.db.query(Listing.content_hash).filter(
            Listing.content_hash.in_(hashes)
        ).all()
        return {row[0] for row in existing}

    # ── Fuzzy Dedup ───────────────────────────────────────────────────────

    @staticmethod
    def jaccard_similarity(text_a: str, text_b: str) -> float:
        """Compute Jaccard similarity between two text strings."""
        tokens_a = set(text_a.lower().split())
        tokens_b = set(text_b.lower().split())
        if not tokens_a or not tokens_b:
            return 0.0
        intersection = tokens_a & tokens_b
        union = tokens_a | tokens_b
        return len(intersection) / len(union)

    def find_fuzzy_duplicate(
        self, title: str, address: str, area: str
    ) -> Optional[Listing]:
        """Find potential fuzzy duplicates within the same area."""
        candidates = self.db.query(Listing).filter(
            Listing.area == area,
            Listing.first_seen >= datetime.utcnow() - timedelta(
                hours=self.TEMPORAL_WINDOW_HOURS
            ),
        ).all()

        combined_new = f"{title} {address}"
        for candidate in candidates:
            combined_existing = f"{candidate.title} {candidate.address or ''}"
            similarity = self.jaccard_similarity(combined_new, combined_existing)
            if similarity >= self.FUZZY_THRESHOLD:
                logger.info(
                    f"Fuzzy duplicate found (sim={similarity:.2f}): "
                    f"'{title}' ≈ '{candidate.title}'"
                )
                return candidate
        return None

    # ── Merge Strategy ────────────────────────────────────────────────────

    def merge_or_insert(
        self, record: Dict, competitor_id: int
    ) -> Tuple[Listing, bool]:
        """
        Attempt to merge with existing record or insert new.
        Returns (listing, is_new).
        """
        content_hash = record.get("content_hash", "")

        # 1. Check exact duplicate
        existing = self.find_exact_duplicate(content_hash)
        if existing:
            updated = self._merge_into_existing(existing, record)
            return updated, False

        # 2. Check fuzzy duplicate
        fuzzy_match = self.find_fuzzy_duplicate(
            record.get("title", ""),
            record.get("address", ""),
            record.get("area", ""),
        )
        if fuzzy_match:
            updated = self._merge_into_existing(fuzzy_match, record)
            return updated, False

        # 3. Insert new
        listing = Listing(
            competitor_id=competitor_id,
            external_id=record.get("external_id"),
            content_hash=content_hash,
            title=record.get("title", ""),
            description=record.get("description"),
            address=record.get("address"),
            area=record.get("area", "Unknown"),
            city=record.get("city"),
            state=record.get("state"),
            zip_code=record.get("zip_code"),
            property_type=record.get("property_type"),
            bedrooms=record.get("bedrooms"),
            bathrooms=record.get("bathrooms"),
            sqft=record.get("sqft"),
            price=record.get("price", 0),
            price_per_sqft=record.get("price_per_sqft"),
            status=record.get("status", "active"),
            days_on_market=record.get("days_on_market", 0),
            listed_at=record.get("listed_at"),
            source_url=record.get("source_url"),
        )
        self.db.add(listing)
        self.db.flush()

        # Record initial price
        if listing.price:
            ph = PriceHistory(listing_id=listing.id, price=listing.price)
            self.db.add(ph)

        return listing, True

    def _merge_into_existing(self, existing: Listing, new_data: Dict) -> Listing:
        """Update mutable fields on existing record from newer data."""
        old_price = existing.price
        new_price = new_data.get("price", old_price)

        # Update fields
        existing.status = new_data.get("status", existing.status)
        existing.days_on_market = new_data.get("days_on_market", existing.days_on_market)
        existing.last_seen = datetime.utcnow()

        # Track price change
        if new_price and old_price and abs(new_price - old_price) > 0.01:
            change_pct = ((new_price - old_price) / old_price) * 100
            existing.price = new_price
            existing.price_per_sqft = (
                round(new_price / existing.sqft, 2) if existing.sqft else None
            )
            ph = PriceHistory(
                listing_id=existing.id,
                price=new_price,
                price_change_pct=round(change_pct, 2),
            )
            self.db.add(ph)
            logger.info(
                f"Price updated for listing {existing.id}: "
                f"${old_price:,.0f} → ${new_price:,.0f} ({change_pct:+.1f}%)"
            )

        return existing

