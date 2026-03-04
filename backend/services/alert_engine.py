"""
Alert Engine.

Generates alerts based on configurable thresholds:
- Price Change Alerts: When a listing price changes > threshold %
- Velocity Spike Alerts: When new listing rate exceeds N× normal
- Market Heat Alerts: When composite heat index exceeds threshold
- News Sentiment Alerts: Sudden negative sentiment shifts
"""

import json
import logging
from datetime import datetime, timedelta
from typing import List

from sqlalchemy import func
from sqlalchemy.orm import Session

import config
from models import Alert, Listing, PriceHistory, MarketMetric, NewsArticle

logger = logging.getLogger(__name__)


class AlertEngine:
    """Evaluates market conditions and generates alerts."""

    def __init__(self, db: Session):
        self.db = db

    def run_all_checks(self) -> List[Alert]:
        """Execute all alert checks and return new alerts."""
        alerts = []
        alerts.extend(self.check_price_changes())
        alerts.extend(self.check_velocity_spikes())
        alerts.extend(self.check_heat_index())
        alerts.extend(self.check_sentiment_shifts())

        if alerts:
            self.db.add_all(alerts)
            self.db.commit()
            logger.info(f"Generated {len(alerts)} new alerts")

        return alerts

    def check_price_changes(self) -> List[Alert]:
        """Alert on significant price changes in last 24h."""
        alerts = []
        cutoff = datetime.utcnow() - timedelta(hours=24)
        threshold = config.PRICE_CHANGE_THRESHOLD_PCT

        recent_changes = self.db.query(PriceHistory).filter(
            PriceHistory.recorded_at >= cutoff,
            func.abs(PriceHistory.price_change_pct) >= threshold,
        ).all()

        for ph in recent_changes:
            listing = ph.listing
            if not listing:
                continue
            severity = "critical" if abs(ph.price_change_pct) >= threshold * 2 else "warning"
            direction = "increased" if ph.price_change_pct > 0 else "decreased"
            alerts.append(Alert(
                alert_type="price_change",
                severity=severity,
                title=f"Price {direction} {abs(ph.price_change_pct):.1f}% — {listing.title}",
                message=(
                    f"Listing in {listing.area} {direction} from "
                    f"${ph.price - (ph.price * ph.price_change_pct / 100):,.0f} "
                    f"to ${ph.price:,.0f}"
                ),
                area=listing.area,
                competitor_id=listing.competitor_id,
                metadata_json=json.dumps({
                    "listing_id": listing.id,
                    "old_price": round(ph.price - (ph.price * ph.price_change_pct / 100), 2),
                    "new_price": ph.price,
                    "change_pct": ph.price_change_pct,
                }),
            ))
        return alerts

    def check_velocity_spikes(self) -> List[Alert]:
        """Alert when listing velocity spikes above normal."""
        alerts = []
        now = datetime.utcnow()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_ago = today_start - timedelta(days=7)

        areas = self.db.query(Listing.area).distinct().all()
        for (area,) in areas:
            # Today's new listings
            today_count = self.db.query(Listing).filter(
                Listing.area == area,
                Listing.first_seen >= today_start,
            ).count()

            # Average daily over past week
            week_count = self.db.query(Listing).filter(
                Listing.area == area,
                Listing.first_seen >= week_ago,
                Listing.first_seen < today_start,
            ).count()
            avg_daily = week_count / 7 if week_count else 1

            if avg_daily > 0 and today_count >= avg_daily * config.VELOCITY_SPIKE_MULTIPLIER:
                multiplier = today_count / avg_daily
                alerts.append(Alert(
                    alert_type="velocity_spike",
                    severity="warning" if multiplier < 3 else "critical",
                    title=f"Listing velocity spike in {area} ({multiplier:.1f}× normal)",
                    message=(
                        f"{today_count} new listings today vs. "
                        f"{avg_daily:.1f} daily average in {area}"
                    ),
                    area=area,
                    metadata_json=json.dumps({
                        "today_count": today_count,
                        "avg_daily": round(avg_daily, 1),
                        "multiplier": round(multiplier, 1),
                    }),
                ))
        return alerts

    def check_heat_index(self) -> List[Alert]:
        """Alert when market heat index exceeds threshold."""
        alerts = []
        threshold = config.HEAT_INDEX_ALERT_THRESHOLD
        cutoff = datetime.utcnow() - timedelta(hours=24)

        hot_metrics = self.db.query(MarketMetric).filter(
            MarketMetric.metric_type == "heat_index",
            MarketMetric.recorded_at >= cutoff,
            MarketMetric.value >= threshold,
        ).all()

        for metric in hot_metrics:
            # Avoid duplicate alerts
            existing = self.db.query(Alert).filter(
                Alert.alert_type == "heat_index",
                Alert.area == metric.area,
                Alert.created_at >= cutoff,
            ).first()
            if existing:
                continue

            label = (
                "On Fire 🔥" if metric.value >= 90
                else "Hot" if metric.value >= 80
                else "Very Warm"
            )
            alerts.append(Alert(
                alert_type="heat_index",
                severity="critical" if metric.value >= 90 else "warning",
                title=f"{metric.area} market is {label} (Heat Index: {metric.value:.0f})",
                message=(
                    f"The market heat index for {metric.area} has reached "
                    f"{metric.value:.1f}/100, exceeding the alert threshold of {threshold}."
                ),
                area=metric.area,
                metadata_json=json.dumps({
                    "heat_index": round(metric.value, 1),
                    "threshold": threshold,
                }),
            ))
        return alerts

    def check_sentiment_shifts(self) -> List[Alert]:
        """Alert on sudden negative sentiment in news."""
        alerts = []
        cutoff_recent = datetime.utcnow() - timedelta(hours=6)
        cutoff_baseline = datetime.utcnow() - timedelta(hours=48)

        areas = self.db.query(NewsArticle.area).filter(
            NewsArticle.area.isnot(None)
        ).distinct().all()

        for (area,) in areas:
            recent_avg = self.db.query(func.avg(NewsArticle.sentiment_score)).filter(
                NewsArticle.area == area,
                NewsArticle.collected_at >= cutoff_recent,
            ).scalar() or 0

            baseline_avg = self.db.query(func.avg(NewsArticle.sentiment_score)).filter(
                NewsArticle.area == area,
                NewsArticle.collected_at >= cutoff_baseline,
                NewsArticle.collected_at < cutoff_recent,
            ).scalar() or 0

            if baseline_avg > 0 and recent_avg < baseline_avg * 0.5:
                alerts.append(Alert(
                    alert_type="sentiment_shift",
                    severity="warning",
                    title=f"Negative sentiment shift detected in {area}",
                    message=(
                        f"Recent news sentiment for {area} dropped to "
                        f"{recent_avg:.2f} from baseline {baseline_avg:.2f}"
                    ),
                    area=area,
                    metadata_json=json.dumps({
                        "recent_sentiment": round(recent_avg, 2),
                        "baseline_sentiment": round(baseline_avg, 2),
                    }),
                ))
        return alerts

