"""
Social Media Collector.

Collects market sentiment from social platforms.
Update Frequency: Every 15 minutes
Sources: Twitter/X API, Reddit API, Facebook Graph API, Instagram hashtags
"""

import logging
import random
from datetime import datetime, timedelta
from typing import Any, Dict, List

from collectors.base import BaseCollector

logger = logging.getLogger(__name__)


class SocialMediaCollector(BaseCollector):
    """Collects social media posts related to the real estate market."""

    def __init__(self):
        super().__init__("SocialMediaCollector")

    def collect(self) -> List[Dict[str, Any]]:
        """
        Collect social media mentions.
        In production:
        - Twitter/X API v2 with search queries for market keywords
        - Reddit API: r/realestate, r/RealEstateInvesting, local subreddits
        - Facebook Graph API: public groups, pages
        - Instagram: hashtag search (#realestate, #househunting)
        """
        self._smart_delay()
        self._maybe_rotate_session()
        return self._simulate_social()

    def transform(self, raw_records: List[Dict]) -> List[Dict]:
        normalised = []
        for raw in raw_records:
            content_hash = self.compute_text_hash(
                raw.get("platform", "") + raw.get("content", "")
            )
            normalised.append({
                "content_hash": content_hash,
                "platform": raw.get("platform", "").lower(),
                "author": raw.get("author", ""),
                "content": raw.get("content", "").strip(),
                "area": raw.get("area", "").strip().title() if raw.get("area") else None,
                "sentiment_score": raw.get("sentiment", 0.0),
                "engagement_score": raw.get("engagement", 0.0),
                "url": raw.get("url", ""),
                "posted_at": raw.get("posted_at"),
            })
        return normalised

    def _simulate_social(self) -> List[Dict]:
        areas = ["Downtown", "Midtown", "Westside", "Eastside", "Lakefront", "Tech District"]
        platforms = ["twitter", "reddit", "facebook", "instagram"]
        templates = [
            ("Just saw a {area} listing for ${price}k — market is crazy! 🏠", 0.3),
            ("Prices in {area} finally dropping? Seeing more reductions. 📉", -0.4),
            ("Toured 5 homes in {area} today. Bidding wars everywhere.", 0.1),
            ("New construction in {area} looks promising. Great amenities!", 0.7),
            ("Rent in {area} is insane. Considering buying instead.", -0.3),
            ("Sold my {area} condo above asking! 🎉", 0.8),
            ("{area} market feels overheated. Waiting for correction.", -0.5),
            ("Best neighbourhood for investment right now? I'd say {area}!", 0.6),
            ("Open house in {area} had 50+ visitors. Unbelievable demand.", 0.2),
            ("{area} zoning update could be a game changer for prices.", 0.4),
        ]

        posts = []
        for _ in range(random.randint(8, 20)):
            area = random.choice(areas)
            template, sentiment = random.choice(templates)
            content = template.format(area=area, price=random.randint(200, 1500))
            platform = random.choice(platforms)
            posts.append({
                "platform": platform,
                "author": f"user_{random.randint(1000, 9999)}",
                "content": content,
                "area": area,
                "sentiment": round(sentiment + random.uniform(-0.2, 0.2), 2),
                "engagement": round(random.uniform(1, 500), 0),
                "url": f"https://{platform}.example.com/post/{random.randint(100000, 999999)}",
                "posted_at": (datetime.utcnow() - timedelta(
                    minutes=random.randint(0, 720)
                )).isoformat(),
            })
        return posts

