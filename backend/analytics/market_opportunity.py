"""
ANALYTICAL INSIGHT 6: Market Opportunity Scorer
════════════════════════════════════════════════

Identifies under-served or under-valued market segments where
opportunity exists.  Combines supply/demand signals into a composite
"Opportunity Score" (0–100) per area × property-type segment.

Signals (each 0–100, then weighted):
─────────────────────────────────────
1. Supply Gap (25%):  Low inventory relative to demand proxies
     → Fewer active listings + high sold rate = supply gap
2. Price Momentum (20%):  Recent price appreciation (rising = opportunity)
3. Low Competition (20%):  Fewer competitors active in this segment
4. High Absorption (15%):  Listings selling quickly
5. Positive Sentiment (10%):  Social + news sentiment trending up
6. Under-Valuation (10%):  Price-per-sqft below market average

Scoring:
  0–30   → Low opportunity (saturated or declining)
  31–50  → Moderate
  51–70  → Good opportunity
  71–100 → Strong opportunity (high demand, low supply, rising prices)
"""

import logging
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from models import Listing, Competitor, NewsArticle, SocialMediaPost

logger = logging.getLogger(__name__)

OPPORTUNITY_LABELS = [
    (30, "Low"), (50, "Moderate"), (70, "Good"), (100, "Strong"),
]


def get_opportunity_label(score: float) -> str:
    for threshold, label in OPPORTUNITY_LABELS:
        if score <= threshold:
            return label
    return "Strong"


class MarketOpportunityScorer:
    """Identifies high-opportunity market segments."""

    WEIGHTS = {
        "supply_gap": 0.25,
        "price_momentum": 0.20,
        "low_competition": 0.20,
        "high_absorption": 0.15,
        "positive_sentiment": 0.10,
        "under_valuation": 0.10,
    }

    def __init__(self, db: Session):
        self.db = db

    # ── Public API ─────────────────────────────────────────────────────────

    def score_all_segments(self) -> Dict:
        """
        Score every area × property_type segment.

        Returns ranked list of segments with composite opportunity score.
        """
        areas = [a[0] for a in self.db.query(Listing.area).distinct().all() if a[0]]
        prop_types = [
            t[0] for t in self.db.query(Listing.property_type).distinct().all() if t[0]
        ]

        # Pre-compute global stats
        global_stats = self._global_stats()

        segments = []
        for area in areas:
            for ptype in prop_types:
                seg = self._score_segment(area, ptype, global_stats)
                if seg:
                    segments.append(seg)

        segments.sort(key=lambda s: s["opportunity_score"], reverse=True)

        # Also compute area-level summaries
        area_scores = self._aggregate_area_scores(segments)

        return {
            "segments": segments,
            "top_opportunities": segments[:10],
            "area_scores": area_scores,
        }

    def score_area(self, area: str) -> Dict:
        """Score all property-type segments within one area."""
        prop_types = [
            t[0] for t in
            self.db.query(Listing.property_type).filter(
                Listing.area == area
            ).distinct().all() if t[0]
        ]
        global_stats = self._global_stats()

        segments = []
        for ptype in prop_types:
            seg = self._score_segment(area, ptype, global_stats)
            if seg:
                segments.append(seg)

        segments.sort(key=lambda s: s["opportunity_score"], reverse=True)

        # Area-level composite
        avg_score = (
            sum(s["opportunity_score"] for s in segments) / len(segments)
            if segments else 0
        )

        return {
            "area": area,
            "area_opportunity_score": round(avg_score, 1),
            "area_label": get_opportunity_label(avg_score),
            "segments": segments,
        }

    # ── Global Stats ───────────────────────────────────────────────────────

    def _global_stats(self) -> Dict:
        """Market-wide stats for normalisation."""
        total_active = self.db.query(func.count(Listing.id)).filter(
            Listing.status == "active"
        ).scalar() or 1

        total_competitors = self.db.query(func.count(Competitor.id)).filter(
            Competitor.is_active == True
        ).scalar() or 1

        market_avg_ppsf = self.db.query(func.avg(Listing.price_per_sqft)).filter(
            Listing.status == "active",
            Listing.price_per_sqft > 0,
        ).scalar() or 1

        return {
            "total_active": total_active,
            "total_competitors": total_competitors,
            "market_avg_ppsf": round(market_avg_ppsf, 2),
        }

    # ── Segment Scoring ────────────────────────────────────────────────────

    def _score_segment(
        self, area: str, ptype: str, global_stats: Dict
    ) -> Optional[Dict]:
        """Score a single area × property_type segment."""
        active = self.db.query(func.count(Listing.id)).filter(
            Listing.area == area,
            Listing.property_type == ptype,
            Listing.status == "active",
        ).scalar() or 0

        # Skip segments with no presence at all
        total_ever = self.db.query(func.count(Listing.id)).filter(
            Listing.area == area,
            Listing.property_type == ptype,
        ).scalar() or 0
        if total_ever == 0:
            return None

        scores = {
            "supply_gap": self._calc_supply_gap(area, ptype, global_stats),
            "price_momentum": self._calc_price_momentum(area, ptype),
            "low_competition": self._calc_low_competition(area, ptype, global_stats),
            "high_absorption": self._calc_absorption(area, ptype),
            "positive_sentiment": self._calc_sentiment(area),
            "under_valuation": self._calc_undervaluation(area, ptype, global_stats),
        }

        composite = sum(
            scores[dim] * self.WEIGHTS[dim] for dim in self.WEIGHTS
        )
        composite = max(0, min(100, composite))

        return {
            "area": area,
            "property_type": ptype,
            "active_listings": active,
            "opportunity_score": round(composite, 1),
            "label": get_opportunity_label(composite),
            "components": {
                dim: {
                    "score": round(scores[dim], 1),
                    "weight": self.WEIGHTS[dim],
                    "contribution": round(scores[dim] * self.WEIGHTS[dim], 1),
                }
                for dim in self.WEIGHTS
            },
        }

    # ── Component Calculators ──────────────────────────────────────────────

    def _calc_supply_gap(
        self, area: str, ptype: str, global_stats: Dict
    ) -> float:
        """Low active inventory + high sold count → supply gap → opportunity."""
        active = self.db.query(func.count(Listing.id)).filter(
            Listing.area == area,
            Listing.property_type == ptype,
            Listing.status == "active",
        ).scalar() or 0

        month_ago = datetime.utcnow() - timedelta(days=30)
        sold = self.db.query(func.count(Listing.id)).filter(
            Listing.area == area,
            Listing.property_type == ptype,
            Listing.status == "sold",
            Listing.sold_at >= month_ago,
        ).scalar() or 0

        # Ratio of sold-to-active; high ratio = demand outstrips supply
        if active == 0:
            return 80.0 if sold > 0 else 30.0
        ratio = sold / active
        # ratio ≥ 0.5 → 100, ratio 0 → 20
        score = min(100, 20 + ratio * 160)
        return score

    def _calc_price_momentum(self, area: str, ptype: str) -> float:
        """Rising prices in this segment → opportunity score."""
        cutoff = datetime.utcnow() - timedelta(days=30)
        prices = (
            self.db.query(Listing.price, Listing.listed_at)
            .filter(
                Listing.area == area,
                Listing.property_type == ptype,
                Listing.price > 0,
                Listing.listed_at >= cutoff,
            )
            .order_by(Listing.listed_at)
            .all()
        )
        if len(prices) < 2:
            return 50.0

        third = max(len(prices) // 3, 1)
        early_avg = sum(p[0] for p in prices[:third]) / third
        late_avg = sum(p[0] for p in prices[-third:]) / third

        if early_avg <= 0:
            return 50.0
        change_pct = ((late_avg - early_avg) / early_avg) * 100
        # Map: -10% → 0, 0% → 50, +10% → 100
        score = 50 + change_pct * 5
        return max(0, min(100, score))

    def _calc_low_competition(
        self, area: str, ptype: str, global_stats: Dict
    ) -> float:
        """Fewer competitors in this segment → higher opportunity."""
        competitor_count = (
            self.db.query(func.count(func.distinct(Listing.competitor_id)))
            .filter(
                Listing.area == area,
                Listing.property_type == ptype,
                Listing.status == "active",
            )
            .scalar() or 0
        )

        total = global_stats["total_competitors"]
        if total <= 0:
            return 50.0

        penetration = competitor_count / total
        # Low penetration → high score: 0% → 100, 100% → 0
        score = (1 - penetration) * 100
        return max(0, min(100, score))

    def _calc_absorption(self, area: str, ptype: str) -> float:
        """High absorption rate → strong demand → opportunity."""
        active = self.db.query(func.count(Listing.id)).filter(
            Listing.area == area,
            Listing.property_type == ptype,
            Listing.status == "active",
        ).scalar() or 1

        month_ago = datetime.utcnow() - timedelta(days=30)
        sold = self.db.query(func.count(Listing.id)).filter(
            Listing.area == area,
            Listing.property_type == ptype,
            Listing.status == "sold",
            Listing.sold_at >= month_ago,
        ).scalar() or 0

        rate = sold / active
        # rate 0 → 0, 0.25 → 50, 0.5+ → 100
        score = min(100, rate * 200)
        return max(0, score)

    def _calc_sentiment(self, area: str) -> float:
        """Combined social + news sentiment for the area."""
        week = datetime.utcnow() - timedelta(days=7)

        social_avg = self.db.query(func.avg(SocialMediaPost.sentiment_score)).filter(
            SocialMediaPost.area == area,
            SocialMediaPost.collected_at >= week,
        ).scalar()

        news_avg = self.db.query(func.avg(NewsArticle.sentiment_score)).filter(
            NewsArticle.area == area,
            NewsArticle.collected_at >= week,
        ).scalar()

        # Average the two (both on -1 to +1 scale), map to 0–100
        values = [v for v in [social_avg, news_avg] if v is not None]
        if not values:
            return 50.0
        combined = sum(values) / len(values)
        score = (combined + 1) * 50  # -1→0, 0→50, +1→100
        return max(0, min(100, score))

    def _calc_undervaluation(
        self, area: str, ptype: str, global_stats: Dict
    ) -> float:
        """Segment price-per-sqft below market avg → undervalued → opportunity."""
        seg_ppsf = self.db.query(func.avg(Listing.price_per_sqft)).filter(
            Listing.area == area,
            Listing.property_type == ptype,
            Listing.status == "active",
            Listing.price_per_sqft > 0,
        ).scalar()

        if not seg_ppsf or global_stats["market_avg_ppsf"] <= 0:
            return 50.0

        ratio = seg_ppsf / global_stats["market_avg_ppsf"]
        # ratio < 1 → undervalued → high score; ratio > 1 → overvalued → low
        # 0.5 → 100, 1.0 → 50, 1.5 → 0
        score = max(0, min(100, (1.5 - ratio) * 100))
        return score

    # ── Aggregation ────────────────────────────────────────────────────────

    @staticmethod
    def _aggregate_area_scores(segments: List[Dict]) -> List[Dict]:
        """Average segment scores per area."""
        area_buckets: Dict[str, List[float]] = defaultdict(list)
        for seg in segments:
            area_buckets[seg["area"]].append(seg["opportunity_score"])

        results = []
        for area, scores in area_buckets.items():
            avg = sum(scores) / len(scores)
            results.append({
                "area": area,
                "opportunity_score": round(avg, 1),
                "label": get_opportunity_label(avg),
                "segment_count": len(scores),
            })
        return sorted(results, key=lambda r: r["opportunity_score"], reverse=True)

