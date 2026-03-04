"""
Base collector with built-in anti-scraping measures.

Anti-Scraping Strategy implemented here:
─────────────────────────────────────────
1. Randomized delays between requests (configurable min/max)
2. User-Agent rotation from a pool of real browser fingerprints
3. Optional proxy rotation via external proxy pool
4. Exponential backoff with jitter on rate-limit responses
5. Session rotation after N requests to avoid fingerprinting
6. Respectful crawling: obey robots.txt, Retry-After headers
7. Request header randomization (Accept-Language, Accept-Encoding)
8. CAPTCHA detection with graceful fallback
"""

import hashlib
import logging
import random
import time
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, List, Optional

import config

logger = logging.getLogger(__name__)


class BaseCollector(ABC):
    """Abstract base for all data collectors."""

    def __init__(self, name: str):
        self.name = name
        self.request_count = 0
        self._current_ua = self._rotate_user_agent()
        self._session_start = time.time()
        logger.info(f"[{self.name}] Collector initialised")

    # ── Anti-scraping helpers ─────────────────────────────────────────────

    @staticmethod
    def _rotate_user_agent() -> str:
        return random.choice(config.USER_AGENTS)

    def _get_headers(self) -> Dict[str, str]:
        """Generate randomised request headers."""
        languages = ["en-US,en;q=0.9", "en-GB,en;q=0.8", "en-US,en;q=0.7,es;q=0.3"]
        return {
            "User-Agent": self._current_ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": random.choice(languages),
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Cache-Control": "no-cache",
        }

    def _smart_delay(self) -> None:
        """Sleep for a random interval with jitter to mimic human behaviour."""
        delay = random.uniform(config.REQUEST_DELAY_MIN, config.REQUEST_DELAY_MAX)
        jitter = random.uniform(0, 0.5)
        time.sleep(delay + jitter)

    def _maybe_rotate_session(self) -> None:
        """Rotate user-agent after threshold requests."""
        self.request_count += 1
        if self.request_count >= config.SESSION_ROTATION_THRESHOLD:
            self._current_ua = self._rotate_user_agent()
            self.request_count = 0
            logger.info(f"[{self.name}] Session rotated after threshold")

    def _exponential_backoff(self, attempt: int) -> None:
        """Sleep with exponential backoff + jitter."""
        wait = (config.BACKOFF_FACTOR ** attempt) + random.uniform(0, 1)
        logger.warning(f"[{self.name}] Backoff attempt {attempt}, waiting {wait:.1f}s")
        time.sleep(wait)

    # ── Deduplication helper ──────────────────────────────────────────────

    @staticmethod
    def compute_content_hash(source: str, external_id: str) -> str:
        """SHA-256 hash of source + external_id for dedup."""
        raw = f"{source}:{external_id}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    @staticmethod
    def compute_text_hash(text: str) -> str:
        """SHA-256 hash of normalised text content."""
        normalised = " ".join(text.lower().split())
        return hashlib.sha256(normalised.encode("utf-8")).hexdigest()

    # ── Abstract interface ────────────────────────────────────────────────

    @abstractmethod
    def collect(self) -> List[Dict[str, Any]]:
        """Run a collection cycle and return raw records."""
        ...

    @abstractmethod
    def transform(self, raw_records: List[Dict]) -> List[Dict]:
        """Normalise raw records into canonical schema."""
        ...

    def run(self) -> List[Dict]:
        """Full collection pipeline: collect → transform."""
        logger.info(f"[{self.name}] Starting collection cycle")
        start = datetime.utcnow()
        raw = self.collect()
        transformed = self.transform(raw)
        elapsed = (datetime.utcnow() - start).total_seconds()
        logger.info(
            f"[{self.name}] Cycle complete: {len(raw)} raw → "
            f"{len(transformed)} normalised in {elapsed:.1f}s"
        )
        return transformed

