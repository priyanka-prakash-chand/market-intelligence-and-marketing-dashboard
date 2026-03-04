# Scalability Plan & Legal / Compliance Considerations

> Market Intelligence & Monitoring Dashboard

---

## Table of Contents

1. [Scalability Plan](#1-scalability-plan)
   - [1.1 Current Architecture Baseline](#11-current-architecture-baseline)
   - [1.2 Database Tier](#12-database-tier)
   - [1.3 Application Tier](#13-application-tier)
   - [1.4 Data Collection Pipeline](#14-data-collection-pipeline)
   - [1.5 Caching Layer](#15-caching-layer)
   - [1.6 Analytics Engine](#16-analytics-engine)
   - [1.7 Frontend & Delivery](#17-frontend--delivery)
   - [1.8 Monitoring & Observability](#18-monitoring--observability)
   - [1.9 Phased Rollout](#19-phased-rollout)
2. [Legal & Compliance Considerations](#2-legal--compliance-considerations)
   - [2.1 Web Scraping Legality](#21-web-scraping-legality)
   - [2.2 Data Privacy Regulations](#22-data-privacy-regulations)
   - [2.3 Intellectual Property](#23-intellectual-property)
   - [2.4 API Terms of Service](#24-api-terms-of-service)
   - [2.5 Anti-Competition Law](#25-anti-competition-law)
   - [2.6 Data Retention & Right to Erasure](#26-data-retention--right-to-erasure)
   - [2.7 Security & Access Controls](#27-security--access-controls)
   - [2.8 Fair Housing & Discrimination](#28-fair-housing--discrimination)
   - [2.9 Social Media Compliance](#29-social-media-compliance)
   - [2.10 Compliance Checklist](#210-compliance-checklist)

---

## 1. Scalability Plan

### 1.1 Current Architecture Baseline

The system currently runs as a single-process FastAPI application backed by SQLite:

| Component          | Current Implementation                            |
|--------------------|--------------------------------------------------|
| **Web Framework**  | FastAPI (single Uvicorn worker)                   |
| **Database**       | SQLite (`market_intelligence.db`)                 |
| **ORM**            | SQLAlchemy with synchronous sessions              |
| **Data Collection**| In-process collectors (listings, news, social)    |
| **Analytics**      | On-demand computation per API request             |
| **Frontend**       | Single-page HTML + Chart.js (served by FastAPI)   |
| **Caching**        | None                                              |
| **Task Queue**     | None (collection runs inline)                     |

This architecture supports **≤ 10 concurrent users** and **≤ 50K total records** comfortably. The sections below describe how to evolve each layer as load grows.

---

### 1.2 Database Tier

#### Phase 1: PostgreSQL Migration (10K–500K records)

Replace SQLite with PostgreSQL for proper concurrency, row-level locking, and full-text search.

```
DATABASE_URL=postgresql://user:pass@localhost:5432/market_intel
```

**Changes required:**
- Remove `check_same_thread` from `database.py` engine args
- Add Alembic for schema migrations
- Add connection pooling via `pool_size=20, max_overflow=10`
- Create composite indexes for hot query paths:
  - `(area, status, competitor_id)` on `listings`
  - `(area, recorded_at)` on `market_metrics`
  - `(listing_id, recorded_at DESC)` on `price_history`

#### Phase 2: Read Replicas (500K–5M records)

- Deploy 1–2 read replicas behind a connection router
- Route all analytics (`/api/analytics/*`) and dashboard queries to replicas
- Keep writes (seed, alert creation, listing upsert) on the primary
- Use SQLAlchemy's `binds` or a middleware-level router

#### Phase 3: Partitioning & Archival (5M+ records)

- **Table partitioning** on `listings` by `listed_at` (monthly range partitions)
- **Table partitioning** on `price_history` by `recorded_at`
- Implement a **cold-storage archival** job: move records older than 2 years to a separate archive table or S3-backed data lake
- Add a `market_metrics_daily` materialized summary table refreshed nightly

#### Phase 4: Time-Series Database (optional)

For the `market_metrics` and `price_history` tables, consider migrating to TimescaleDB (PostgreSQL extension) or InfluxDB for native time-series compression, continuous aggregates, and retention policies.

---

### 1.3 Application Tier

#### Horizontal Scaling

```
# Multi-worker deployment
uvicorn main:app --workers 4 --host 0.0.0.0 --port 8000

# Behind a load balancer (nginx / ALB)
upstream market_intel {
    server app-1:8000;
    server app-2:8000;
    server app-3:8000;
}
```

**Key changes:**
- Move from SQLite (single-writer) to PostgreSQL
- Ensure all state is in the database, not in-memory globals
- Use sticky sessions only if WebSocket support is added later

#### Container Orchestration

```yaml
# docker-compose.yml (production sketch)
services:
  app:
    image: market-intel:latest
    deploy:
      replicas: 3
      resources:
        limits: { cpus: "1.0", memory: "512M" }
    environment:
      - DATABASE_URL=postgresql://...
      - REDIS_URL=redis://cache:6379
  db:
    image: postgres:16
    volumes: [pgdata:/var/lib/postgresql/data]
  cache:
    image: redis:7-alpine
  worker:
    image: market-intel:latest
    command: celery -A tasks worker --loglevel=info
```

#### Kubernetes (at enterprise scale)

- Horizontal Pod Autoscaler on CPU/memory for the `app` deployment
- Separate deployments for API servers vs. collection workers
- Use Helm charts for reproducible deployments

---

### 1.4 Data Collection Pipeline

#### Current Bottleneck

Collectors run **in-process** within the FastAPI application. At scale this blocks the event loop and prevents independent scaling of collection vs. serving.

#### Phase 1: Background Task Queue

Introduce **Celery + Redis** (or **Dramatiq** / **Huey**):

```
┌──────────┐     ┌────────┐     ┌──────────────────┐
│ Scheduler│────▶│ Redis  │────▶│ Celery Workers   │
│ (Beat)   │     │ Broker │     │ (listings, news, │
└──────────┘     └────────┘     │  social media)   │
                                └──────────────────┘
                                        │
                                        ▼
                                  ┌───────────┐
                                  │ PostgreSQL│
                                  └───────────┘
```

- **Celery Beat** replaces the in-process scheduler with cron-like periodic tasks
- Each collector type runs as an independent task with its own concurrency limit
- Failed tasks retry with the existing exponential backoff logic
- Dead-letter queue for permanently failed collections

#### Phase 2: Distributed Collection

- Run collector workers across multiple machines/containers
- Partition work by **source** or **area** to avoid duplicate scraping
- Use Redis locks (`SET NX EX`) to prevent concurrent scrapes of the same source
- Monitor queue depth and auto-scale workers via container orchestration

#### Phase 3: Event Streaming (High Volume)

For very high throughput (100K+ records/hour):
- Replace the task queue with **Apache Kafka** or **AWS Kinesis**
- Collectors produce raw records to a topic
- Stream processors (Faust / Kafka Streams) handle normalization, deduplication, and database writes
- Enables replay capability and decoupled scaling

---

### 1.5 Caching Layer

#### API Response Caching

Introduce **Redis** for caching expensive analytics responses:

| Endpoint                          | TTL      | Invalidation Trigger            |
|-----------------------------------|----------|---------------------------------|
| `/api/dashboard/summary`          | 60s      | Any listing upsert              |
| `/api/analytics/price-tracker`    | 5 min    | Price history insert            |
| `/api/analytics/market-heat`      | 10 min   | Market metric update            |
| `/api/analytics/competitor-benchmark` | 15 min | Listing or competitor change |
| `/api/analytics/inventory-aging`  | 10 min   | Listing status change           |
| `/api/analytics/market-opportunity` | 15 min | Any listing or sentiment change |
| `/api/competitors`                | 5 min    | Competitor table update         |

**Implementation pattern:**

```python
from fastapi_cache import FastAPICache
from fastapi_cache.backends.redis import RedisBackend
from fastapi_cache.decorator import cache

@app.get("/api/analytics/market-heat")
@cache(expire=600)  # 10 minutes
def market_heat(db: Session = Depends(get_db)):
    ...
```

#### Pre-Computation

For the most expensive analytics (competitor benchmarking, market opportunity):
- Schedule a periodic task (every 15 min) to pre-compute and store results in `market_metrics` or a dedicated `analytics_cache` table
- API endpoints serve pre-computed results instead of running live queries
- Reduces P95 latency from seconds to milliseconds

---

### 1.6 Analytics Engine

#### Current: Synchronous In-Request Computation

Every analytics endpoint queries the database and computes results on the fly. This works for small datasets but degrades as record counts grow.

#### Phase 1: Materialized Views

```sql
CREATE MATERIALIZED VIEW mv_daily_price_stats AS
SELECT
    date_trunc('day', listed_at) AS day,
    area,
    competitor_id,
    AVG(price) AS avg_price,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY price) AS median_price,
    COUNT(*) AS listing_count
FROM listings
WHERE status = 'active'
GROUP BY 1, 2, 3;

-- Refresh every 15 minutes
REFRESH MATERIALIZED VIEW CONCURRENTLY mv_daily_price_stats;
```

#### Phase 2: Pre-Aggregated Summary Tables

Create `daily_area_stats`, `daily_competitor_stats`, and `weekly_market_summary` tables populated by a nightly ETL job. Analytics endpoints query these instead of scanning the full `listings` table.

#### Phase 3: Dedicated Analytics Engine

For 10M+ records, migrate heavy analytics to a columnar store:
- **ClickHouse** or **DuckDB** for sub-second OLAP queries
- Keep PostgreSQL as the OLTP store; replicate to the analytics engine
- Analytics API endpoints query the columnar store directly

---

### 1.7 Frontend & Delivery

| Phase   | Strategy                                                     |
|---------|--------------------------------------------------------------|
| Current | Single HTML file served by FastAPI                           |
| Phase 1 | Serve static assets via **nginx** or a CDN (CloudFront/Cloudflare) |
| Phase 2 | Migrate to a **React/Vue SPA** with a proper build pipeline  |
| Phase 3 | Add **Server-Sent Events** for real-time alert push          |
| Phase 4 | WebSocket connection for live dashboard updates              |

**CDN configuration:**
- Cache `index.html` with `max-age=300` (5 min)
- Cache Chart.js and other vendor scripts with `max-age=31536000` (1 year, immutable)
- API calls bypass the CDN and hit the backend directly

---

### 1.8 Monitoring & Observability

| Layer        | Tool                        | What to Track                                    |
|--------------|-----------------------------|--------------------------------------------------|
| Application  | Prometheus + Grafana        | Request latency (P50/P95/P99), error rates, QPS  |
| Database     | pg_stat_statements          | Slow queries (> 500ms), connection pool usage     |
| Collection   | Celery Flower / custom      | Task success/failure rates, queue depth           |
| Alerts       | PagerDuty / Opsgenie        | Collector failures, DB connection exhaustion      |
| Logging      | ELK Stack / Loki            | Structured JSON logs with request IDs             |
| Uptime       | Health check endpoint       | `/api/health` returning DB connectivity status    |

**Recommended health endpoint:**

```python
@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "healthy", "db": "connected"}
    except Exception:
        raise HTTPException(503, detail="Database unreachable")
```

---

### 1.9 Phased Rollout

| Phase | Trigger              | Key Actions                                            |
|-------|----------------------|--------------------------------------------------------|
| **0** | Current              | SQLite, single process, in-process collection          |
| **1** | > 50K records        | Migrate to PostgreSQL, add Redis caching, multi-worker |
| **2** | > 10 concurrent users| Add Celery for collection, nginx for static assets     |
| **3** | > 500K records       | Read replicas, materialized views, CDN                 |
| **4** | > 5M records         | Table partitioning, pre-aggregated tables, autoscaling |
| **5** | > 50M records        | Columnar analytics engine, Kafka streaming, K8s        |

---

## 2. Legal & Compliance Considerations

### 2.1 Web Scraping Legality

#### Applicable Legal Frameworks

| Jurisdiction | Key Law / Precedent                         | Implication                                             |
|--------------|---------------------------------------------|---------------------------------------------------------|
| **USA**      | Computer Fraud and Abuse Act (CFAA)         | Accessing a site after being blocked may constitute "exceeding authorized access" |
| **USA**      | *hiQ Labs v. LinkedIn* (2022)               | Scraping publicly available data is generally permissible, but contractual ToS may override |
| **EU**       | Database Directive (96/9/EC)                | Extracting a "substantial part" of a database may infringe the sui generis right |
| **EU**       | GDPR (if any personal data is collected)    | See §2.2 below                                          |
| **UK**       | Computer Misuse Act 1990                    | Unauthorized access to computer systems is criminal      |
| **Australia**| Copyright Act 1968                          | Scraping copyrighted content (e.g., listing descriptions) may infringe copyright |

#### Risk Mitigation

1. **Respect `robots.txt`**: The `BaseCollector` already checks `robots.txt`. Ensure this is enforced for every new source before any HTTP request is made.
2. **Honor ToS**: Before adding a new competitor source, review their Terms of Service. If they prohibit automated access, use their official API instead or exclude that source.
3. **Rate limiting**: The existing delay/jitter/backoff system (`config.REQUEST_DELAY_MIN`, `REQUEST_DELAY_MAX`, `BACKOFF_FACTOR`) must remain active and must never be set to zero.
4. **No authentication bypass**: Never circumvent login walls, CAPTCHAs, or paywalls. The system's CAPTCHA detection should halt collection, not attempt to solve.
5. **Written records**: Maintain a log of which sources are scraped, when they were last reviewed for ToS compliance, and what access method is used (API vs. scrape vs. feed).

#### Recommended: Source Registry

Maintain a `sources.json` or database table documenting:

```json
{
  "source_name": "CompetitorAPI_A",
  "access_method": "api",
  "tos_reviewed_at": "2026-01-15",
  "tos_allows_automated_access": true,
  "robots_txt_checked": true,
  "contact_email": "api-support@competitor-a.com",
  "notes": "Official API with rate limit of 100 req/min"
}
```

---

### 2.2 Data Privacy Regulations

#### GDPR (EU/EEA)

If any collected data includes personal information of EU residents (e.g., listing agent names, social media author identities), GDPR applies regardless of where the system is hosted.

| Requirement              | Current Status       | Action Needed                                          |
|--------------------------|---------------------|--------------------------------------------------------|
| Lawful basis             | Not documented      | Document basis (legitimate interest or consent)         |
| Data minimization        | Partial             | Audit which fields are truly necessary; drop unnecessary PII |
| Right to access (Art 15) | Not implemented     | Build an endpoint to export all data held about a subject |
| Right to erasure (Art 17)| Not implemented     | Build a deletion endpoint for PII by subject identifier |
| Data Protection Impact Assessment | Not done  | Required if processing personal data at scale           |
| Data Processing Agreement| N/A                 | Required if using third-party processors (cloud, proxy) |
| Cross-border transfers   | Not assessed        | If hosting outside EU, ensure adequacy decision or SCCs |

#### CCPA / CPRA (California)

If processing data of California residents:
- Must disclose categories of personal information collected
- Must provide a "Do Not Sell My Personal Information" mechanism if data is shared/sold
- 30-day cure period for violations

#### CAN-SPAM / TCPA

If the system ever sends marketing emails or alerts to external parties (not just internal dashboards), CAN-SPAM and TCPA requirements apply:
- Opt-out mechanism required
- No misleading headers or subject lines
- Physical mailing address required in emails

#### Recommended Actions

1. **PII Audit**: Review every model field across `Listing`, `NewsArticle`, `SocialMediaPost`, and `Competitor` for personal data (names, emails, photos, social handles)
2. **Anonymization**: Hash or pseudonymize social media author names (`SocialMediaPost.author`) before storage if not strictly needed
3. **Privacy Policy**: Draft and publish a privacy policy if the dashboard is externally accessible
4. **Data Processing Register**: Maintain Article 30 records of processing activities

---

### 2.3 Intellectual Property

#### Copyright Concerns

| Data Type              | Risk Level | Mitigation                                                |
|------------------------|------------|----------------------------------------------------------|
| Listing descriptions   | **High**   | Store summaries/excerpts only, not full copyrighted text  |
| News article full text | **High**   | Store title + summary only; link to original source       |
| Property photos        | **High**   | Do not store images; link to source if needed             |
| Listing prices         | Low        | Factual data generally not copyrightable                  |
| Social media posts     | Medium     | Subject to platform ToS; store content hash for dedup, display only with attribution |

#### Database Rights (EU)

The EU Database Directive grants a sui generis right to database creators. Systematically extracting a "substantial part" of a competitor's listing database could infringe this right even if individual records are not copyrighted.

**Mitigation:**
- Never copy entire competitor databases
- Limit collection to publicly listed, currently active listings
- Implement collection quotas per source (e.g., max 500 records per crawl)
- Transform data substantially (normalize, aggregate) rather than mirroring verbatim

---

### 2.4 API Terms of Service

Each external API used must be evaluated for compliance:

| Service Category       | Typical Restrictions                              | Our Implementation                  |
|------------------------|--------------------------------------------------|--------------------------------------|
| Social Media APIs      | Rate limits, attribution requirements, no resale  | Must display platform attribution    |
| News APIs              | Article limits, commercial use licensing           | Must pay for commercial tiers        |
| Geocoding APIs         | Usage caps, display requirements                  | Cache results to minimize calls      |
| Proxy Services         | Acceptable use policies, no illegal scraping      | Use only for permitted sources       |

**Action Items:**
- Review and document ToS for every API key in `config.py` (`NEWS_API_KEY`, `SOCIAL_API_KEY`, `GEOCODING_API_KEY`)
- Set up usage monitoring to stay within rate limits
- Store API agreements in a compliance folder

---

### 2.5 Anti-Competition Law

#### Price Fixing & Collusion Risks

A competitive intelligence dashboard that displays competitor pricing carries antitrust risk if it facilitates:
- **Price signaling**: Using the dashboard to communicate pricing intentions to competitors
- **Tacit collusion**: Algorithm-assisted price convergence across competitors
- **Hub-and-spoke arrangements**: If multiple competitors use the same dashboard

| Jurisdiction | Law                                             | Key Risk                                |
|--------------|------------------------------------------------|-----------------------------------------|
| USA          | Sherman Act §1, FTC Act §5                     | Agreements in restraint of trade         |
| EU           | TFEU Article 101                               | Anti-competitive agreements              |
| UK           | Competition Act 1998                            | Concerted practices                      |

#### Mitigation

1. **Internal use only**: Restrict dashboard access to internal team members; never share login credentials with competitors
2. **No pricing recommendations**: The system analyzes market data but must not generate automated pricing directives
3. **Audit trail**: Log who accesses which competitor data and when
4. **Legal review**: Have antitrust counsel review the dashboard's use cases before deploying externally
5. **Market opportunity scores**: The opportunity scoring engine identifies segments, not specific pricing actions—maintain this boundary

---

### 2.6 Data Retention & Right to Erasure

#### Retention Policy (Recommended)

| Data Category          | Retention Period | Justification                                | After Expiry        |
|------------------------|-----------------|----------------------------------------------|---------------------|
| Active listings        | While active + 90 days | Trend analysis requires recent history  | Archive to cold storage |
| Sold/delisted listings | 2 years         | Historical trend and velocity analysis        | Aggregate then delete |
| Price history          | 2 years         | Price trend charts need historical data       | Aggregate to daily summary |
| News articles          | 1 year          | Sentiment decay makes older articles less useful | Delete              |
| Social media posts     | 6 months        | Platform ToS often restrict long-term storage | Delete              |
| Alerts                 | 1 year          | Operational review                            | Delete              |
| Market metrics         | 3 years         | Long-term trend analysis                      | Downsample (weekly → monthly) |

#### Erasure Implementation

```python
# Pseudocode for GDPR Article 17 compliance
@app.delete("/api/data-subject/{identifier}")
def erase_subject_data(identifier: str, db: Session = Depends(get_db)):
    """Remove all PII associated with a data subject."""
    # 1. Find social media posts by author
    db.query(SocialMediaPost).filter(
        SocialMediaPost.author == identifier
    ).delete()
    # 2. Anonymize any listing contact info if stored
    # 3. Log the erasure request for compliance records
    db.commit()
    return {"status": "erased", "identifier": identifier}
```

---

### 2.7 Security & Access Controls

#### Current Gaps

The system currently has **no authentication or authorization**—all API endpoints are publicly accessible.

#### Recommended Security Layers

| Layer                  | Implementation                                          | Priority  |
|------------------------|---------------------------------------------------------|-----------|
| **Authentication**     | OAuth 2.0 / JWT tokens via FastAPI Security             | Critical  |
| **Authorization**      | Role-based access (admin, analyst, viewer)               | Critical  |
| **API Rate Limiting**  | Slowapi or nginx `limit_req`                            | High      |
| **Input Validation**   | Already handled by Pydantic schemas                     | Done      |
| **HTTPS**              | TLS termination at nginx/load balancer                  | Critical  |
| **CORS**               | Restrict `allow_origins` from `["*"]` to specific domains | High    |
| **SQL Injection**      | SQLAlchemy ORM prevents this; avoid raw SQL              | Done      |
| **Secrets Management** | Move API keys from env vars to Vault / AWS Secrets Manager | Medium |
| **Audit Logging**      | Log all data access with user identity and timestamp     | High      |
| **Encryption at Rest** | Enable PostgreSQL TDE or disk-level encryption           | Medium    |

#### CORS Hardening

The current CORS configuration allows all origins:

```python
# Current (INSECURE for production)
app.add_middleware(CORSMiddleware, allow_origins=["*"], ...)

# Production
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://dashboard.yourcompany.com"],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)
```

---

### 2.8 Fair Housing & Discrimination

Since the system processes **real estate listing data**, Fair Housing laws apply:

| Law                               | Jurisdiction | Key Requirement                                        |
|------------------------------------|-------------|--------------------------------------------------------|
| Fair Housing Act (FHA)             | USA         | Cannot discriminate based on race, color, religion, sex, national origin, familial status, disability |
| Equal Credit Opportunity Act (ECOA)| USA         | Applies if pricing analysis informs lending decisions   |
| Equality Act 2010                  | UK          | Protected characteristics in housing                    |
| EU Anti-Discrimination Directives  | EU          | Racial equality and employment equality                 |

#### Risks

- **Area-based filtering** could serve as a proxy for racial demographics if not carefully managed
- **Market opportunity scoring** must not use demographic data or correlate with protected classes
- **Automated recommendations** (if added) must be tested for disparate impact

#### Mitigation

1. The system does **not** collect or process demographic or racial data—maintain this boundary
2. Area-level analytics should never be used to steer buyers/renters toward or away from specific neighborhoods
3. If the system is used to inform pricing decisions, conduct a disparate impact analysis
4. Add a disclaimer in the UI: *"This tool provides market data for informational purposes and must not be used to make decisions that violate Fair Housing laws."*

---

### 2.9 Social Media Compliance

#### Platform-Specific Rules

| Platform   | Data Storage Rules                                        | Display Rules                               |
|------------|----------------------------------------------------------|----------------------------------------------|
| Twitter/X  | May not store tweet content for > 30 days without re-fetch; must display with attribution | Show Twitter branding, link to original |
| Reddit     | API ToS prohibit commercial use without agreement          | Attribute to r/ subreddit and author         |
| Facebook   | Graph API data cannot be sold or transferred               | Do not expose raw data publicly              |
| Instagram  | Must comply with Meta Platform Terms                       | Display with proper attribution              |

#### Actions

- The `SocialMediaPost` model stores `content`, `author`, and `platform`. If using official APIs, ensure storage duration complies with each platform's developer agreement
- Implement periodic purge jobs aligned with platform retention requirements
- Display attribution (`plat-twitter`, `plat-reddit` CSS classes) is already implemented in the UI—ensure this remains

---

### 2.10 Compliance Checklist

Use this checklist before deploying to production:

- [ ] **Source Audit**: Every data source has a documented ToS review and approved access method
- [ ] **PII Inventory**: All personal data fields identified and minimized
- [ ] **Privacy Policy**: Published and accessible from the dashboard
- [ ] **GDPR DPIA**: Data Protection Impact Assessment completed (if processing EU PII)
- [ ] **Data Retention**: Automated retention/purge policies implemented
- [ ] **Authentication**: JWT/OAuth 2.0 enforced on all API endpoints
- [ ] **HTTPS**: TLS 1.2+ enforced; HTTP redirects to HTTPS
- [ ] **CORS**: Origins restricted to known domains
- [ ] **Rate Limiting**: API rate limits active (per-user and global)
- [ ] **Audit Logging**: All data access logged with user identity
- [ ] **robots.txt Compliance**: Verified for every scrape source
- [ ] **Fair Housing Disclaimer**: Displayed in the UI
- [ ] **Antitrust Review**: Legal counsel reviewed competitive intelligence use cases
- [ ] **Social Media ToS**: Platform developer agreements signed and stored
- [ ] **Incident Response Plan**: Documented process for data breaches
- [ ] **Backup & Recovery**: Database backups tested with a documented RPO/RTO

---

*Last updated: March 2026*

