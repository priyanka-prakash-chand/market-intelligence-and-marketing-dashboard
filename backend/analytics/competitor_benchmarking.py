"""
ANALYTICAL INSIGHT 4: Competitor Benchmarking
══════════════════════════════════════════════

Multi-dimensional competitor analysis that scores and ranks competitors across:
- Pricing Competitiveness: How each competitor's avg price compares to market
- Market Coverage: Listing volume as a share of total active inventory
- Portfolio Diversity: Property type mix (Shannon entropy of type distribution)
- Freshness: Avg days-on-market (lower = fresher inventory = better score)
- Price Aggressiveness: Frequency and magnitude of price changes
- Area Dominance: How many areas a competitor leads in

Each dimension yields a 0–100 score.  The weighted composite produces an
overall "Benchmark Score" that ranks competitors against each other.
"""

import logging
import math
from collections import Counter
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from models import Competitor, Listing, PriceHistory

logger = logging.getLogger(__name__)


class CompetitorBenchmarking:
    """Scores and ranks competitors across multiple performance dimensions."""

    WEIGHTS = {
        "pricing_competitiveness": 0.20,
        "market_coverage": 0.20,
        "portfolio_diversity": 0.15,
        "freshness": 0.15,
        "price_aggressiveness": 0.15,
        "area_dominance": 0.15,
    }

    def __init__(self, db: Session):
        self.db = db

    # ── Public API ─────────────────────────────────────────────────────────

    def get_full_benchmark(
        self, area: Optional[str] = None
    ) -> Dict:
        """
        Compute a full benchmark report for all active competitors.

        Returns ranked list with per-dimension scores and composite.
        """
        competitors = (
            self.db.query(Competitor)
            .filter(Competitor.is_active == True)
            .all()
        )
        if not competitors:
            return {"competitors": [], "market_summary": {}}

        # Gather global stats for normalisation
        global_stats = self._gather_global_stats(area)

        results = []
        for comp in competitors:
            scores = self._score_competitor(comp, global_stats, area)
            composite = sum(
                scores[dim]["score"] * weight
                for dim, weight in self.WEIGHTS.items()
            )
            composite = max(0, min(100, composite))

            results.append({
                "competitor_id": comp.id,
                "competitor_name": comp.name,
                "market_share_pct": comp.market_share_pct,
                "benchmark_score": round(composite, 1),
                "dimensions": {
                    dim: {
                        "score": round(scores[dim]["score"], 1),
                        "weight": weight,
                        "contribution": round(scores[dim]["score"] * weight, 1),
                        "detail": scores[dim].get("detail", ""),
                    }
                    for dim, weight in self.WEIGHTS.items()
                },
            })

        # Rank
        results.sort(key=lambda r: r["benchmark_score"], reverse=True)
        for rank, r in enumerate(results, 1):
            r["rank"] = rank

        return {
            "area_filter": area,
            "competitors": results,
            "market_summary": global_stats,
        }

    def get_head_to_head(
        self, competitor_a_id: int, competitor_b_id: int, area: Optional[str] = None
    ) -> Dict:
        """Compare two specific competitors side-by-side."""
        comp_a = self.db.query(Competitor).get(competitor_a_id)
        comp_b = self.db.query(Competitor).get(competitor_b_id)
        if not comp_a or not comp_b:
            return {"error": "One or both competitors not found"}

        global_stats = self._gather_global_stats(area)
        scores_a = self._score_competitor(comp_a, global_stats, area)
        scores_b = self._score_competitor(comp_b, global_stats, area)

        comparison = {}
        for dim in self.WEIGHTS:
            sa = scores_a[dim]["score"]
            sb = scores_b[dim]["score"]
            comparison[dim] = {
                comp_a.name: round(sa, 1),
                comp_b.name: round(sb, 1),
                "leader": comp_a.name if sa >= sb else comp_b.name,
                "gap": round(abs(sa - sb), 1),
            }

        total_a = sum(scores_a[d]["score"] * self.WEIGHTS[d] for d in self.WEIGHTS)
        total_b = sum(scores_b[d]["score"] * self.WEIGHTS[d] for d in self.WEIGHTS)

        return {
            "area_filter": area,
            "competitor_a": {"id": comp_a.id, "name": comp_a.name, "total": round(total_a, 1)},
            "competitor_b": {"id": comp_b.id, "name": comp_b.name, "total": round(total_b, 1)},
            "dimensions": comparison,
            "overall_leader": comp_a.name if total_a >= total_b else comp_b.name,
        }

    # ── Global Stats ───────────────────────────────────────────────────────

    def _gather_global_stats(self, area: Optional[str]) -> Dict:
        """Compute market-wide statistics used for normalisation."""
        base = self.db.query(Listing).filter(Listing.status == "active", Listing.price > 0)
        if area:
            base = base.filter(Listing.area == area)

        total_active = base.count() or 1
        market_avg_price = self.db.query(func.avg(Listing.price)).filter(
            Listing.status == "active", Listing.price > 0,
            *([Listing.area == area] if area else []),
        ).scalar() or 1
        market_avg_dom = self.db.query(func.avg(Listing.days_on_market)).filter(
            Listing.status == "active",
            *([Listing.area == area] if area else []),
        ).scalar() or 60

        return {
            "total_active": total_active,
            "market_avg_price": round(market_avg_price, 2),
            "market_avg_dom": round(market_avg_dom, 1),
        }

    # ── Per-Competitor Scoring ─────────────────────────────────────────────

    def _score_competitor(
        self, comp: Competitor, global_stats: Dict, area: Optional[str]
    ) -> Dict:
        """Score a single competitor across all dimensions."""
        filters = [Listing.competitor_id == comp.id, Listing.status == "active"]
        if area:
            filters.append(Listing.area == area)

        listings = self.db.query(Listing).filter(*filters).all()

        return {
            "pricing_competitiveness": self._score_pricing(
                listings, global_stats["market_avg_price"]
            ),
            "market_coverage": self._score_coverage(
                len(listings), global_stats["total_active"]
            ),
            "portfolio_diversity": self._score_diversity(listings),
            "freshness": self._score_freshness(
                listings, global_stats["market_avg_dom"]
            ),
            "price_aggressiveness": self._score_aggressiveness(comp.id),
            "area_dominance": self._score_area_dominance(comp.id),
        }

    # ── Dimension scorers ──────────────────────────────────────────────────

    @staticmethod
    def _score_pricing(listings: List[Listing], market_avg: float) -> Dict:
        """
        How competitive is the pricing?
        Closer to market avg = higher score (not too cheap, not too expensive).
        Within ±10% of market avg → 80–100.
        """
        if not listings or market_avg <= 0:
            return {"score": 50.0, "detail": "No listings"}

        comp_avg = sum(l.price for l in listings if l.price) / max(len(listings), 1)
        deviation_pct = abs(comp_avg - market_avg) / market_avg * 100

        # 0% deviation → 100, 50%+ → 0
        score = max(0, 100 - deviation_pct * 2)
        return {
            "score": score,
            "detail": f"Avg ${comp_avg:,.0f} vs market ${market_avg:,.0f} ({deviation_pct:+.1f}% deviation)",
        }

    @staticmethod
    def _score_coverage(listing_count: int, total_active: int) -> Dict:
        """Market share by listing volume.  Top share → 100."""
        share = (listing_count / total_active * 100) if total_active > 0 else 0
        # Normalize: 25%+ share → 100
        score = min(100, share * 4)
        return {
            "score": score,
            "detail": f"{listing_count} listings ({share:.1f}% of market)",
        }

    @staticmethod
    def _score_diversity(listings: List[Listing]) -> Dict:
        """Shannon entropy of property type distribution → 0-100."""
        if not listings:
            return {"score": 0.0, "detail": "No listings"}

        type_counts = Counter(l.property_type or "other" for l in listings)
        total = sum(type_counts.values())
        probs = [c / total for c in type_counts.values()]

        entropy = -sum(p * math.log2(p) for p in probs if p > 0)
        # Max entropy for 4 types = log2(4) = 2.0
        max_entropy = math.log2(max(len(type_counts), 2))
        normalised = entropy / max_entropy if max_entropy > 0 else 0

        score = normalised * 100
        types_str = ", ".join(f"{t}: {c}" for t, c in type_counts.most_common(4))
        return {
            "score": score,
            "detail": f"Types: {types_str} (entropy {entropy:.2f})",
        }

    @staticmethod
    def _score_freshness(listings: List[Listing], market_avg_dom: float) -> Dict:
        """Lower avg DOM than market = fresher inventory = higher score."""
        if not listings:
            return {"score": 50.0, "detail": "No listings"}

        avg_dom = sum(l.days_on_market or 0 for l in listings) / len(listings)

        if market_avg_dom <= 0:
            return {"score": 50.0, "detail": f"Avg DOM {avg_dom:.0f}d"}

        # If avg_dom == 0 → 100, avg_dom == 2×market → 0
        ratio = avg_dom / market_avg_dom
        score = max(0, min(100, (2 - ratio) * 50))
        return {
            "score": score,
            "detail": f"Avg DOM {avg_dom:.0f}d vs market {market_avg_dom:.0f}d",
        }

    def _score_aggressiveness(self, competitor_id: int) -> Dict:
        """Frequency of price changes in last 30 days."""
        cutoff = datetime.utcnow() - timedelta(days=30)

        total_listings = self.db.query(func.count(Listing.id)).filter(
            Listing.competitor_id == competitor_id,
            Listing.status == "active",
        ).scalar() or 1

        price_changes = (
            self.db.query(func.count(PriceHistory.id))
            .join(Listing)
            .filter(
                Listing.competitor_id == competitor_id,
                PriceHistory.recorded_at >= cutoff,
                func.abs(PriceHistory.price_change_pct) > 0.5,
            )
            .scalar() or 0
        )

        ratio = price_changes / total_listings
        # 1+ change per listing → 100
        score = min(100, ratio * 100)
        return {
            "score": score,
            "detail": f"{price_changes} price adjustments across {total_listings} listings",
        }

    def _score_area_dominance(self, competitor_id: int) -> Dict:
        """In how many areas does this competitor have the most listings?"""
        areas = [a[0] for a in self.db.query(Listing.area).distinct().all() if a[0]]
        if not areas:
            return {"score": 0.0, "detail": "No areas"}

        dominated = 0
        for area in areas:
            # Count per competitor in this area
            top = (
                self.db.query(Listing.competitor_id, func.count(Listing.id).label("cnt"))
                .filter(Listing.area == area, Listing.status == "active")
                .group_by(Listing.competitor_id)
                .order_by(func.count(Listing.id).desc())
                .first()
            )
            if top and top[0] == competitor_id:
                dominated += 1

        score = (dominated / len(areas)) * 100 if areas else 0
        return {
            "score": score,
            "detail": f"Leads in {dominated}/{len(areas)} areas",
        }

