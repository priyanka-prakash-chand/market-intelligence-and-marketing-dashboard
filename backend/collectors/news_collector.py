"""
News Collector.

Collects market-relevant news from multiple sources.
Update Frequency: Every 30 minutes
Sources: News APIs (NewsAPI, Google News), RSS feeds, industry publications
"""

import logging
import random
from datetime import datetime, timedelta
from typing import Any, Dict, List

from collectors.base import BaseCollector

logger = logging.getLogger(__name__)


class NewsCollector(BaseCollector):
    """Collects real estate / market news articles."""

    def __init__(self):
        super().__init__("NewsCollector")

    def collect(self) -> List[Dict[str, Any]]:
        """
        Collect news articles from configured sources.
        In production:
        - NewsAPI.org for broad coverage
        - Google News RSS for supplementary
        - Industry-specific RSS feeds (Inman, HousingWire, etc.)
        """
        self._smart_delay()
        self._maybe_rotate_session()
        return self._simulate_news()

    def transform(self, raw_records: List[Dict]) -> List[Dict]:
        """Normalise news data."""
        normalised = []
        for raw in raw_records:
            content_hash = self.compute_text_hash(raw.get("title", "") + raw.get("summary", ""))
            normalised.append({
                "content_hash": content_hash,
                "source": raw.get("source", ""),
                "source_url": raw.get("url", ""),
                "title": raw["title"].strip(),
                "summary": raw.get("summary", "").strip(),
                "full_text": raw.get("body", ""),
                "area": raw.get("area", "").strip().title() if raw.get("area") else None,
                "sentiment_score": raw.get("sentiment", 0.0),
                "relevance_score": raw.get("relevance", 0.5),
                "published_at": raw.get("published_at"),
            })
        return normalised

    def _simulate_news(self) -> List[Dict]:
        """Generate realistic market news."""
        areas = ["Downtown", "Midtown", "Westside", "Eastside", "Lakefront", "Tech District"]
        headlines = [
            ("New Luxury Development Announced in {area}", 0.6, 0.9),
            ("{area} Home Prices Surge 12% Year-Over-Year", 0.3, 0.95),
            ("Market Cooldown Expected in {area} as Rates Rise", -0.4, 0.85),
            ("Tech Company Expansion Drives {area} Demand", 0.7, 0.8),
            ("Inventory Shortage Intensifies in {area}", -0.2, 0.9),
            ("New Transit Line Boosts {area} Property Values", 0.8, 0.75),
            ("{area} Zoning Changes Could Increase Housing Supply", 0.3, 0.7),
            ("Investors Flock to {area} Amid Rising Rents", 0.5, 0.85),
            ("Construction Costs Rise 8% Affecting {area} Projects", -0.3, 0.7),
            ("{area} Sees Record Number of Listings This Month", 0.1, 0.9),
        ]
        sources = ["MarketWatch", "Bloomberg Real Estate", "HousingWire",
                    "Inman News", "The Real Deal", "Zillow Research"]

        articles = []
        for _ in range(random.randint(5, 12)):
            area = random.choice(areas)
            template, sentiment, relevance = random.choice(headlines)
            title = template.format(area=area)
            articles.append({
                "title": title,
                "summary": f"Analysis of recent market developments in the {area} area.",
                "body": f"Full article text about {title.lower()}...",
                "source": random.choice(sources),
                "url": f"https://news.example.com/{random.randint(10000, 99999)}",
                "area": area,
                "sentiment": round(sentiment + random.uniform(-0.15, 0.15), 2),
                "relevance": round(relevance + random.uniform(-0.1, 0.1), 2),
                "published_at": (datetime.utcnow() - timedelta(
                    hours=random.randint(0, 48)
                )).isoformat(),
            })
        return articles

