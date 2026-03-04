# Market Intelligence & Monitoring Dashboard — Architecture

## System Overview

A competitive market intelligence platform that collects, normalises, deduplicates, and analyses data from competitor listings, news sources, and social media to provide real-time market insights through an interactive dashboard.

```
┌─────────────────────────────────────────────────────────────────────┐
│                         DASHBOARD (UI)                              │
│  ┌──────────┐ ┌────────────┐ ┌──────────┐ ┌───────────┐ ┌───────┐ │
│  │ Price    │ │  Listing   │ │  Market  │ │Competitor │ │Alerts │ │
│  │ Tracker  │ │  Velocity  │ │  Heat    │ │Comparison │ │Center │ │
│  └────┬─────┘ └─────┬──────┘ └────┬─────┘ └─────┬─────┘ └──┬────┘ │
│       └─────────────┼─────────────┼─────────────┼──────────┘      │
│                     ▼             ▼             ▼                  │
│              ┌─────────────────────────────────────┐               │
│              │         REST API (FastAPI)          │               │
│              └──────────────┬──────────────────────┘               │
└─────────────────────────────┼───────────────────────────────────────┘
                              │
         ┌────────────────────┼────────────────────┐
         ▼                    ▼                    ▼
┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐
│  COLLECTION     │ │  PROCESSING     │ │  ANALYTICS      │
│  LAYER          │ │  SERVICES       │ │  ENGINES        │
│                 │ │                 │ │                 │
│ • Listings      │ │ • Normalizer    │ │ • Price Tracker │
│ • News          │ │ • Deduplicator  │ │ • Listing       │
│ • Social Media  │ │ • Alert Engine  │ │   Velocity      │
│                 │ │                 │ │ • Market Heat   │
└────────┬────────┘ └────────┬────────┘ │   Index         │
         │                   │          └────────┬────────┘
         └───────────────────┼───────────────────┘
                             ▼
                    ┌─────────────────┐
                    │    DATABASE     │
                    │   (SQLite /     │
                    │   PostgreSQL)   │
                    └─────────────────┘
```

---

## Data Collection Layer

### Sources

| Source            | Type       | Frequency    | Method                                    |
|-------------------|-----------|-------------|-------------------------------------------|
| Competitor Sites  | Listings   | Every 1 hr  | HTTP scraping + API adapters              |
| News APIs         | Articles   | Every 30 min | NewsAPI, RSS feeds, industry publications |
| Social Media      | Posts      | Every 15 min | Platform APIs (Twitter, Reddit, etc.)     |

### Collection Pipeline

```
Source → [Anti-Scraping Layer] → Raw Data → [Normalizer] → [Deduplicator] → Database
```

Each collector inherits from `BaseCollector` which provides:
- **Randomised request delays** (1–3s + jitter)
- **User-Agent rotation** from a pool of 8+ browser fingerprints
- **Proxy rotation** via configurable proxy pool
- **Exponential backoff** on 429/503 responses (factor: 2×)
- **Session rotation** every 75 requests
- **Request fingerprint randomisation** (Accept-Language, Accept-Encoding)

---

## Update Frequency Strategy

| Data Type      | Interval  | Rationale                                          |
|----------------|-----------|-----------------------------------------------------|
| Listings       | 1 hour    | Balance freshness with rate limits; prices don't change faster |
| News           | 30 min    | Time-sensitive market intelligence                  |
| Social Media   | 15 min    | Near real-time sentiment detection                  |
| Heat Index     | On-demand | Computed from current data at query time            |
| Alerts         | Continuous| Triggered by data changes                           |

**Adaptive Scheduling**: During high-activity periods (market open hours), intervals can be halved. During off-hours, intervals are doubled to reduce load.

---

## Normalization Pipeline

All incoming data passes through `DataNormalizer`:

1. **Price Normalization**: Strip formatting ($, commas), convert currencies to USD
2. **Address Standardization**: Expand abbreviations (St→Street, Ave→Avenue), title-case
3. **Date Normalization**: Parse 6+ date formats → UTC ISO-8601 datetime
4. **Property Type Mapping**: Map source-specific types → canonical taxonomy (apartment, house, condo, townhouse, commercial, land)
5. **Text Cleaning**: Strip HTML, normalize whitespace, trim
6. **Numeric Validation**: Clamp values to valid ranges (bedrooms: 0–20, sqft: 50–100,000, etc.)
7. **Derived Fields**: Auto-calculate price_per_sqft, update timestamps

---

## Deduplication Strategy

Three-layer deduplication in `Deduplicator`:

### Layer 1: Exact Hash Match
- **Method**: SHA-256 of `source + external_id`
- **Performance**: O(1) via database index
- **Use case**: Identical records from same source across collection cycles

### Layer 2: Fuzzy Text Match
- **Method**: Jaccard similarity on `title + address` token sets
- **Threshold**: 0.85 (configurable)
- **Use case**: Cross-source duplicates with slight text variations

### Layer 3: Temporal Window
- **Window**: 24 hours from `first_seen`
- **Method**: Only compare against records within the window
- **Use case**: Prevents re-processing recently ingested records

### Merge Strategy
- **Canonical record**: Earliest (lowest `first_seen`) is the canonical entry
- **Mutable fields**: Price, status, days_on_market updated from newer data
- **Price changes**: Tracked in `PriceHistory` table with percentage change
- **Timestamps**: `last_seen` updated to current time on every match

---

## Anti-Scraping Strategy

### Technical Measures (implemented in `BaseCollector`)

| Measure                    | Implementation                                         |
|----------------------------|--------------------------------------------------------|
| Request Delays             | 1–3s random delay + 0–0.5s jitter between requests    |
| User-Agent Rotation        | Pool of 8+ real browser UAs, rotated randomly          |
| Proxy Rotation             | Optional residential proxy pool (configurable)          |
| Session Rotation           | New UA every 75 requests                               |
| Exponential Backoff        | 2× backoff + random jitter on 429/503 responses       |
| Header Randomization       | Vary Accept-Language, Accept-Encoding per request      |
| CAPTCHA Detection          | Detect CAPTCHA pages, log and skip gracefully          |
| Rate Limit Compliance      | Honour Retry-After headers, respect robots.txt         |

### Operational Measures

- **Fingerprint diversity**: Each session has unique header combinations
- **Request distribution**: Spread requests across time to avoid burst patterns
- **Graceful degradation**: If blocked, skip source and retry next cycle
- **Monitoring**: Log all 429/503/CAPTCHA events for threshold tuning

---

## Analytical Insights

### 1. Price Tracker (`analytics/price_tracker.py`)

**What it measures:**
- Daily average, median, min, max prices
- Price trend direction (rising/falling/stable)
- Overall change percentage over selected period
- Per-competitor and per-area price comparison
- Price distribution with percentiles (P10, P25, P50, P75, P90)

**How it works:**
- Groups listings by date, computes aggregate statistics
- Compares first-third vs last-third averages for trend detection
- Uses ±2% threshold for trend classification

### 2. Listing Velocity (`analytics/listing_velocity.py`)

**What it measures:**
- Daily new listing count
- Daily sold/removed count
- Net inventory change
- Absorption rate (sold ÷ active)
- Velocity trend (accelerating/decelerating/stable)

**How it works:**
- Counts listings by `first_seen` date for "new"
- Counts listings by `sold_at` date for "sold"
- Compares last 7 days vs prior 7 days for trend (±15% threshold)
- Per-area comparison for identifying hot/cold zones

### 3. Market Heat Index (`analytics/market_heat_index.py`)

**What it measures:**
A composite score (0–100) per area, combining six weighted signals:

| Component        | Weight | Signal                                         |
|------------------|--------|------------------------------------------------|
| Price Momentum   | 25%    | 30-day price change rate                       |
| Listing Velocity | 20%    | New listings relative to historical average    |
| Absorption Rate  | 20%    | Sold-to-active ratio                           |
| Days on Market   | 15%    | Inverse of average DOM                         |
| Social Sentiment | 10%    | Average social media sentiment (-1 to 1)       |
| News Sentiment   | 10%    | Average news article sentiment (-1 to 1)       |

**Scoring scale:**
- 0–20: **Cold** (buyer's market, sluggish)
- 21–40: **Cool** (below average activity)
- 41–60: **Warm** (balanced market)
- 61–80: **Hot** (seller's market, competitive)
- 81–100: **On Fire** (extreme competition)

---

## Dashboard Features

| Feature              | Description                                          |
|----------------------|------------------------------------------------------|
| **Area Filters**     | Global filter applies across all views               |
| **Competitor Table** | Side-by-side comparison with market share bars       |
| **Price Trends**     | Line charts with avg/median/min/max overlays         |
| **Velocity Charts**  | Bar charts for new/sold/delisted daily counts        |
| **Heat Map**         | Color-coded area grid with composite scores          |
| **Radar Charts**     | Heat index component breakdown per area              |
| **Alerts Center**    | Filterable by type (price, velocity, heat, sentiment)|
| **News Feed**        | Sentiment-tagged articles with time-ago display      |
| **Social Feed**      | Platform-badged posts with engagement metrics        |

---

## Scalability Plan

### Current Architecture (MVP)
- **Single FastAPI process** with SQLite
- Suitable for: < 10,000 listings, single-user/team

### Phase 2: Medium Scale (10K–500K listings)

| Component         | Upgrade                                               |
|-------------------|-------------------------------------------------------|
| Database          | SQLite → PostgreSQL with read replicas                |
| Caching           | Add Redis for API response caching (TTL: 5–30 min)   |
| Task Queue        | Add Celery + Redis for background collection jobs     |
| API               | Deploy behind Nginx with load balancing               |

### Phase 3: Large Scale (500K+ listings)

| Component         | Upgrade                                               |
|-------------------|-------------------------------------------------------|
| Search            | Add Elasticsearch for full-text listing search        |
| Time-series       | Move metrics to TimescaleDB or InfluxDB               |
| Streaming         | Apache Kafka for real-time data pipeline              |
| Microservices     | Split collectors, analytics, API into separate services|
| CDN               | CloudFront/Cloudflare for UI static assets            |
| Monitoring        | Prometheus + Grafana for system metrics               |

### Phase 4: Enterprise Scale

| Component         | Upgrade                                               |
|-------------------|-------------------------------------------------------|
| ML Pipeline       | Add price prediction models (Prophet, LSTM)           |
| NLP               | Sentiment analysis with fine-tuned transformers       |
| Data Lake         | S3/GCS for raw data archival                          |
| Multi-region      | Deploy across regions for low-latency global access   |
| Event Sourcing    | Full event sourcing for audit trail                   |

### Horizontal Scaling Strategy
```
                        ┌─────────────┐
                        │ Load        │
                        │ Balancer    │
                        └──────┬──────┘
                               │
              ┌────────────────┼────────────────┐
              ▼                ▼                ▼
        ┌──────────┐   ┌──────────┐   ┌──────────┐
        │ API Pod 1│   │ API Pod 2│   │ API Pod 3│
        └────┬─────┘   └────┬─────┘   └────┬─────┘
             └───────────────┼───────────────┘
                             ▼
              ┌──────────────────────────┐
              │     PostgreSQL (Primary) │
              │     + Read Replicas      │
              └──────────────────────────┘
```

---

## Legal & Compliance Considerations

### Data Collection Compliance

| Aspect                | Strategy                                                |
|-----------------------|---------------------------------------------------------|
| **robots.txt**        | Always respect; skip disallowed paths                   |
| **Terms of Service**  | Review each source's ToS; prefer official APIs          |
| **Rate Limiting**     | Stay well below published limits (50% of max)           |
| **GDPR / Privacy**    | No personal data collection; only public market data    |
| **CCPA**              | Anonymise any incidental personal data                  |
| **Copyright**         | Store summaries/metadata, not full copyrighted text     |

### Best Practices

1. **Prefer Official APIs**: Use published APIs (MLS, Zillow, Realtor.com data feeds) over scraping where available
2. **Terms Compliance**: Maintain a register of each source's ToS with review dates
3. **Data Minimization**: Only collect fields needed for analysis (GDPR principle)
4. **Anonymization**: Strip PII from social media posts before storage
5. **Right to Erasure**: Implement data deletion pipeline for compliance requests
6. **Audit Trail**: Log all collection activities for compliance auditing
7. **Data Retention**: 
   - Active listings: Keep until 90 days after delisted
   - Price history: Retain for 2 years (trend analysis value)
   - News/Social: Retain for 1 year, then archive or purge
8. **Fair Use**: Transformative use (aggregation, analysis) vs. verbatim reproduction
9. **Contractual Basis**: Establish data licensing agreements where required
10. **Legal Review**: Quarterly legal review of collection practices and source ToS changes

### Ethical Considerations

- **Transparency**: Document all data sources and collection methods
- **Proportionality**: Collect only what's necessary for legitimate analysis
- **Impact Assessment**: Regular assessment of competitive intelligence practices
- **Responsible Disclosure**: If security issues discovered during collection, report to source

---

## API Endpoints

| Method | Endpoint                              | Description                       |
|--------|---------------------------------------|-----------------------------------|
| GET    | `/api/dashboard/summary`              | Dashboard KPIs and summary        |
| GET    | `/api/analytics/price-tracker`        | Price trend data                  |
| GET    | `/api/analytics/price-comparison`     | Competitor price comparison       |
| GET    | `/api/analytics/price-distribution`   | Price distribution stats          |
| GET    | `/api/analytics/listing-velocity`     | Listing velocity metrics          |
| GET    | `/api/analytics/velocity-comparison`  | Area velocity comparison          |
| GET    | `/api/analytics/market-heat`          | Market heat index (all areas)     |
| GET    | `/api/analytics/heat-history`         | Historical heat index data        |
| GET    | `/api/competitors`                    | List competitors                  |
| GET    | `/api/competitors/{id}`               | Competitor details + listings     |
| GET    | `/api/listings`                       | Filtered listing search           |
| GET    | `/api/alerts`                         | List alerts (filterable)          |
| POST   | `/api/alerts/{id}/read`               | Mark alert as read                |
| GET    | `/api/news`                           | Latest news articles              |
| GET    | `/api/social-media`                   | Social media posts                |
| GET    | `/api/social-media/sentiment-summary` | Sentiment by platform             |
| GET    | `/api/areas`                          | Area list with stats              |
| POST   | `/api/seed`                           | Seed demo data                    |
| POST   | `/api/run-alerts`                     | Trigger alert checks              |

All GET endpoints support `?area=` filter parameter.

---

## Technology Stack

| Layer        | Technology                                               |
|-------------|----------------------------------------------------------|
| Backend     | Python 3.11, FastAPI, SQLAlchemy 2.0, Pydantic 2.x      |
| Database    | SQLite (dev) → PostgreSQL (prod)                         |
| UI          | Vanilla HTML/CSS/JS, Chart.js 4.x                        |
| Container   | Docker, Docker Compose                                   |
| Future      | Redis, Celery, Elasticsearch, Kafka, Prometheus/Grafana  |

