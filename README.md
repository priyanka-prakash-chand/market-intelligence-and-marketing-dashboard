# Market Intelligence & Monitoring Dashboard

A competitive market intelligence platform with real-time analytics, built with **FastAPI**, **SQLAlchemy**, and **Chart.js**.

Track competitor pricing, listing velocity, market heat, inventory aging, and market opportunities — all from a single dashboard.

---

## Prerequisites

- **Python 3.10+** (tested with 3.11 and 3.13)
- **pip** (comes with Python)
- **Git** (optional, for cloning)

No external database is required — the project uses **SQLite** by default and creates the database file automatically on first run.

---

## Quick Start (Python)

```bash
# 1. Clone the repository
git clone <repo-url>
cd market-intelligence-and-marketing-dashboard

# 2. Create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate        # macOS / Linux
# venv\Scripts\activate         # Windows

# 3. Install dependencies
pip install -r backend/requirements.txt

# 4. Start the server
cd backend
uvicorn main:app --host 0.0.0.0 --port 8000
```

Once the server is running you will see:

```
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

Open **http://localhost:8000** in your browser to access the dashboard.

> **First run:** Click the **"📊 Load Demo Data"** button on the welcome screen to seed the database with sample competitors, listings, news, social media posts, and alerts. All charts and tables will populate automatically.

---

## Docker Setup

```bash
# Build and run with Docker Compose (single command)
docker-compose up --build

# Or build and run manually
docker build -t market-intelligence .
docker run -p 8000:8000 market-intelligence
```

The dashboard will be available at **http://localhost:8000**.

---

## Project Structure

```
market-intelligence-and-marketing-dashboard/
├── backend/
│   ├── main.py                  # FastAPI app & all API routes
│   ├── config.py                # Configuration & environment variables
│   ├── database.py              # SQLAlchemy engine & session
│   ├── models.py                # ORM models (Listing, Competitor, Alert, …)
│   ├── schemas.py               # Pydantic response schemas
│   ├── seed_data.py             # Demo data generator
│   ├── requirements.txt         # Python dependencies
│   ├── analytics/               # Analytical engines
│   │   ├── price_tracker.py     #   Price trend analysis
│   │   ├── listing_velocity.py  #   Listing velocity metrics
│   │   ├── market_heat_index.py #   Market heat index (0–100)
│   │   ├── competitor_benchmarking.py  # Multi-dim competitor scoring
│   │   ├── inventory_aging.py   #   Days-on-market analysis
│   │   └── market_opportunity.py#   Opportunity scoring per segment
│   ├── collectors/              # Data collection framework
│   │   ├── base.py              #   Abstract base with anti-scraping
│   │   ├── listings_collector.py
│   │   ├── news_collector.py
│   │   └── social_media_collector.py
│   └── services/                # Business-logic services
│       ├── alert_engine.py      #   Alert detection & creation
│       ├── deduplicator.py      #   Duplicate detection & merge
│       └── normalizer.py        #   Data normalization pipeline
├── ui/
│   └── index.html               # Single-page dashboard (HTML + JS + CSS)
├── Dockerfile
├── docker-compose.yml
├── README.md                    # This file
├── DATA_STRATEGY.md             # Update frequency, normalization, dedup, anti-scraping
└── SCALABILITY_AND_COMPLIANCE.md  # Scalability plan & legal/compliance
```

---

## Environment Variables

All settings have sensible defaults and work out of the box. Override via environment variables or a `.env` file:

| Variable            | Default                              | Description                          |
|---------------------|--------------------------------------|--------------------------------------|
| `DATABASE_URL`      | `sqlite:///./market_intelligence.db` | Database connection string           |
| `LISTINGS_INTERVAL` | `3600`                               | Listing collection interval (sec)    |
| `NEWS_INTERVAL`     | `1800`                               | News collection interval (sec)       |
| `SOCIAL_INTERVAL`   | `900`                                | Social media collection interval (sec) |
| `REQ_DELAY_MIN`     | `1.0`                                | Min delay between scrape requests    |
| `REQ_DELAY_MAX`     | `3.0`                                | Max delay between scrape requests    |
| `MAX_RETRIES`       | `3`                                  | Max retries on failed requests       |
| `PROXY_ROTATION`    | `false`                              | Enable proxy rotation                |
| `PROXY_POOL_URL`    | *(empty)*                            | Proxy pool API endpoint              |
| `SESSION_ROTATION`  | `75`                                 | Rotate user-agent every N requests   |
| `PRICE_ALERT_PCT`   | `5.0`                                | Price change alert threshold (%)     |
| `VELOCITY_SPIKE_X`  | `2.0`                                | Velocity spike multiplier threshold  |
| `HEAT_ALERT`        | `80.0`                               | Heat index alert threshold           |
| `NEWS_API_KEY`      | *(empty)*                            | News API key (for production)        |
| `SOCIAL_API_KEY`    | *(empty)*                            | Social media API key (for production)|
| `GEOCODING_API_KEY` | *(empty)*                            | Geocoding API key (for production)   |

---

## API Endpoints

Once the server is running, interactive API documentation is available at:

- **Swagger UI:** [http://localhost:8000/docs](http://localhost:8000/docs)
- **ReDoc:** [http://localhost:8000/redoc](http://localhost:8000/redoc)

Key endpoint groups:

| Group                | Path Prefix                     | Description                              |
|----------------------|---------------------------------|------------------------------------------|
| Dashboard            | `/api/dashboard/`               | Summary statistics & KPIs               |
| Price Analytics      | `/api/analytics/price-*`        | Price trends, comparison, distribution   |
| Velocity Analytics   | `/api/analytics/listing-velocity` | New vs. sold listings, absorption rate |
| Heat Index           | `/api/analytics/market-heat`    | Market temperature by area (0–100)       |
| Benchmarking         | `/api/analytics/competitor-*`   | Multi-dimensional competitor scoring     |
| Inventory Aging      | `/api/analytics/inventory-*`    | DOM distribution, stale inventory, risk  |
| Market Opportunity   | `/api/analytics/market-opportunity` | Opportunity scores by segment        |
| Competitors          | `/api/competitors`              | Competitor list & details                |
| Alerts               | `/api/alerts`                   | Alert feed with type/severity filters    |
| News                 | `/api/news`                     | Market news articles                     |
| Social Media         | `/api/social-media`             | Social posts & sentiment summary         |
| Seed Data            | `POST /api/seed`                | Load demo data                           |

---

## Dashboard Pages

| Page                  | Description                                                                 |
|-----------------------|-----------------------------------------------------------------------------|
| **Dashboard**         | KPI cards, price trend chart, heat map, recent alerts, latest news          |
| **Price Tracker**     | 90-day price trends, competitor price comparison, price distribution        |
| **Listing Velocity**  | New vs. sold bar chart, absorption rate trend, area velocity table          |
| **Market Heat Index** | Heat tiles (0–100) per area, 30-day heat trend, component radar            |
| **Benchmarking**      | Competitor rankings across 6 dimensions, score bar chart, radar overlay     |
| **Inventory Aging**   | DOM distribution, aging by type & price, stale rate KPIs, at-risk listings |
| **Opportunities**     | Area opportunity tiles, top-10 segment chart, component radar, full table   |
| **Competitors**       | Market share table, doughnut chart, avg price bar chart                     |
| **Alerts**            | Filterable alert feed (price, velocity, heat, sentiment)                    |
| **News & Social**     | News feed, social media feed, sentiment-by-platform chart                   |

---

## Documentation

| Document                        | Description                                                    |
|---------------------------------|----------------------------------------------------------------|
| [DATA_STRATEGY.md](DATA_STRATEGY.md) | Update frequency, normalization, deduplication, anti-scraping |
| [SCALABILITY_AND_COMPLIANCE.md](SCALABILITY_AND_COMPLIANCE.md) | Scalability plan & legal/compliance considerations |

---

*Last updated: March 2026*

