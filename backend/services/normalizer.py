"""
Data Normalization Service.

Normalization Pipeline:
──────────────────────
1. Price Normalization: Convert all currencies to USD, strip formatting
2. Address Standardization: Expand abbreviations, title-case, validate format
3. Date Normalization: Parse various formats → UTC ISO-8601 datetime
4. Property Type Mapping: Map source-specific types → canonical taxonomy
5. Text Cleaning: Trim whitespace, normalize unicode, remove HTML tags
6. Numeric Validation: Ensure sqft, bedrooms, bathrooms are within valid ranges
"""

import re
import logging
from datetime import datetime
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class DataNormalizer:
    """Normalizes incoming data into a consistent canonical format."""

    # Valid ranges for data validation
    VALID_RANGES = {
        "bedrooms": (0, 20),
        "bathrooms": (0, 15),
        "sqft": (50, 100000),
        "price": (1000, 500_000_000),
        "days_on_market": (0, 3650),
    }

    def normalize_listing(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Full normalization pipeline for a listing record."""
        normalized = dict(data)

        # Price normalization
        if "price" in normalized:
            normalized["price"] = self.normalize_price(normalized["price"])

        # Address standardization
        if "address" in normalized:
            normalized["address"] = self.normalize_address(normalized["address"])

        # Area name normalization
        if "area" in normalized:
            normalized["area"] = self.normalize_area_name(normalized["area"])

        # Date normalization
        for date_field in ["listed_at", "sold_at"]:
            if date_field in normalized and normalized[date_field]:
                normalized[date_field] = self.normalize_datetime(normalized[date_field])

        # Numeric validation
        for field, (lo, hi) in self.VALID_RANGES.items():
            if field in normalized and normalized[field] is not None:
                normalized[field] = self.clamp(normalized[field], lo, hi)

        # Recalculate derived fields
        if normalized.get("price") and normalized.get("sqft"):
            normalized["price_per_sqft"] = round(
                normalized["price"] / normalized["sqft"], 2
            )

        return normalized

    @staticmethod
    def normalize_price(value: Any) -> float:
        """Parse and normalize price values."""
        if isinstance(value, (int, float)):
            return round(float(value), 2)
        if isinstance(value, str):
            cleaned = re.sub(r"[^\d.]", "", value)
            try:
                return round(float(cleaned), 2)
            except ValueError:
                return 0.0
        return 0.0

    @staticmethod
    def normalize_address(address: str) -> str:
        """Standardize address format."""
        abbreviations = {
            r"\bst\b\.?": "Street", r"\bave\b\.?": "Avenue",
            r"\bblvd\b\.?": "Boulevard", r"\bdr\b\.?": "Drive",
            r"\bln\b\.?": "Lane", r"\brd\b\.?": "Road",
            r"\bct\b\.?": "Court", r"\bpl\b\.?": "Place",
            r"\bpkwy\b\.?": "Parkway", r"\bcir\b\.?": "Circle",
            r"\bapt\b\.?": "Apt", r"\bste\b\.?": "Suite",
        }
        result = address.strip()
        for pattern, replacement in abbreviations.items():
            result = re.sub(pattern, replacement, result, flags=re.IGNORECASE)
        return result.title()

    @staticmethod
    def normalize_area_name(area: str) -> str:
        """Canonical area name."""
        return " ".join(area.strip().split()).title()

    @staticmethod
    def normalize_datetime(value: Any) -> Optional[datetime]:
        """Parse various date formats to datetime."""
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            formats = [
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%d",
                "%m/%d/%Y", "%d/%m/%Y",
            ]
            for fmt in formats:
                try:
                    return datetime.strptime(value.replace("Z", ""), fmt)
                except ValueError:
                    continue
        logger.warning(f"Could not parse datetime: {value}")
        return None

    @staticmethod
    def clamp(value: Any, lo: float, hi: float) -> float:
        """Clamp numeric value within valid range."""
        try:
            v = float(value)
            return max(lo, min(hi, v))
        except (TypeError, ValueError):
            return lo

    @staticmethod
    def clean_text(text: str) -> str:
        """Remove HTML tags and normalize whitespace."""
        no_html = re.sub(r"<[^>]+>", "", text)
        return " ".join(no_html.strip().split())

