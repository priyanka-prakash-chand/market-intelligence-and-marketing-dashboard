"""
ANALYTICAL INSIGHT 2: Listing Velocity
═══════════════════════════════════════

Measures the speed and volume of market activity:
- New Listings Rate: How many new listings appear per day/week
- Sold/Removed Rate: How quickly listings are absorbed
- Absorption Rate: sold / total active (key health metric)
- Net Inventory Change: new - sold - delisted
- Velocity Trend: Is the market accelerating or decelerating?
- Per-area velocity comparison for identifying hot/cold zones
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import func, and_
from sqlalchemy.orm import Session

from models import Listing

logger = logging.getLogger(__name__)


class ListingVelocity:
    """Analyses the speed of market activity."""

    def __init__(self, db: Session):
        self.db = db

    def get_velocity_data(
        self,
        area: Optional[str] = None,
        days: int = 30,
    ) -> Dict:
        """
        Calculate listing velocity metrics over the given period.
        Returns daily data points plus summary statistics.
        """
        cutoff = datetime.utcnow() - timedelta(days=days)
        data_points = []

        for day_offset in range(days):
            day_start = (cutoff + timedelta(days=day_offset)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            day_end = day_start + timedelta(days=1)

            base_filter = []
            if area:
                base_filter.append(Listing.area == area)

            # New listings on this day
            new_q = self.db.query(func.count(Listing.id)).filter(
                Listing.first_seen >= day_start,
                Listing.first_seen < day_end,
                *base_filter,
            )
            new_count = new_q.scalar() or 0

            # Sold on this day
            sold_q = self.db.query(func.count(Listing.id)).filter(
                Listing.sold_at >= day_start,
                Listing.sold_at < day_end,
                *base_filter,
            )
            sold_count = sold_q.scalar() or 0

            # Delisted (status changed to delisted around this day)
            delisted_q = self.db.query(func.count(Listing.id)).filter(
                Listing.status == "delisted",
                Listing.updated_at >= day_start,
                Listing.updated_at < day_end,
                *base_filter,
            )
            delisted_count = delisted_q.scalar() or 0

            # Total active on this day
            active_q = self.db.query(func.count(Listing.id)).filter(
                Listing.status == "active",
                Listing.first_seen <= day_end,
                *base_filter,
            )
            active_count = active_q.scalar() or 1  # avoid division by zero

            absorption = sold_count / active_count if active_count > 0 else 0

            data_points.append({
                "date": day_start.strftime("%Y-%m-%d"),
                "new_listings": new_count,
                "sold_listings": sold_count,
                "delisted": delisted_count,
                "net_change": new_count - sold_count - delisted_count,
                "absorption_rate": round(absorption, 4),
            })

        # Summary statistics
        total_new = sum(dp["new_listings"] for dp in data_points)
        total_sold = sum(dp["sold_listings"] for dp in data_points)
        active_days = max(len([dp for dp in data_points if dp["new_listings"] > 0]), 1)

        avg_daily_new = total_new / days
        avg_daily_sold = total_sold / days

        # Current absorption rate
        total_active = self.db.query(func.count(Listing.id)).filter(
            Listing.status == "active",
            *([Listing.area == area] if area else []),
        ).scalar() or 1
        recent_sold = sum(dp["sold_listings"] for dp in data_points[-7:])
        current_absorption = recent_sold / (total_active * 7 / 30) if total_active > 0 else 0

        # Velocity trend (compare last 7 days vs prior 7 days)
        velocity_trend = "stable"
        if len(data_points) >= 14:
            recent_7 = sum(dp["new_listings"] for dp in data_points[-7:])
            prior_7 = sum(dp["new_listings"] for dp in data_points[-14:-7])
            if prior_7 > 0:
                change = (recent_7 - prior_7) / prior_7
                if change > 0.15:
                    velocity_trend = "accelerating"
                elif change < -0.15:
                    velocity_trend = "decelerating"

        return {
            "area": area,
            "avg_daily_new": round(avg_daily_new, 2),
            "avg_daily_sold": round(avg_daily_sold, 2),
            "current_absorption_rate": round(current_absorption, 4),
            "velocity_trend": velocity_trend,
            "data_points": data_points,
        }

    def get_area_comparison(self) -> List[Dict]:
        """Compare velocity across all areas."""
        areas = [a[0] for a in self.db.query(Listing.area).distinct().all()]
        results = []
        for area in areas:
            data = self.get_velocity_data(area=area, days=7)
            results.append({
                "area": area,
                "avg_daily_new": data["avg_daily_new"],
                "avg_daily_sold": data["avg_daily_sold"],
                "absorption_rate": data["current_absorption_rate"],
                "trend": data["velocity_trend"],
            })
        return sorted(results, key=lambda x: x["avg_daily_new"], reverse=True)

