"""
ANALYTICAL INSIGHT 3: Market Heat Index
════════════════════════════════════════

A composite index (0–100) measuring overall market "temperature".

Components & Weights:
─────────────────────
1. Price Momentum (25%): Rate of price increase over 30 days
2. Listing Velocity (20%): New listings per day relative to historical average
3. Absorption Rate (20%): Ratio of sold to active listings
4. Days on Market (15%): Inverse of average DOM (lower DOM = hotter)
5. Social Sentiment (10%): Average social media sentiment score
6. News Sentiment (10%): Average news article sentiment score

Scoring:
  0–20  → "Cold"       (buyer's market, sluggish)
  21–40 → "Cool"       (below average activity)
  41–60 → "Warm"       (balanced/normal market)
  61–80 → "Hot"        (seller's market, competitive)
  81–100→ "On Fire"    (extreme competition, rapid price growth)
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from models import Listing, PriceHistory, NewsArticle, SocialMediaPost, MarketMetric

logger = logging.getLogger(__name__)

HEAT_LABELS = [
    (20, "Cold"), (40, "Cool"), (60, "Warm"), (80, "Hot"), (100, "On Fire"),
]


def get_heat_label(score: float) -> str:
    for threshold, label in HEAT_LABELS:
        if score <= threshold:
            return label
    return "On Fire"


class MarketHeatIndex:
    """Computes a composite market health/heat score per area."""

    # Component weights (must sum to 1.0)
    WEIGHTS = {
        "price_momentum": 0.25,
        "listing_velocity": 0.20,
        "absorption_rate": 0.20,
        "days_on_market": 0.15,
        "social_sentiment": 0.10,
        "news_sentiment": 0.10,
    }

    def __init__(self, db: Session):
        self.db = db

    def compute_all_areas(self) -> Dict:
        """Compute heat index for every area and return summary."""
        areas = [a[0] for a in self.db.query(Listing.area).distinct().all() if a[0]]

        area_results = []
        for area in areas:
            result = self.compute_for_area(area)
            area_results.append(result)

            # Store metric
            metric = MarketMetric(
                area=area,
                metric_type="heat_index",
                value=result["heat_index"],
                metadata_json=json.dumps(result["components"]),
            )
            self.db.add(metric)

        self.db.commit()

        overall = (
            sum(a["heat_index"] for a in area_results) / len(area_results)
            if area_results else 50.0
        )

        return {
            "overall_heat": round(overall, 1),
            "areas": sorted(area_results, key=lambda x: x["heat_index"], reverse=True),
        }

    def compute_for_area(self, area: str) -> Dict:
        """Compute heat index for a single area."""
        components = []

        # 1. Price Momentum (0–100)
        pm_score = self._calc_price_momentum(area)
        components.append({
            "name": "Price Momentum",
            "value": round(pm_score, 1),
            "weight": self.WEIGHTS["price_momentum"],
            "contribution": round(pm_score * self.WEIGHTS["price_momentum"], 1),
        })

        # 2. Listing Velocity (0–100)
        lv_score = self._calc_listing_velocity(area)
        components.append({
            "name": "Listing Velocity",
            "value": round(lv_score, 1),
            "weight": self.WEIGHTS["listing_velocity"],
            "contribution": round(lv_score * self.WEIGHTS["listing_velocity"], 1),
        })

        # 3. Absorption Rate (0–100)
        ar_score = self._calc_absorption(area)
        components.append({
            "name": "Absorption Rate",
            "value": round(ar_score, 1),
            "weight": self.WEIGHTS["absorption_rate"],
            "contribution": round(ar_score * self.WEIGHTS["absorption_rate"], 1),
        })

        # 4. Days on Market (0–100, inverse)
        dom_score = self._calc_dom_score(area)
        components.append({
            "name": "Days on Market",
            "value": round(dom_score, 1),
            "weight": self.WEIGHTS["days_on_market"],
            "contribution": round(dom_score * self.WEIGHTS["days_on_market"], 1),
        })

        # 5. Social Sentiment (0–100)
        ss_score = self._calc_social_sentiment(area)
        components.append({
            "name": "Social Sentiment",
            "value": round(ss_score, 1),
            "weight": self.WEIGHTS["social_sentiment"],
            "contribution": round(ss_score * self.WEIGHTS["social_sentiment"], 1),
        })

        # 6. News Sentiment (0–100)
        ns_score = self._calc_news_sentiment(area)
        components.append({
            "name": "News Sentiment",
            "value": round(ns_score, 1),
            "weight": self.WEIGHTS["news_sentiment"],
            "contribution": round(ns_score * self.WEIGHTS["news_sentiment"], 1),
        })

        heat_index = sum(c["contribution"] for c in components)
        heat_index = max(0, min(100, heat_index))

        return {
            "area": area,
            "heat_index": round(heat_index, 1),
            "label": get_heat_label(heat_index),
            "components": components,
        }

    # ── Component Calculators ─────────────────────────────────────────────

    def _calc_price_momentum(self, area: str) -> float:
        """Score based on 30-day price change %."""
        cutoff = datetime.utcnow() - timedelta(days=30)
        prices = self.db.query(Listing.price, Listing.listed_at).filter(
            Listing.area == area, Listing.price > 0, Listing.listed_at >= cutoff
        ).order_by(Listing.listed_at).all()

        if len(prices) < 2:
            return 50.0

        early = [p[0] for p in prices[:len(prices) // 3]]
        late = [p[0] for p in prices[-len(prices) // 3:]]
        early_avg = sum(early) / len(early) if early else 1
        late_avg = sum(late) / len(late) if late else early_avg

        change_pct = ((late_avg - early_avg) / early_avg) * 100
        # Map: -10% → 0, 0% → 50, +10% → 100
        score = 50 + (change_pct * 5)
        return max(0, min(100, score))

    def _calc_listing_velocity(self, area: str) -> float:
        """Score based on new listings relative to capacity."""
        week = datetime.utcnow() - timedelta(days=7)
        month = datetime.utcnow() - timedelta(days=30)

        weekly = self.db.query(func.count(Listing.id)).filter(
            Listing.area == area, Listing.first_seen >= week
        ).scalar() or 0

        monthly = self.db.query(func.count(Listing.id)).filter(
            Listing.area == area, Listing.first_seen >= month
        ).scalar() or 1

        weekly_avg = monthly / 4.3  # average weekly
        ratio = weekly / weekly_avg if weekly_avg > 0 else 1

        # ratio of 1.0 = 50 (normal), 2.0 = 100 (very high velocity)
        score = min(100, ratio * 50)
        return max(0, score)

    def _calc_absorption(self, area: str) -> float:
        """Score based on sold/active ratio."""
        month = datetime.utcnow() - timedelta(days=30)

        active = self.db.query(func.count(Listing.id)).filter(
            Listing.area == area, Listing.status == "active"
        ).scalar() or 1

        sold = self.db.query(func.count(Listing.id)).filter(
            Listing.area == area, Listing.status == "sold",
            Listing.sold_at >= month if Listing.sold_at else True,
        ).scalar() or 0

        rate = sold / active
        # rate of 0 → 0, 0.2 → 50, 0.5+ → 100
        score = min(100, rate * 200)
        return max(0, score)

    def _calc_dom_score(self, area: str) -> float:
        """Score inversely proportional to days on market."""
        avg_dom = self.db.query(func.avg(Listing.days_on_market)).filter(
            Listing.area == area, Listing.status == "active"
        ).scalar() or 60

        # DOM of 0 → 100, 60 → 50, 120+ → 0
        score = 100 - (avg_dom / 120 * 100)
        return max(0, min(100, score))

    def _calc_social_sentiment(self, area: str) -> float:
        """Score from social media sentiment (-1 to 1 → 0 to 100)."""
        week = datetime.utcnow() - timedelta(days=7)
        avg = self.db.query(func.avg(SocialMediaPost.sentiment_score)).filter(
            SocialMediaPost.area == area,
            SocialMediaPost.collected_at >= week,
        ).scalar()

        if avg is None:
            return 50.0
        return max(0, min(100, (avg + 1) * 50))

    def _calc_news_sentiment(self, area: str) -> float:
        """Score from news sentiment (-1 to 1 → 0 to 100)."""
        week = datetime.utcnow() - timedelta(days=7)
        avg = self.db.query(func.avg(NewsArticle.sentiment_score)).filter(
            NewsArticle.area == area,
            NewsArticle.collected_at >= week,
        ).scalar()

        if avg is None:
            return 50.0
        return max(0, min(100, (avg + 1) * 50))

