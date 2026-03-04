"""
Competitor Listings Collector.

Collects property/product listings from competitor websites.
In production, this would use HTTP requests + HTML parsing (BeautifulSoup/Scrapy)
or official APIs. Here we provide the full framework with simulated data.

Update Frequency: Every 1 hour
Normalization: Prices → USD, addresses → standardised format, types → canonical taxonomy
"""

import logging
import random
from datetime import datetime, timedelta
from typing import Any, Dict, List

from collectors.base import BaseCollector

logger = logging.getLogger(__name__)

# Canonical property type mapping
PROPERTY_TYPE_MAP = {
    "apt": "apartment", "apartment": "apartment", "flat": "apartment",
    "house": "house", "single family": "house", "sfh": "house",
    "condo": "condo", "condominium": "condo",
    "townhouse": "townhouse", "townhome": "townhouse", "th": "townhouse",
    "commercial": "commercial", "office": "commercial", "retail": "commercial",
    "land": "land", "lot": "land", "vacant": "land",
}


class ListingsCollector(BaseCollector):
    """Collects competitor property listings."""

    def __init__(self):
        super().__init__("ListingsCollector")
        self.sources = [
            {"name": "CompetitorAPI_A", "type": "api"},
            {"name": "CompetitorSite_B", "type": "scrape"},
            {"name": "CompetitorFeed_C", "type": "feed"},
        ]

    def collect(self) -> List[Dict[str, Any]]:
        """
        Collect raw listing data from all configured sources.

        In production, each source would have its own adapter:
        - API sources: authenticated REST calls with pagination
        - Scrape sources: HTTP GET + BeautifulSoup/Scrapy parsing
        - Feed sources: RSS/Atom feed parsing

        Anti-scraping measures from BaseCollector are applied per request.
        """
        all_records = []
        for source in self.sources:
            try:
                self._smart_delay()  # Respect rate limits
                self._maybe_rotate_session()

                # In production: actual HTTP request here
                # records = self._fetch_from_source(source)
                records = self._simulate_source_data(source)
                all_records.extend(records)
                logger.info(f"Collected {len(records)} from {source['name']}")
            except Exception as e:
                logger.error(f"Error collecting from {source['name']}: {e}")
        return all_records

    def transform(self, raw_records: List[Dict]) -> List[Dict]:
        """Normalise raw records into canonical listing schema."""
        normalised = []
        for raw in raw_records:
            try:
                prop_type = self._normalise_property_type(raw.get("type", ""))
                price = self._normalise_price(raw.get("price", 0))
                sqft = raw.get("sqft") or raw.get("square_feet") or raw.get("area_sqft")

                record = {
                    "external_id": str(raw.get("id", "")),
                    "source": raw.get("source", "unknown"),
                    "content_hash": self.compute_content_hash(
                        raw.get("source", ""), str(raw.get("id", ""))
                    ),
                    "title": self._clean_text(raw.get("title", "")),
                    "description": self._clean_text(raw.get("description", "")),
                    "address": self._normalise_address(raw.get("address", "")),
                    "area": raw.get("area", "").strip().title(),
                    "city": raw.get("city", "").strip().title(),
                    "state": raw.get("state", "").strip().upper(),
                    "zip_code": str(raw.get("zip", "")).strip(),
                    "property_type": prop_type,
                    "bedrooms": raw.get("bedrooms"),
                    "bathrooms": raw.get("bathrooms"),
                    "sqft": float(sqft) if sqft else None,
                    "price": price,
                    "price_per_sqft": round(price / sqft, 2) if sqft and price else None,
                    "status": raw.get("status", "active").lower(),
                    "days_on_market": raw.get("dom", 0),
                    "listed_at": raw.get("listed_at"),
                    "source_url": raw.get("url", ""),
                }
                normalised.append(record)
            except Exception as e:
                logger.warning(f"Failed to normalise record: {e}")
        return normalised

    # ── Normalisation helpers ─────────────────────────────────────────────

    @staticmethod
    def _normalise_property_type(raw_type: str) -> str:
        key = raw_type.lower().strip()
        return PROPERTY_TYPE_MAP.get(key, "other")

    @staticmethod
    def _normalise_price(raw_price) -> float:
        if isinstance(raw_price, str):
            raw_price = raw_price.replace("$", "").replace(",", "").strip()
        return float(raw_price) if raw_price else 0.0

    @staticmethod
    def _normalise_address(addr: str) -> str:
        """Basic address standardisation."""
        replacements = {
            " st ": " Street ", " st.": " Street",
            " ave ": " Avenue ", " ave.": " Avenue",
            " blvd ": " Boulevard ", " blvd.": " Boulevard",
            " dr ": " Drive ", " dr.": " Drive",
            " ln ": " Lane ", " ln.": " Lane",
            " rd ": " Road ", " rd.": " Road",
        }
        normalised = f" {addr.strip()} "
        for abbr, full in replacements.items():
            normalised = normalised.replace(abbr, full)
        return normalised.strip().title()

    @staticmethod
    def _clean_text(text: str) -> str:
        return " ".join(text.strip().split())

    # ── Simulation (replaced by real HTTP in production) ──────────────────

    def _simulate_source_data(self, source: Dict) -> List[Dict]:
        """Generate realistic sample data for demonstration."""
        areas = ["Downtown", "Midtown", "Uptown", "Westside", "Eastside",
                 "Suburbia Heights", "Lakefront", "Tech District"]
        types = ["apartment", "house", "condo", "townhouse"]
        statuses = ["active", "active", "active", "pending", "sold"]

        records = []
        for i in range(random.randint(5, 15)):
            area = random.choice(areas)
            prop_type = random.choice(types)
            sqft = random.randint(600, 4000)
            price = sqft * random.uniform(150, 600)
            records.append({
                "id": f"{source['name']}_{random.randint(10000, 99999)}",
                "source": source["name"],
                "title": f"{random.choice(['Stunning', 'Spacious', 'Modern', 'Charming', 'Luxury'])} "
                         f"{prop_type.title()} in {area}",
                "description": f"Beautiful {prop_type} with great amenities.",
                "address": f"{random.randint(100, 9999)} {random.choice(['Main', 'Oak', 'Pine', 'Elm', 'Cedar'])} St",
                "area": area,
                "city": "Metropolis",
                "state": "CA",
                "zip": f"9{random.randint(1000, 9999)}",
                "type": prop_type,
                "bedrooms": random.randint(1, 5),
                "bathrooms": random.choice([1, 1.5, 2, 2.5, 3]),
                "sqft": sqft,
                "price": round(price, -2),
                "status": random.choice(statuses),
                "dom": random.randint(0, 120),
                "listed_at": (datetime.utcnow() - timedelta(days=random.randint(0, 120))).isoformat(),
                "url": f"https://{source['name'].lower()}.example.com/listing/{i}",
            })
        return records

