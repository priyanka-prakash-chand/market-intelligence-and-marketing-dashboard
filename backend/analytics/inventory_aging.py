"""
ANALYTICAL INSIGHT 5: Inventory Aging Analysis
═══════════════════════════════════════════════

Analyses how long properties sit on the market, segmented by area,
property type, and price bracket.

Key Metrics:
────────────
1. Aging Distribution: Bucket listings into aging bands
     (0–7d, 8–14d, 15–30d, 31–60d, 61–90d, 90d+)
2. Stale Inventory Rate: % of active listings older than 60 days
3. Average & Median DOM by segment (area, property type, price band)
4. Turnover Speed: Days from listed → sold/pending (for closed deals)
5. At-Risk Listings: Active listings aging faster than area average
6. Freshness Trend: Is new inventory replacing stale stock over time?

Why It Matters:
  High stale-inventory signals an over-supplied or mis-priced market.
  Low DOM with high volume signals strong demand.
  Identifying at-risk listings helps focus repricing recommendations.
"""

import logging
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import func, case
from sqlalchemy.orm import Session

from models import Listing

logger = logging.getLogger(__name__)

# Aging bands in days
AGING_BANDS = [
    (0, 7, "0–7 days"),
    (8, 14, "8–14 days"),
    (15, 30, "15–30 days"),
    (31, 60, "31–60 days"),
    (61, 90, "61–90 days"),
    (91, 9999, "90+ days"),
]

PRICE_BRACKETS = [
    (0, 300_000, "Under $300K"),
    (300_000, 500_000, "$300K–$500K"),
    (500_000, 750_000, "$500K–$750K"),
    (750_000, 1_000_000, "$750K–$1M"),
    (1_000_000, float("inf"), "$1M+"),
]


class InventoryAging:
    """Analyses days-on-market distribution and stale inventory."""

    STALE_THRESHOLD_DAYS = 60

    def __init__(self, db: Session):
        self.db = db

    # ── Public API ─────────────────────────────────────────────────────────

    def get_aging_overview(self, area: Optional[str] = None) -> Dict:
        """
        Full aging analysis for active inventory.

        Returns:
          - aging_distribution: count per band
          - stale_inventory_rate: % listings > threshold days
          - summary_stats: avg, median, min, max DOM
          - by_property_type: breakdown per type
          - by_price_bracket: breakdown per price range
          - at_risk_listings: listings significantly above area avg DOM
        """
        base_filters = [Listing.status == "active"]
        if area:
            base_filters.append(Listing.area == area)

        listings = self.db.query(Listing).filter(*base_filters).all()
        if not listings:
            return {
                "area": area,
                "total_active": 0,
                "aging_distribution": [],
                "stale_inventory_rate": 0.0,
                "summary_stats": {},
                "by_property_type": [],
                "by_price_bracket": [],
                "at_risk_listings": [],
            }

        doms = [l.days_on_market or 0 for l in listings]
        total = len(listings)

        return {
            "area": area,
            "total_active": total,
            "aging_distribution": self._bucket_distribution(doms),
            "stale_inventory_rate": round(
                sum(1 for d in doms if d > self.STALE_THRESHOLD_DAYS) / total * 100, 1
            ),
            "summary_stats": self._summary_stats(doms),
            "by_property_type": self._breakdown_by_type(listings),
            "by_price_bracket": self._breakdown_by_price(listings),
            "at_risk_listings": self._find_at_risk(listings, area),
        }

    def get_area_comparison(self) -> List[Dict]:
        """Compare aging metrics across all areas."""
        areas = [a[0] for a in self.db.query(Listing.area).distinct().all() if a[0]]
        results = []
        for area_name in areas:
            listings = self.db.query(Listing).filter(
                Listing.area == area_name, Listing.status == "active"
            ).all()
            if not listings:
                continue

            doms = [l.days_on_market or 0 for l in listings]
            total = len(listings)
            stale_count = sum(1 for d in doms if d > self.STALE_THRESHOLD_DAYS)

            results.append({
                "area": area_name,
                "active_count": total,
                "avg_dom": round(sum(doms) / total, 1),
                "median_dom": self._median(doms),
                "stale_count": stale_count,
                "stale_rate_pct": round(stale_count / total * 100, 1),
            })

        return sorted(results, key=lambda r: r["avg_dom"])

    def get_turnover_analysis(
        self, area: Optional[str] = None, days: int = 90
    ) -> Dict:
        """
        Analyse how quickly sold/pending listings moved.

        Returns avg / median time-to-close for recent transactions.
        """
        cutoff = datetime.utcnow() - timedelta(days=days)
        filters = [
            Listing.status.in_(["sold", "pending"]),
            Listing.listed_at >= cutoff,
        ]
        if area:
            filters.append(Listing.area == area)

        sold = self.db.query(Listing).filter(*filters).all()
        if not sold:
            return {
                "area": area,
                "period_days": days,
                "count": 0,
                "avg_days_to_close": 0,
                "median_days_to_close": 0,
                "by_property_type": [],
            }

        close_times = []
        type_times: Dict[str, List[int]] = defaultdict(list)
        for l in sold:
            dom = l.days_on_market or 0
            close_times.append(dom)
            ptype = l.property_type or "other"
            type_times[ptype].append(dom)

        by_type = []
        for ptype, times in type_times.items():
            by_type.append({
                "property_type": ptype,
                "count": len(times),
                "avg_days": round(sum(times) / len(times), 1),
                "median_days": self._median(times),
            })
        by_type.sort(key=lambda x: x["avg_days"])

        return {
            "area": area,
            "period_days": days,
            "count": len(close_times),
            "avg_days_to_close": round(sum(close_times) / len(close_times), 1),
            "median_days_to_close": self._median(close_times),
            "by_property_type": by_type,
        }

    # ── Helpers ────────────────────────────────────────────────────────────

    @staticmethod
    def _bucket_distribution(doms: List[int]) -> List[Dict]:
        """Bucket DOM values into aging bands."""
        buckets = []
        total = len(doms)
        for lo, hi, label in AGING_BANDS:
            count = sum(1 for d in doms if lo <= d <= hi)
            buckets.append({
                "band": label,
                "count": count,
                "pct": round(count / total * 100, 1) if total else 0,
            })
        return buckets

    @staticmethod
    def _summary_stats(doms: List[int]) -> Dict:
        """Basic descriptive statistics."""
        if not doms:
            return {}
        s = sorted(doms)
        n = len(s)
        return {
            "avg": round(sum(s) / n, 1),
            "median": s[n // 2],
            "min": s[0],
            "max": s[-1],
            "p25": s[int(n * 0.25)],
            "p75": s[int(n * 0.75)],
        }

    @staticmethod
    def _median(values: List[int]) -> int:
        if not values:
            return 0
        s = sorted(values)
        return s[len(s) // 2]

    @staticmethod
    def _breakdown_by_type(listings: List[Listing]) -> List[Dict]:
        """DOM stats grouped by property type."""
        groups: Dict[str, List[int]] = defaultdict(list)
        for l in listings:
            groups[l.property_type or "other"].append(l.days_on_market or 0)

        result = []
        for ptype, doms in groups.items():
            n = len(doms)
            result.append({
                "property_type": ptype,
                "count": n,
                "avg_dom": round(sum(doms) / n, 1),
                "median_dom": sorted(doms)[n // 2],
            })
        return sorted(result, key=lambda r: r["avg_dom"])

    @staticmethod
    def _breakdown_by_price(listings: List[Listing]) -> List[Dict]:
        """DOM stats grouped by price bracket."""
        result = []
        for lo, hi, label in PRICE_BRACKETS:
            doms = [
                l.days_on_market or 0
                for l in listings
                if l.price and lo <= l.price < hi
            ]
            if not doms:
                result.append({"bracket": label, "count": 0, "avg_dom": 0, "median_dom": 0})
                continue
            n = len(doms)
            result.append({
                "bracket": label,
                "count": n,
                "avg_dom": round(sum(doms) / n, 1),
                "median_dom": sorted(doms)[n // 2],
            })
        return result

    def _find_at_risk(
        self, listings: List[Listing], area: Optional[str]
    ) -> List[Dict]:
        """Listings whose DOM exceeds 1.5× their area average."""
        # Compute per-area average DOM
        area_avgs: Dict[str, float] = {}
        areas = set(l.area for l in listings if l.area)
        for a in areas:
            avg = self.db.query(func.avg(Listing.days_on_market)).filter(
                Listing.area == a, Listing.status == "active"
            ).scalar() or 60
            area_avgs[a] = avg

        at_risk = []
        for l in listings:
            avg_for_area = area_avgs.get(l.area, 60)
            if (l.days_on_market or 0) > avg_for_area * 1.5 and (l.days_on_market or 0) > 14:
                at_risk.append({
                    "id": l.id,
                    "title": l.title,
                    "area": l.area,
                    "price": l.price,
                    "property_type": l.property_type,
                    "days_on_market": l.days_on_market,
                    "area_avg_dom": round(avg_for_area, 1),
                    "overage_factor": round((l.days_on_market or 0) / avg_for_area, 1),
                })

        return sorted(at_risk, key=lambda r: r["overage_factor"], reverse=True)[:20]

