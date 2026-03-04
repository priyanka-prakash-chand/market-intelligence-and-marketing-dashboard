"""
Seed Data Generator.

Generates realistic market intelligence demo data for all entities.
Run via POST /api/seed or directly: python seed_data.py
"""

import json
import random
import hashlib
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from database import SessionLocal, init_db
from models import (
    Competitor, Listing, PriceHistory,
    NewsArticle, SocialMediaPost, Alert, MarketMetric,
)

# ── Configuration ─────────────────────────────────────────────────────────────

COMPETITORS = [
    {"name": "Apex Realty", "website": "https://apexrealty.example.com", "market_share_pct": 22.5,
     "description": "Leading luxury real estate firm with a focus on premium urban properties."},
    {"name": "HomeVista Group", "website": "https://homevista.example.com", "market_share_pct": 18.3,
     "description": "Full-service brokerage specializing in residential sales and rentals."},
    {"name": "UrbanNest Properties", "website": "https://urbannest.example.com", "market_share_pct": 15.7,
     "description": "Tech-forward real estate company focused on millennial first-time buyers."},
    {"name": "Skyline Brokers", "website": "https://skylinebrokers.example.com", "market_share_pct": 12.1,
     "description": "Commercial and high-rise specialist with strong downtown presence."},
    {"name": "GreenField Estates", "website": "https://greenfield.example.com", "market_share_pct": 10.8,
     "description": "Suburban and family-oriented properties with emphasis on green living."},
    {"name": "Metro Living Co.", "website": "https://metroliving.example.com", "market_share_pct": 8.4,
     "description": "Affordable urban housing solutions and property management services."},
]

AREAS = {
    "Downtown": {"base_price": 650000, "heat": 0.85, "volatility": 0.15},
    "Midtown": {"base_price": 520000, "heat": 0.72, "volatility": 0.10},
    "Uptown": {"base_price": 480000, "heat": 0.60, "volatility": 0.08},
    "Westside": {"base_price": 750000, "heat": 0.90, "volatility": 0.18},
    "Eastside": {"base_price": 420000, "heat": 0.55, "volatility": 0.12},
    "Suburbia Heights": {"base_price": 380000, "heat": 0.45, "volatility": 0.07},
    "Lakefront": {"base_price": 880000, "heat": 0.88, "volatility": 0.20},
    "Tech District": {"base_price": 700000, "heat": 0.82, "volatility": 0.16},
}

PROPERTY_TYPES = ["apartment", "house", "condo", "townhouse"]
STREETS = ["Main", "Oak", "Pine", "Elm", "Cedar", "Maple", "Birch", "Walnut", "Park", "Lake"]
ADJECTIVES = ["Stunning", "Spacious", "Modern", "Charming", "Luxury", "Renovated", "Cozy", "Elegant"]


def seed_all(db: Session):
    """Generate complete demo dataset."""
    _clear_existing(db)

    competitors = _seed_competitors(db)
    _seed_listings(db, competitors)
    _seed_news(db)
    _seed_social_media(db)
    _seed_alerts(db, competitors)
    _seed_market_metrics(db)

    db.commit()
    print("✅ Seed data generated successfully!")


def _clear_existing(db: Session):
    """Remove existing data."""
    for model in [MarketMetric, Alert, SocialMediaPost, NewsArticle, PriceHistory, Listing, Competitor]:
        db.query(model).delete()
    db.commit()


def _seed_competitors(db: Session):
    """Create competitor records."""
    competitors = []
    for data in COMPETITORS:
        c = Competitor(**data)
        db.add(c)
        db.flush()
        competitors.append(c)
    return competitors


def _seed_listings(db: Session, competitors):
    """Generate 300+ listings with price history."""
    now = datetime.utcnow()

    for competitor in competitors:
        # Each competitor gets 40-70 listings
        num_listings = random.randint(40, 70)
        for _ in range(num_listings):
            area_name = random.choice(list(AREAS.keys()))
            area = AREAS[area_name]
            prop_type = random.choice(PROPERTY_TYPES)

            bedrooms = random.randint(1, 5)
            bathrooms = random.choice([1, 1.5, 2, 2.5, 3, 3.5])
            sqft = random.randint(500, 4500)

            # Price based on area base + type + size
            base = area["base_price"]
            size_factor = sqft / 1500
            type_mult = {"apartment": 0.8, "house": 1.2, "condo": 0.9, "townhouse": 1.0}
            price = base * size_factor * type_mult[prop_type] * random.uniform(0.8, 1.3)
            price = round(price, -2)

            days_ago = random.randint(0, 120)
            listed_at = now - timedelta(days=days_ago)

            status_weights = {"active": 55, "pending": 15, "sold": 25, "delisted": 5}
            status = random.choices(
                list(status_weights.keys()),
                weights=list(status_weights.values()),
            )[0]

            sold_at = None
            if status == "sold":
                sold_at = listed_at + timedelta(days=random.randint(5, 60))
                if sold_at > now:
                    sold_at = now - timedelta(days=random.randint(1, 5))

            ext_id = f"{competitor.name[:3].upper()}_{random.randint(10000, 99999)}"
            content_hash = hashlib.sha256(
                f"{competitor.name}:{ext_id}".encode()
            ).hexdigest()

            street = random.choice(STREETS)
            listing = Listing(
                competitor_id=competitor.id,
                external_id=ext_id,
                content_hash=content_hash,
                title=f"{random.choice(ADJECTIVES)} {prop_type.title()} in {area_name}",
                description=f"Beautiful {bedrooms}BR/{bathrooms}BA {prop_type} with modern finishes.",
                address=f"{random.randint(100, 9999)} {street} Street",
                area=area_name,
                city="Metropolis",
                state="CA",
                zip_code=f"9{random.randint(1000, 9999)}",
                property_type=prop_type,
                bedrooms=bedrooms,
                bathrooms=bathrooms,
                sqft=sqft,
                price=price,
                price_per_sqft=round(price / sqft, 2) if sqft else None,
                status=status,
                days_on_market=days_ago,
                listed_at=listed_at,
                sold_at=sold_at,
                first_seen=listed_at,
                last_seen=now,
                source_url=f"https://{competitor.name.lower().replace(' ', '')}.example.com/listing/{ext_id}",
            )
            db.add(listing)
            db.flush()

            # Generate price history (3-8 data points per listing)
            _seed_price_history(db, listing, days_ago, area["volatility"])


def _seed_price_history(db: Session, listing, days_ago: int, volatility: float):
    """Generate realistic price history for a listing."""
    current_price = listing.price
    num_points = random.randint(3, 8)
    step = max(1, days_ago // num_points)

    price = current_price * random.uniform(0.95, 1.08)  # Initial price may differ

    for i in range(num_points):
        recorded = listing.listed_at + timedelta(days=i * step)
        change_pct = random.uniform(-volatility * 100, volatility * 50)
        price = price * (1 + change_pct / 100)

        ph = PriceHistory(
            listing_id=listing.id,
            price=round(price, 2),
            price_change_pct=round(change_pct, 2),
            recorded_at=recorded,
        )
        db.add(ph)

    # Final point matches current price
    ph = PriceHistory(
        listing_id=listing.id,
        price=current_price,
        price_change_pct=round(((current_price - price) / price) * 100 if price else 0, 2),
        recorded_at=datetime.utcnow(),
    )
    db.add(ph)


def _seed_news(db: Session):
    """Generate 60+ news articles."""
    sources = ["MarketWatch", "Bloomberg RE", "HousingWire", "Inman News", "The Real Deal", "Zillow Research"]
    templates = [
        ("{area} Home Prices Surge {pct}% Year-Over-Year", 0.4),
        ("New Luxury Development Announced in {area}", 0.6),
        ("Market Cooldown Expected in {area} as Rates Rise", -0.4),
        ("Tech Expansion Drives {area} Housing Demand", 0.7),
        ("Inventory Shortage Intensifies in {area} Market", -0.2),
        ("Transit Improvements Boost {area} Property Values", 0.6),
        ("{area} Zoning Changes Could Unlock Housing Supply", 0.3),
        ("Investors Target {area} Amid Rising Rental Yields", 0.5),
        ("Construction Costs Rise {pct}% Affecting {area} Projects", -0.3),
        ("{area} Records Highest Sales Volume in 5 Years", 0.7),
        ("First-Time Buyers Priced Out of {area} Market", -0.5),
        ("{area} Commercial Real Estate Sees Strong Q4 Demand", 0.4),
        ("Flood Risk Assessment Updates Impact {area} Valuations", -0.6),
        ("Remote Work Trend Boosts Suburban {area} Prices", 0.3),
        ("{area} Rental Market Tightens as Vacancy Hits Record Low", 0.2),
    ]

    now = datetime.utcnow()
    for i in range(65):
        area = random.choice(list(AREAS.keys()))
        template, sentiment = random.choice(templates)
        title = template.format(area=area, pct=random.randint(3, 15))
        content_hash = hashlib.sha256(f"news_{i}_{title}".encode()).hexdigest()

        article = NewsArticle(
            content_hash=content_hash,
            source=random.choice(sources),
            source_url=f"https://news.example.com/article/{random.randint(10000, 99999)}",
            title=title,
            summary=f"Market analysis covering recent developments in the {area} area.",
            area=area,
            sentiment_score=round(sentiment + random.uniform(-0.2, 0.2), 2),
            relevance_score=round(random.uniform(0.5, 1.0), 2),
            published_at=now - timedelta(hours=random.randint(0, 168)),
            collected_at=now - timedelta(hours=random.randint(0, 24)),
        )
        db.add(article)


def _seed_social_media(db: Session):
    """Generate 100+ social media posts."""
    platforms = ["twitter", "reddit", "facebook", "instagram"]
    templates = [
        ("Just saw a {area} listing for ${price}k — market is insane! 🏠", 0.2),
        ("Prices in {area} finally dropping? Seeing more reductions 📉", -0.4),
        ("Toured 5 homes in {area} today. Bidding wars everywhere.", 0.1),
        ("New construction in {area} looks amazing. Great amenities!", 0.7),
        ("Rent in {area} is unreal. Considering buying instead.", -0.3),
        ("Sold my {area} condo above asking! 🎉", 0.8),
        ("{area} market feels overheated. Waiting for correction.", -0.5),
        ("Best area for investment? I'd say {area}!", 0.6),
        ("Open house in {area} had 40+ visitors. Crazy demand.", 0.2),
        ("{area} zoning update could be game-changing for prices.", 0.4),
        ("Moving to {area} next month. Anyone have tips?", 0.3),
        ("Can't believe {area} prices. How do people afford this?", -0.6),
    ]

    now = datetime.utcnow()
    for i in range(120):
        area = random.choice(list(AREAS.keys()))
        platform = random.choice(platforms)
        template, sentiment = random.choice(templates)
        content = template.format(area=area, price=random.randint(200, 1500))
        content_hash = hashlib.sha256(f"social_{i}_{content}".encode()).hexdigest()

        post = SocialMediaPost(
            content_hash=content_hash,
            platform=platform,
            author=f"user_{random.randint(1000, 9999)}",
            content=content,
            area=area,
            sentiment_score=round(sentiment + random.uniform(-0.25, 0.25), 2),
            engagement_score=round(random.uniform(1, 500), 0),
            url=f"https://{platform}.example.com/post/{random.randint(100000, 999999)}",
            posted_at=now - timedelta(minutes=random.randint(0, 10080)),
            collected_at=now - timedelta(minutes=random.randint(0, 60)),
        )
        db.add(post)


def _seed_alerts(db: Session, competitors):
    """Generate sample alerts."""
    now = datetime.utcnow()
    areas = list(AREAS.keys())

    alerts_data = [
        {"type": "price_change", "sev": "critical",
         "title": "Price surged 12.5% — Luxury Condo in Westside",
         "msg": "Listing price increased from $890,000 to $1,001,250", "area": "Westside"},
        {"type": "price_change", "sev": "warning",
         "title": "Price dropped 7.2% — Modern Apartment in Downtown",
         "msg": "Listing price decreased from $650,000 to $603,200", "area": "Downtown"},
        {"type": "velocity_spike", "sev": "warning",
         "title": "Listing velocity spike in Tech District (2.8× normal)",
         "msg": "28 new listings today vs. 10.0 daily average", "area": "Tech District"},
        {"type": "velocity_spike", "sev": "critical",
         "title": "Listing velocity spike in Lakefront (3.5× normal)",
         "msg": "35 new listings today vs. 10.0 daily average", "area": "Lakefront"},
        {"type": "heat_index", "sev": "critical",
         "title": "Westside market is On Fire 🔥 (Heat Index: 92)",
         "msg": "Heat index exceeded alert threshold of 80", "area": "Westside"},
        {"type": "heat_index", "sev": "warning",
         "title": "Lakefront market is Hot (Heat Index: 85)",
         "msg": "Heat index approaching critical levels", "area": "Lakefront"},
        {"type": "sentiment_shift", "sev": "warning",
         "title": "Negative sentiment shift in Eastside",
         "msg": "Recent news sentiment dropped to -0.35 from baseline 0.15", "area": "Eastside"},
        {"type": "price_change", "sev": "warning",
         "title": "Price increased 6.1% — Charming House in Midtown",
         "msg": "Listing price increased from $520,000 to $551,720", "area": "Midtown"},
    ]

    for i, data in enumerate(alerts_data):
        alert = Alert(
            alert_type=data["type"],
            severity=data["sev"],
            title=data["title"],
            message=data["msg"],
            area=data["area"],
            competitor_id=random.choice(competitors).id if random.random() > 0.3 else None,
            is_read=random.random() > 0.6,
            created_at=now - timedelta(hours=random.randint(0, 72)),
        )
        db.add(alert)


def _seed_market_metrics(db: Session):
    """Generate historical market metrics for trends."""
    now = datetime.utcnow()

    for area_name, area_cfg in AREAS.items():
        base_heat = area_cfg["heat"] * 100
        for day in range(30):
            date = now - timedelta(days=30 - day)
            noise = random.uniform(-5, 5)
            trend = day * 0.2  # slight upward trend

            metric = MarketMetric(
                area=area_name,
                metric_type="heat_index",
                value=round(max(0, min(100, base_heat + noise + trend)), 1),
                metadata_json=json.dumps({"day": day}),
                recorded_at=date,
            )
            db.add(metric)

            # Also store average price metric
            price_metric = MarketMetric(
                area=area_name,
                metric_type="avg_price",
                value=round(area_cfg["base_price"] * (1 + random.uniform(-0.03, 0.05)), 2),
                recorded_at=date,
            )
            db.add(price_metric)


if __name__ == "__main__":
    init_db()
    db = SessionLocal()
    try:
        seed_all(db)
    finally:
        db.close()

