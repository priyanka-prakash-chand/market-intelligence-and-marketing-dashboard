# Data Collection Strategy

## 1. Update Frequency

Defined in `backend/config.py`, the system uses a **tiered collection schedule** based on how time-sensitive each data source is:

```python
COLLECTION_INTERVALS = {
    "listings": int(os.getenv("LISTINGS_INTERVAL", "3600")),       # 1 hour
    "news": int(os.getenv("NEWS_INTERVAL", "1800")),               # 30 min
    "social_media": int(os.getenv("SOCIAL_INTERVAL", "900")),      # 15 min
}
```

| Data Source             | Interval             | Rationale                                                             |
| -------------------------| ----------------------| -----------------------------------------------------------------------|
| **Competitor Listings** | Every **1 hour**     | Listings change slowly; hourly balances freshness against rate limits |
| **News Articles**       | Every **30 minutes** | Time-sensitive market intel that could trigger alerts                 |
| **Social Media**        | Every **15 minutes** | Real-time sentiment shifts need the fastest cadence                   |

All intervals are **environment-configurable**, so they can be tuned per deployment without code changes.

---

## 2. Normalization

The `DataNormalizer` class in `backend/services/normalizer.py` runs a **six-stage pipeline** on every incoming record:

### Stage 1 — Price Normalization

Strips formatting (`$`, `,`) and converts to a float in USD.

```python
@staticmethod
def normalize_price(value: Any) -> float:
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    if isinstance(value, str):
        cleaned = re.sub(r"[^\d.]", "", value)
        try:
            return round(float(cleaned), 2)
        except ValueError:
            return 0.0
    return 0.0
```

### Stage 2 — Address Standardization

Expands abbreviations (`St` → `Street`, `Ave` → `Avenue`, etc.) using regex and title-cases the result.

```python
abbreviations = {
    r"\bst\b\.?": "Street", r"\bave\b\.?": "Avenue",
    r"\bblvd\b\.?": "Boulevard", r"\bdr\b\.?": "Drive",
    r"\bln\b\.?": "Lane", r"\brd\b\.?": "Road",
    r"\bct\b\.?": "Court", r"\bpl\b\.?": "Place",
    r"\bpkwy\b\.?": "Parkway", r"\bcir\b\.?": "Circle",
    r"\bapt\b\.?": "Apt", r"\bste\b\.?": "Suite",
}
```

### Stage 3 — Date Normalization

Parses 6 different date formats into UTC `datetime` objects:

- `%Y-%m-%dT%H:%M:%S`
- `%Y-%m-%dT%H:%M:%S.%f`
- `%Y-%m-%d %H:%M:%S`
- `%Y-%m-%d`
- `%m/%d/%Y`
- `%d/%m/%Y`

### Stage 4 — Property Type Mapping

The `ListingsCollector` maps source-specific terms to a canonical taxonomy:

```python
PROPERTY_TYPE_MAP = {
    "apt": "apartment", "apartment": "apartment", "flat": "apartment",
    "house": "house", "single family": "house", "sfh": "house",
    "condo": "condo", "condominium": "condo",
    "townhouse": "townhouse", "townhome": "townhouse", "th": "townhouse",
    "commercial": "commercial", "office": "commercial", "retail": "commercial",
    "land": "land", "lot": "land", "vacant": "land",
}
```

### Stage 5 — Text Cleaning

Strips HTML tags and normalizes whitespace:

```python
@staticmethod
def clean_text(text: str) -> str:
    no_html = re.sub(r"<[^>]+>", "", text)
    return " ".join(no_html.strip().split())
```

### Stage 6 — Numeric Validation

Clamps values to valid ranges and recomputes derived fields like `price_per_sqft`:

| Field | Min | Max |
|---|---|---|
| `bedrooms` | 0 | 20 |
| `bathrooms` | 0 | 15 |
| `sqft` | 50 | 100,000 |
| `price` | 1,000 | 500,000,000 |
| `days_on_market` | 0 | 3,650 |

---

## 3. Deduplication

The `Deduplicator` class in `backend/services/deduplicator.py` uses a **three-tier detection strategy** with a merge-based resolution:

### Tier 1 — Exact Match (SHA-256 Content Hash)

A SHA-256 hash of `source + external_id` is computed by `BaseCollector.compute_content_hash()`. The hash is stored in an **indexed column** on the `Listing` model (`content_hash`) — giving O(1) lookups. This catches identical records from the same source across successive scrapes.

```python
@staticmethod
def compute_content_hash(source: str, external_id: str) -> str:
    raw = f"{source}:{external_id}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
```

### Tier 2 — Fuzzy Match (Jaccard Similarity)

For cross-source duplicates with slight text variations, Jaccard similarity is computed on tokenized `title + address`:

```python
@staticmethod
def jaccard_similarity(text_a: str, text_b: str) -> float:
    tokens_a = set(text_a.lower().split())
    tokens_b = set(text_b.lower().split())
    if not tokens_a or not tokens_b:
        return 0.0
    intersection = tokens_a & tokens_b
    union = tokens_a | tokens_b
    return len(intersection) / len(union)
```

The threshold is **0.85** (configurable). Candidates are scoped to the **same area** to keep the comparison set small.

### Tier 3 — Temporal Window

Only records within a **24-hour window** of `first_seen` are considered as fuzzy-duplicate candidates, preventing stale matches and avoiding re-ingesting recently processed records.

### Resolution — Merge Strategy

When a duplicate is found, the system keeps the **earliest record as canonical** and updates only mutable fields (`price`, `status`, `days_on_market`, `last_seen`). If the price changes, the delta is recorded in the `PriceHistory` table with a percentage change — this powers the price tracking analytics.

```python
def _merge_into_existing(self, existing: Listing, new_data: Dict) -> Listing:
    old_price = existing.price
    new_price = new_data.get("price", old_price)

    existing.status = new_data.get("status", existing.status)
    existing.days_on_market = new_data.get("days_on_market", existing.days_on_market)
    existing.last_seen = datetime.utcnow()

    if new_price and old_price and abs(new_price - old_price) > 0.01:
        change_pct = ((new_price - old_price) / old_price) * 100
        existing.price = new_price
        # Records PriceHistory entry with change percentage
```

For news and social media, deduplication uses a **text-content hash** (`compute_text_hash` in `BaseCollector`) stored in a **unique-indexed** `content_hash` column, so identical articles/posts are rejected at the database level.

---

## 4. Anti-Scraping Strategy

Implemented in `backend/collectors/base.py`, the `BaseCollector` applies **eight layers of evasion** to avoid detection and blocking:

| # | Technique | Implementation |
|---|---|---|
| 1 | **Randomized delays** | `_smart_delay()`: random sleep between 1–3s **plus** 0–0.5s jitter |
| 2 | **User-Agent rotation** | Pool of 8+ real browser fingerprints (Chrome, Firefox, Safari, Edge, mobile) rotated on session boundaries |
| 3 | **Proxy rotation** | Optional residential proxy pool via `PROXY_POOL_URL` (toggled by `PROXY_ROTATION_ENABLED`) |
| 4 | **Exponential backoff** | `_exponential_backoff()`: `2^attempt + random(0,1)` seconds on 429/503 responses, up to 3 retries |
| 5 | **Session rotation** | After every ~75 requests (configurable), the User-Agent is rotated to reset the fingerprint |
| 6 | **Header randomization** | `_get_headers()`: randomizes `Accept-Language`, includes realistic `Accept`, `Accept-Encoding`, `Cache-Control` headers |
| 7 | **robots.txt compliance** | Documented as a policy; respects `Retry-After` headers |
| 8 | **CAPTCHA detection** | Graceful degradation — logs and skips rather than hammering a blocked endpoint |

### Key Configuration (Environment Variables)

| Variable | Default | Description |
|---|---|---|
| `REQ_DELAY_MIN` | `1.0` | Minimum delay between requests (seconds) |
| `REQ_DELAY_MAX` | `3.0` | Maximum delay between requests (seconds) |
| `MAX_RETRIES` | `3` | Max retry attempts before giving up |
| `SESSION_ROTATION` | `75` | Requests before rotating User-Agent |
| `PROXY_ROTATION` | `false` | Enable/disable proxy rotation |
| `PROXY_POOL_URL` | *(empty)* | URL of the proxy pool service |

### Applied Per Collection Cycle

The anti-scraping controls are applied automatically in each collector's `collect()` method:

```python
for source in self.sources:
    try:
        self._smart_delay()          # Respect rate limits
        self._maybe_rotate_session() # Rotate UA if threshold reached
        records = self._fetch_from_source(source)
    except Exception as e:
        logger.error(f"Error collecting from {source['name']}: {e}")
```

All thresholds are environment-configurable, allowing operators to tune aggressiveness per target site without code changes.

