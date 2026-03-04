"""SQLAlchemy data models for Market Intelligence system."""

from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Float, Text, DateTime,
    ForeignKey, Boolean, Index,
)
from sqlalchemy.orm import relationship
from database import Base


class Competitor(Base):
    __tablename__ = "competitors"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False, unique=True)
    website = Column(String(500))
    logo_url = Column(String(500))
    description = Column(Text)
    market_share_pct = Column(Float, default=0.0)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    listings = relationship("Listing", back_populates="competitor", cascade="all, delete-orphan")


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        Index("ix_listings_area_status", "area", "status"),
        Index("ix_listings_competitor_area", "competitor_id", "area"),
    )

    id = Column(Integer, primary_key=True, index=True)
    competitor_id = Column(Integer, ForeignKey("competitors.id"), nullable=False)
    external_id = Column(String(200))  # ID from source platform
    content_hash = Column(String(64), index=True)  # SHA-256 for dedup

    title = Column(String(500), nullable=False)
    description = Column(Text)
    address = Column(String(500))
    area = Column(String(200), index=True)
    city = Column(String(200))
    state = Column(String(100))
    zip_code = Column(String(20))
    latitude = Column(Float)
    longitude = Column(Float)

    property_type = Column(String(100))  # apartment, house, condo, commercial
    bedrooms = Column(Integer)
    bathrooms = Column(Float)
    sqft = Column(Float)
    price = Column(Float, nullable=False)
    price_per_sqft = Column(Float)

    status = Column(String(50), default="active")  # active, sold, pending, delisted
    days_on_market = Column(Integer, default=0)
    listed_at = Column(DateTime)
    sold_at = Column(DateTime)
    source_url = Column(String(500))

    first_seen = Column(DateTime, default=datetime.utcnow)
    last_seen = Column(DateTime, default=datetime.utcnow)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    competitor = relationship("Competitor", back_populates="listings")
    price_history = relationship("PriceHistory", back_populates="listing", cascade="all, delete-orphan")


class PriceHistory(Base):
    __tablename__ = "price_history"
    __table_args__ = (
        Index("ix_price_history_listing_date", "listing_id", "recorded_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    listing_id = Column(Integer, ForeignKey("listings.id"), nullable=False)
    price = Column(Float, nullable=False)
    price_change_pct = Column(Float, default=0.0)
    recorded_at = Column(DateTime, default=datetime.utcnow)

    listing = relationship("Listing", back_populates="price_history")


class NewsArticle(Base):
    __tablename__ = "news_articles"

    id = Column(Integer, primary_key=True, index=True)
    content_hash = Column(String(64), index=True, unique=True)
    source = Column(String(200))
    source_url = Column(String(500))
    title = Column(String(500), nullable=False)
    summary = Column(Text)
    full_text = Column(Text)
    area = Column(String(200), index=True)
    sentiment_score = Column(Float, default=0.0)  # -1.0 to 1.0
    relevance_score = Column(Float, default=0.0)  # 0.0 to 1.0
    published_at = Column(DateTime)
    collected_at = Column(DateTime, default=datetime.utcnow)


class SocialMediaPost(Base):
    __tablename__ = "social_media_posts"

    id = Column(Integer, primary_key=True, index=True)
    content_hash = Column(String(64), index=True, unique=True)
    platform = Column(String(50))  # twitter, reddit, facebook, instagram
    author = Column(String(200))
    content = Column(Text)
    area = Column(String(200), index=True)
    sentiment_score = Column(Float, default=0.0)
    engagement_score = Column(Float, default=0.0)  # likes + shares + comments
    url = Column(String(500))
    posted_at = Column(DateTime)
    collected_at = Column(DateTime, default=datetime.utcnow)


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    alert_type = Column(String(100), nullable=False)  # price_change, velocity_spike, heat_index
    severity = Column(String(20), default="info")  # info, warning, critical
    title = Column(String(500), nullable=False)
    message = Column(Text)
    area = Column(String(200), index=True)
    competitor_id = Column(Integer, ForeignKey("competitors.id"), nullable=True)
    is_read = Column(Boolean, default=False)
    metadata_json = Column(Text)  # JSON string with extra context
    created_at = Column(DateTime, default=datetime.utcnow)


class MarketMetric(Base):
    __tablename__ = "market_metrics"
    __table_args__ = (
        Index("ix_market_metrics_area_date", "area", "recorded_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    area = Column(String(200), nullable=False)
    metric_type = Column(String(100), nullable=False)  # heat_index, avg_price, velocity, etc.
    value = Column(Float, nullable=False)
    metadata_json = Column(Text)
    recorded_at = Column(DateTime, default=datetime.utcnow)

