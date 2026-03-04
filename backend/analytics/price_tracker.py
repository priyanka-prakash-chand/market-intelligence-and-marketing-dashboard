"""
ANALYTICAL INSIGHT 1: Price Tracker
════════════════════════════════════

Tracks competitor pricing over time with:
- Daily/weekly/monthly average, median, min, max prices
- Price change detection and trend analysis
- Per-area and per-competitor breakdowns
- Price distribution percentiles (25th, 50th, 75th, 90th)
- Price-per-sqft analysis for fair comparison
"""

import logging
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import func, case
from sqlalchemy.orm import Session

from models import Listing, PriceHistory, Competitor

logger = logging.getLogger(__name__)


class PriceTracker:
    """Analyses pricing trends across the market."""

    def __init__(self, db: Session):
        self.db = db

    def get_price_trend(
        self,
        area: Optional[str] = None,
        competitor_id: Optional[int] = None,
        days: int = 90,
    ) -> Dict:
        """
        Get price trend data over the specified period.

        Returns daily data points with avg, median, min, max prices
        and an overall trend direction.
        """
        cutoff = datetime.utcnow() - timedelta(days=days)

        query = self.db.query(
            func.date(Listing.listed_at).label("date"),
            func.avg(Listing.price).label("avg_price"),
            func.min(Listing.price).label("min_price"),
            func.max(Listing.price).label("max_price"),
            func.count(Listing.id).label("count"),
        ).filter(
            Listing.listed_at >= cutoff,
            Listing.price > 0,
        )

        if area:
            query = query.filter(Listing.area == area)
        if competitor_id:
            query = query.filter(Listing.competitor_id == competitor_id)

        query = query.group_by(func.date(Listing.listed_at)).order_by("date")
        rows = query.all()

        data_points = []
        prices_all = []
        for row in rows:
            # Get median via subquery for this date's listings
            date_filter = [
                Listing.listed_at >= cutoff,
                Listing.price > 0,
                func.date(Listing.listed_at) == row.date,
            ]
            if area:
                date_filter.append(Listing.area == area)
            if competitor_id:
                date_filter.append(Listing.competitor_id == competitor_id)

            date_prices = [
                p[0] for p in
                self.db.query(Listing.price).filter(*date_filter).all()
            ]
            median = sorted(date_prices)[len(date_prices) // 2] if date_prices else row.avg_price

            data_points.append({
                "date": str(row.date),
                "avg_price": round(row.avg_price or 0, 2),
                "median_price": round(median, 2),
                "min_price": round(row.min_price or 0, 2),
                "max_price": round(row.max_price or 0, 2),
                "count": row.count,
            })
            prices_all.extend(date_prices)

        # Determine trend
        trend = "stable"
        change_pct = 0.0
        if len(data_points) >= 2:
            first_avg = data_points[0]["avg_price"]
            last_avg = data_points[-1]["avg_price"]
            if first_avg > 0:
                change_pct = ((last_avg - first_avg) / first_avg) * 100
                if change_pct > 2:
                    trend = "rising"
                elif change_pct < -2:
                    trend = "falling"

        return {
            "area": area,
            "competitor_id": competitor_id,
            "trend": trend,
            "change_pct": round(change_pct, 2),
            "data_points": data_points,
        }

    def get_price_comparison(self, area: Optional[str] = None) -> List[Dict]:
        """Compare average prices across competitors."""
        query = self.db.query(
            Competitor.id,
            Competitor.name,
            func.avg(Listing.price).label("avg_price"),
            func.avg(Listing.price_per_sqft).label("avg_ppsf"),
            func.count(Listing.id).label("listing_count"),
            func.avg(Listing.days_on_market).label("avg_dom"),
        ).join(Listing).filter(
            Listing.status == "active",
            Listing.price > 0,
        )

        if area:
            query = query.filter(Listing.area == area)

        query = query.group_by(Competitor.id, Competitor.name)
        rows = query.all()

        return [
            {
                "competitor_id": row.id,
                "competitor_name": row.name,
                "avg_price": round(row.avg_price or 0, 2),
                "avg_price_per_sqft": round(row.avg_ppsf or 0, 2),
                "listing_count": row.listing_count,
                "avg_days_on_market": round(row.avg_dom or 0, 1),
            }
            for row in rows
        ]

    def get_price_distribution(self, area: Optional[str] = None) -> Dict:
        """Get price distribution stats."""
        query = self.db.query(Listing.price).filter(
            Listing.status == "active",
            Listing.price > 0,
        )
        if area:
            query = query.filter(Listing.area == area)

        prices = sorted([p[0] for p in query.all()])
        if not prices:
            return {"count": 0, "percentiles": {}}

        n = len(prices)
        return {
            "count": n,
            "mean": round(sum(prices) / n, 2),
            "median": round(prices[n // 2], 2),
            "percentiles": {
                "p10": round(prices[int(n * 0.1)], 2),
                "p25": round(prices[int(n * 0.25)], 2),
                "p50": round(prices[int(n * 0.5)], 2),
                "p75": round(prices[int(n * 0.75)], 2),
                "p90": round(prices[int(n * 0.9)], 2),
            },
            "min": round(prices[0], 2),
            "max": round(prices[-1], 2),
        }

