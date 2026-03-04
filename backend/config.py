"""
Configuration for the Market Intelligence & Monitoring System.

DATA COLLECTION STRATEGY:
─────────────────────────
• Update Frequency:
  - Competitor Listings: Every 1 hour (balance freshness vs. rate limits)
  - News Articles: Every 30 minutes (time-sensitive market intel)
  - Social Media: Every 15 minutes (real-time sentiment shifts)

• Normalization:
  - All prices converted to a base currency (USD)
  - Addresses geocoded and standardized (street, city, state, zip)
  - Dates normalized to UTC ISO-8601
  - Text fields trimmed, lowercased for matching, original preserved
  - Property types mapped to a canonical taxonomy

• Deduplication:
  - Content-hash based: SHA-256 of (source + external_id)
  - Fuzzy matching: Jaccard similarity on title+address (threshold 0.85)
  - Temporal window: Ignore duplicates within 24h of first seen
  - Merge strategy: Keep earliest record, update fields from newer

• Anti-Scraping Strategy:
  - Randomized request delays (1–3s with jitter)
  - User-Agent rotation pool (50+ real browser UAs)
  - Proxy rotation via pool (residential proxies preferred)
  - Request fingerprint randomization (headers, accept-language)
  - Exponential backoff on 429/503 responses
  - Respect robots.txt and rate-limit headers
  - Session rotation every 50–100 requests
  - CAPTCHA detection and graceful degradation
"""

import os

# ── Database ──────────────────────────────────────────────────────────────────
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./market_intelligence.db")

# ── Collection Intervals (seconds) ───────────────────────────────────────────
COLLECTION_INTERVALS = {
    "listings": int(os.getenv("LISTINGS_INTERVAL", "3600")),       # 1 hour
    "news": int(os.getenv("NEWS_INTERVAL", "1800")),               # 30 min
    "social_media": int(os.getenv("SOCIAL_INTERVAL", "900")),      # 15 min
}

# ── Anti-Scraping Configuration ──────────────────────────────────────────────
REQUEST_DELAY_MIN = float(os.getenv("REQ_DELAY_MIN", "1.0"))
REQUEST_DELAY_MAX = float(os.getenv("REQ_DELAY_MAX", "3.0"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))
BACKOFF_FACTOR = 2.0

PROXY_ROTATION_ENABLED = os.getenv("PROXY_ROTATION", "false").lower() == "true"
PROXY_POOL_URL = os.getenv("PROXY_POOL_URL", "")

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:120.0) Gecko/20100101 Firefox/120.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.0; rv:119.0) Gecko/20100101 Firefox/119.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Edge/120.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 Safari/17.0",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1",
]

SESSION_ROTATION_THRESHOLD = int(os.getenv("SESSION_ROTATION", "75"))

# ── Alert Thresholds ─────────────────────────────────────────────────────────
PRICE_CHANGE_THRESHOLD_PCT = float(os.getenv("PRICE_ALERT_PCT", "5.0"))
VELOCITY_SPIKE_MULTIPLIER = float(os.getenv("VELOCITY_SPIKE_X", "2.0"))
HEAT_INDEX_ALERT_THRESHOLD = float(os.getenv("HEAT_ALERT", "80.0"))

# ── API Keys (placeholders – set via environment) ────────────────────────────
NEWS_API_KEY = os.getenv("NEWS_API_KEY", "")
SOCIAL_API_KEY = os.getenv("SOCIAL_API_KEY", "")
GEOCODING_API_KEY = os.getenv("GEOCODING_API_KEY", "")

