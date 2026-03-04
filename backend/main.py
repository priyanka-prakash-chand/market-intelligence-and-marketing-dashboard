"""
Market Intelligence & Monitoring Dashboard — FastAPI Backend
═══════════════════════════════════════════════════════════════

Provides REST API for:
- Dashboard summary & statistics
- Price tracking & trend analysis
- Listing velocity metrics
- Market heat index computation
- Competitor comparison
- Alerts management
- News & social media feeds
- Area-filtered queries
"""

import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, Depends, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

# Resolve UI path relative to this file's location
BASE_DIR = Path(__file__).resolve().parent.parent
UI_DIR = BASE_DIR / "ui"

from database import get_db, init_db
from models import (
    Competitor, Listing, PriceHistory,
    NewsArticle, SocialMediaPost, Alert, MarketMetric,
)
from schemas import (
    CompetitorOut, ListingOut, AlertOut, NewsOut, SocialMediaOut,
    DashboardSummary, PriceTrackerResponse, ListingVelocityResponse,
    MarketHeatResponse, BenchmarkResponse, AgingOverviewResponse,
    OpportunityResponse,
)
from analytics.price_tracker import PriceTracker
from analytics.listing_velocity import ListingVelocity
from analytics.market_heat_index import MarketHeatIndex
from analytics.competitor_benchmarking import CompetitorBenchmarking
from analytics.inventory_aging import InventoryAging
from analytics.market_opportunity import MarketOpportunityScorer
from services.alert_engine import AlertEngine
from seed_data import seed_all

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)

# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Market Intelligence & Monitoring Dashboard",
    description="Competitive market intelligence platform with real-time analytics",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    init_db()
    logger.info("Database initialised")


# ── Serve UI ──────────────────────────────────────────────────────────────────
@app.get("/", include_in_schema=False)
def serve_ui():
    return FileResponse(str(UI_DIR / "index.html"))


# ══════════════════════════════════════════════════════════════════════════════
#  DASHBOARD
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/api/dashboard/summary", response_model=DashboardSummary)
def dashboard_summary(
    area: Optional[str] = Query(None, description="Filter by area"),
    db: Session = Depends(get_db),
):
    """Get overall dashboard summary statistics."""
    base_q = db.query(Listing).filter(Listing.status == "active")
    if area:
        base_q = base_q.filter(Listing.area == area)

    total_listings = base_q.count()
    total_competitors = db.query(Competitor).filter(Competitor.is_active == True).count()

    prices = [l.price for l in base_q.all() if l.price]
    avg_price = sum(prices) / len(prices) if prices else 0
    sorted_prices = sorted(prices)
    median_price = sorted_prices[len(sorted_prices) // 2] if sorted_prices else 0

    unread_alerts = db.query(Alert).filter(Alert.is_read == False).count()

    # Market heat
    heat_calc = MarketHeatIndex(db)
    heat_result = heat_calc.compute_all_areas()

    # Price trend
    tracker = PriceTracker(db)
    trend_data = tracker.get_price_trend(area=area, days=30)

    # Areas list
    areas = [a[0] for a in db.query(Listing.area).distinct().all() if a[0]]

    # Top area by heat
    top_area = heat_result["areas"][0]["area"] if heat_result["areas"] else "N/A"

    # Recent alerts
    recent_alerts = db.query(Alert).order_by(Alert.created_at.desc()).limit(5).all()

    return DashboardSummary(
        total_listings=total_listings,
        total_competitors=total_competitors,
        avg_price=round(avg_price, 2),
        median_price=round(median_price, 2),
        total_alerts_unread=unread_alerts,
        market_heat_overall=heat_result["overall_heat"],
        top_area=top_area,
        price_trend=trend_data["trend"],
        areas=sorted(areas),
        recent_alerts=[AlertOut.model_validate(a) for a in recent_alerts],
    )


# ══════════════════════════════════════════════════════════════════════════════
#  ANALYTICS
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/api/analytics/price-tracker")
def price_tracker(
    area: Optional[str] = None,
    competitor_id: Optional[int] = None,
    days: int = Query(90, ge=7, le=365),
    db: Session = Depends(get_db),
):
    """Get price trend data with daily data points."""
    tracker = PriceTracker(db)
    return tracker.get_price_trend(area=area, competitor_id=competitor_id, days=days)


@app.get("/api/analytics/price-comparison")
def price_comparison(
    area: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Compare pricing across competitors."""
    tracker = PriceTracker(db)
    return tracker.get_price_comparison(area=area)


@app.get("/api/analytics/price-distribution")
def price_distribution(
    area: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Get price distribution statistics."""
    tracker = PriceTracker(db)
    return tracker.get_price_distribution(area=area)


@app.get("/api/analytics/listing-velocity")
def listing_velocity(
    area: Optional[str] = None,
    days: int = Query(30, ge=7, le=180),
    db: Session = Depends(get_db),
):
    """Get listing velocity data with daily data points."""
    velocity = ListingVelocity(db)
    return velocity.get_velocity_data(area=area, days=days)


@app.get("/api/analytics/velocity-comparison")
def velocity_comparison(db: Session = Depends(get_db)):
    """Compare listing velocity across areas."""
    velocity = ListingVelocity(db)
    return velocity.get_area_comparison()


@app.get("/api/analytics/market-heat")
def market_heat(db: Session = Depends(get_db)):
    """Compute market heat index for all areas."""
    heat = MarketHeatIndex(db)
    return heat.compute_all_areas()


@app.get("/api/analytics/heat-history")
def heat_history(
    area: Optional[str] = None,
    days: int = Query(30, ge=7, le=90),
    db: Session = Depends(get_db),
):
    """Get historical heat index data."""
    cutoff = datetime.utcnow() - timedelta(days=days)
    query = db.query(MarketMetric).filter(
        MarketMetric.metric_type == "heat_index",
        MarketMetric.recorded_at >= cutoff,
    )
    if area:
        query = query.filter(MarketMetric.area == area)

    query = query.order_by(MarketMetric.recorded_at)
    metrics = query.all()

    result = {}
    for m in metrics:
        if m.area not in result:
            result[m.area] = []
        result[m.area].append({
            "date": m.recorded_at.strftime("%Y-%m-%d"),
            "value": m.value,
        })
    return result


# ══════════════════════════════════════════════════════════════════════════════
#  COMPETITOR BENCHMARKING (Insight 4)
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/api/analytics/competitor-benchmark")
def competitor_benchmark(
    area: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """
    Multi-dimensional competitor benchmarking.

    Scores each competitor across 6 dimensions (pricing competitiveness,
    market coverage, portfolio diversity, freshness, price aggressiveness,
    area dominance) and produces a composite Benchmark Score (0–100).
    """
    bench = CompetitorBenchmarking(db)
    return bench.get_full_benchmark(area=area)


@app.get("/api/analytics/competitor-head-to-head")
def competitor_head_to_head(
    competitor_a: int = Query(..., description="First competitor ID"),
    competitor_b: int = Query(..., description="Second competitor ID"),
    area: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Compare two competitors side-by-side across all dimensions."""
    bench = CompetitorBenchmarking(db)
    result = bench.get_head_to_head(competitor_a, competitor_b, area=area)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


# ══════════════════════════════════════════════════════════════════════════════
#  INVENTORY AGING (Insight 5)
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/api/analytics/inventory-aging")
def inventory_aging(
    area: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """
    Inventory aging analysis.

    Analyses days-on-market distribution across aging bands, identifies
    stale inventory, and highlights at-risk listings that are aging
    significantly above the area average.
    """
    aging = InventoryAging(db)
    return aging.get_aging_overview(area=area)


@app.get("/api/analytics/inventory-aging-comparison")
def inventory_aging_comparison(db: Session = Depends(get_db)):
    """Compare inventory aging metrics across all areas."""
    aging = InventoryAging(db)
    return aging.get_area_comparison()


@app.get("/api/analytics/turnover-analysis")
def turnover_analysis(
    area: Optional[str] = None,
    days: int = Query(90, ge=7, le=365),
    db: Session = Depends(get_db),
):
    """
    Turnover speed analysis.

    How quickly sold/pending listings moved from listed to closed,
    broken down by property type.
    """
    aging = InventoryAging(db)
    return aging.get_turnover_analysis(area=area, days=days)


# ══════════════════════════════════════════════════════════════════════════════
#  MARKET OPPORTUNITY (Insight 6)
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/api/analytics/market-opportunity")
def market_opportunity(db: Session = Depends(get_db)):
    """
    Market opportunity scoring.

    Identifies under-served or under-valued area × property-type segments
    using supply gap, price momentum, competition density, absorption rate,
    sentiment, and price-per-sqft analysis.
    """
    scorer = MarketOpportunityScorer(db)
    return scorer.score_all_segments()


@app.get("/api/analytics/market-opportunity/{area}")
def market_opportunity_area(
    area: str,
    db: Session = Depends(get_db),
):
    """Score all property-type segments within a specific area."""
    scorer = MarketOpportunityScorer(db)
    return scorer.score_area(area)


# ══════════════════════════════════════════════════════════════════════════════
#  COMPETITORS
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/api/competitors")
def list_competitors(
    area: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """List all competitors with summary stats."""
    competitors = db.query(Competitor).filter(Competitor.is_active == True).all()
    result = []
    for c in competitors:
        listing_q = db.query(Listing).filter(
            Listing.competitor_id == c.id,
            Listing.status == "active",
        )
        if area:
            listing_q = listing_q.filter(Listing.area == area)

        count = listing_q.count()
        avg = db.query(func.avg(Listing.price)).filter(
            Listing.competitor_id == c.id,
            Listing.status == "active",
            *([Listing.area == area] if area else []),
        ).scalar() or 0

        result.append({
            "id": c.id,
            "name": c.name,
            "website": c.website,
            "logo_url": c.logo_url,
            "description": c.description,
            "market_share_pct": c.market_share_pct,
            "is_active": c.is_active,
            "listing_count": count,
            "avg_price": round(avg, 2),
            "created_at": c.created_at.isoformat(),
        })
    return sorted(result, key=lambda x: x["market_share_pct"], reverse=True)


@app.get("/api/competitors/{competitor_id}")
def get_competitor(competitor_id: int, db: Session = Depends(get_db)):
    """Get detailed competitor info with listings."""
    competitor = db.query(Competitor).filter(Competitor.id == competitor_id).first()
    if not competitor:
        raise HTTPException(status_code=404, detail="Competitor not found")

    listings = db.query(Listing).filter(
        Listing.competitor_id == competitor_id
    ).order_by(Listing.listed_at.desc()).limit(50).all()

    return {
        "competitor": {
            "id": competitor.id,
            "name": competitor.name,
            "website": competitor.website,
            "description": competitor.description,
            "market_share_pct": competitor.market_share_pct,
        },
        "listings": [
            {
                "id": l.id, "title": l.title, "area": l.area,
                "price": l.price, "status": l.status,
                "days_on_market": l.days_on_market,
                "property_type": l.property_type,
            }
            for l in listings
        ],
    }


# ══════════════════════════════════════════════════════════════════════════════
#  LISTINGS
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/api/listings")
def list_listings(
    area: Optional[str] = None,
    competitor_id: Optional[int] = None,
    status: Optional[str] = None,
    property_type: Optional[str] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """List listings with filters."""
    query = db.query(Listing)
    if area:
        query = query.filter(Listing.area == area)
    if competitor_id:
        query = query.filter(Listing.competitor_id == competitor_id)
    if status:
        query = query.filter(Listing.status == status)
    if property_type:
        query = query.filter(Listing.property_type == property_type)
    if min_price:
        query = query.filter(Listing.price >= min_price)
    if max_price:
        query = query.filter(Listing.price <= max_price)

    total = query.count()
    listings = query.order_by(Listing.listed_at.desc()).offset(offset).limit(limit).all()

    return {
        "total": total,
        "items": [
            {
                "id": l.id, "competitor_id": l.competitor_id,
                "title": l.title, "address": l.address,
                "area": l.area, "price": l.price,
                "price_per_sqft": l.price_per_sqft,
                "property_type": l.property_type,
                "bedrooms": l.bedrooms, "bathrooms": l.bathrooms,
                "sqft": l.sqft, "status": l.status,
                "days_on_market": l.days_on_market,
                "listed_at": l.listed_at.isoformat() if l.listed_at else None,
            }
            for l in listings
        ],
    }


# ══════════════════════════════════════════════════════════════════════════════
#  ALERTS
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/api/alerts")
def list_alerts(
    area: Optional[str] = None,
    alert_type: Optional[str] = None,
    unread_only: bool = False,
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """List alerts with filters."""
    query = db.query(Alert)
    if area:
        query = query.filter(Alert.area == area)
    if alert_type:
        query = query.filter(Alert.alert_type == alert_type)
    if unread_only:
        query = query.filter(Alert.is_read == False)

    alerts = query.order_by(Alert.created_at.desc()).limit(limit).all()
    return [
        {
            "id": a.id, "alert_type": a.alert_type,
            "severity": a.severity, "title": a.title,
            "message": a.message, "area": a.area,
            "is_read": a.is_read,
            "created_at": a.created_at.isoformat(),
        }
        for a in alerts
    ]


@app.post("/api/alerts/{alert_id}/read")
def mark_alert_read(alert_id: int, db: Session = Depends(get_db)):
    """Mark an alert as read."""
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.is_read = True
    db.commit()
    return {"status": "ok"}


# ══════════════════════════════════════════════════════════════════════════════
#  NEWS & SOCIAL MEDIA
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/api/news")
def list_news(
    area: Optional[str] = None,
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Get latest market news."""
    query = db.query(NewsArticle)
    if area:
        query = query.filter(NewsArticle.area == area)
    articles = query.order_by(NewsArticle.published_at.desc()).limit(limit).all()
    return [
        {
            "id": a.id, "source": a.source, "title": a.title,
            "summary": a.summary, "area": a.area,
            "sentiment_score": a.sentiment_score,
            "published_at": a.published_at.isoformat() if a.published_at else None,
        }
        for a in articles
    ]


@app.get("/api/social-media")
def list_social(
    area: Optional[str] = None,
    platform: Optional[str] = None,
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Get latest social media posts."""
    query = db.query(SocialMediaPost)
    if area:
        query = query.filter(SocialMediaPost.area == area)
    if platform:
        query = query.filter(SocialMediaPost.platform == platform)
    posts = query.order_by(SocialMediaPost.posted_at.desc()).limit(limit).all()
    return [
        {
            "id": p.id, "platform": p.platform,
            "author": p.author, "content": p.content,
            "area": p.area, "sentiment_score": p.sentiment_score,
            "engagement_score": p.engagement_score,
            "posted_at": p.posted_at.isoformat() if p.posted_at else None,
        }
        for p in posts
    ]


@app.get("/api/social-media/sentiment-summary")
def social_sentiment_summary(
    area: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Get sentiment summary by platform."""
    query = db.query(
        SocialMediaPost.platform,
        func.avg(SocialMediaPost.sentiment_score).label("avg_sentiment"),
        func.count(SocialMediaPost.id).label("post_count"),
        func.sum(SocialMediaPost.engagement_score).label("total_engagement"),
    )
    if area:
        query = query.filter(SocialMediaPost.area == area)

    rows = query.group_by(SocialMediaPost.platform).all()
    return [
        {
            "platform": row.platform,
            "avg_sentiment": round(row.avg_sentiment or 0, 3),
            "post_count": row.post_count,
            "total_engagement": round(row.total_engagement or 0, 0),
        }
        for row in rows
    ]


# ══════════════════════════════════════════════════════════════════════════════
#  AREAS
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/api/areas")
def list_areas(db: Session = Depends(get_db)):
    """List all areas with summary stats."""
    areas = [a[0] for a in db.query(Listing.area).distinct().all() if a[0]]
    result = []
    for area in areas:
        active = db.query(func.count(Listing.id)).filter(
            Listing.area == area, Listing.status == "active"
        ).scalar() or 0
        avg_price = db.query(func.avg(Listing.price)).filter(
            Listing.area == area, Listing.status == "active"
        ).scalar() or 0
        result.append({
            "name": area,
            "active_listings": active,
            "avg_price": round(avg_price, 2),
        })
    return sorted(result, key=lambda x: x["active_listings"], reverse=True)


# ══════════════════════════════════════════════════════════════════════════════
#  SEED DATA
# ══════════════════════════════════════════════════════════════════════════════

@app.post("/api/seed")
def seed_database(db: Session = Depends(get_db)):
    """Seed the database with demo data."""
    try:
        seed_all(db)
        return {"status": "ok", "message": "Database seeded with demo data"}
    except Exception as e:
        logger.error(f"Seed failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/run-alerts")
def run_alert_checks(db: Session = Depends(get_db)):
    """Manually trigger alert engine."""
    engine = AlertEngine(db)
    alerts = engine.run_all_checks()
    return {"status": "ok", "new_alerts": len(alerts)}

