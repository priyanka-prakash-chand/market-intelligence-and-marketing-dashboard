"""Pydantic schemas for API request/response validation."""

from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel


# ── Competitor ────────────────────────────────────────────────────────────────
class CompetitorBase(BaseModel):
    name: str
    website: Optional[str] = None
    logo_url: Optional[str] = None
    description: Optional[str] = None
    market_share_pct: float = 0.0

class CompetitorOut(CompetitorBase):
    id: int
    is_active: bool
    listing_count: int = 0
    avg_price: float = 0.0
    created_at: datetime
    class Config:
        from_attributes = True


# ── Listing ───────────────────────────────────────────────────────────────────
class ListingOut(BaseModel):
    id: int
    competitor_id: int
    title: str
    address: Optional[str]
    area: str
    property_type: Optional[str]
    price: float
    price_per_sqft: Optional[float]
    bedrooms: Optional[int]
    bathrooms: Optional[float]
    sqft: Optional[float]
    status: str
    days_on_market: int
    listed_at: Optional[datetime]
    class Config:
        from_attributes = True


# ── Price Tracker ─────────────────────────────────────────────────────────────
class PricePoint(BaseModel):
    date: str
    avg_price: float
    median_price: float
    min_price: float
    max_price: float
    count: int

class PriceTrackerResponse(BaseModel):
    area: Optional[str]
    competitor_id: Optional[int]
    trend: str  # "rising", "falling", "stable"
    change_pct: float
    data_points: List[PricePoint]


# ── Listing Velocity ──────────────────────────────────────────────────────────
class VelocityPoint(BaseModel):
    date: str
    new_listings: int
    sold_listings: int
    delisted: int
    net_change: int
    absorption_rate: float  # sold / total active

class ListingVelocityResponse(BaseModel):
    area: Optional[str]
    avg_daily_new: float
    avg_daily_sold: float
    current_absorption_rate: float
    velocity_trend: str
    data_points: List[VelocityPoint]


# ── Market Heat Index ─────────────────────────────────────────────────────────
class HeatIndexComponent(BaseModel):
    name: str
    value: float
    weight: float
    contribution: float

class AreaHeatIndex(BaseModel):
    area: str
    heat_index: float  # 0–100
    label: str  # "Cold", "Cool", "Warm", "Hot", "On Fire"
    components: List[HeatIndexComponent]

class MarketHeatResponse(BaseModel):
    overall_heat: float
    areas: List[AreaHeatIndex]


# ── Alerts ────────────────────────────────────────────────────────────────────
class AlertOut(BaseModel):
    id: int
    alert_type: str
    severity: str
    title: str
    message: Optional[str]
    area: Optional[str]
    is_read: bool
    created_at: datetime
    class Config:
        from_attributes = True


# ── News ──────────────────────────────────────────────────────────────────────
class NewsOut(BaseModel):
    id: int
    source: Optional[str]
    title: str
    summary: Optional[str]
    area: Optional[str]
    sentiment_score: float
    published_at: Optional[datetime]
    class Config:
        from_attributes = True


# ── Social Media ──────────────────────────────────────────────────────────────
class SocialMediaOut(BaseModel):
    id: int
    platform: Optional[str]
    author: Optional[str]
    content: Optional[str]
    area: Optional[str]
    sentiment_score: float
    engagement_score: float
    posted_at: Optional[datetime]
    class Config:
        from_attributes = True


# ── Competitor Benchmarking ───────────────────────────────────────────────────
class BenchmarkDimension(BaseModel):
    score: float
    weight: float
    contribution: float
    detail: str = ""

class CompetitorBenchmark(BaseModel):
    competitor_id: int
    competitor_name: str
    market_share_pct: float
    benchmark_score: float
    rank: int = 0
    dimensions: dict  # dim_name → BenchmarkDimension

class BenchmarkResponse(BaseModel):
    area_filter: Optional[str]
    competitors: List[CompetitorBenchmark]
    market_summary: dict


# ── Inventory Aging ──────────────────────────────────────────────────────────
class AgingBand(BaseModel):
    band: str
    count: int
    pct: float

class AgingSummaryStats(BaseModel):
    avg: float = 0
    median: int = 0
    min: int = 0
    max: int = 0
    p25: int = 0
    p75: int = 0

class AtRiskListing(BaseModel):
    id: int
    title: str
    area: Optional[str]
    price: float
    property_type: Optional[str]
    days_on_market: int
    area_avg_dom: float
    overage_factor: float

class AgingOverviewResponse(BaseModel):
    area: Optional[str]
    total_active: int
    aging_distribution: List[AgingBand]
    stale_inventory_rate: float
    summary_stats: dict
    by_property_type: List[dict]
    by_price_bracket: List[dict]
    at_risk_listings: List[AtRiskListing]


# ── Market Opportunity ───────────────────────────────────────────────────────
class OpportunityComponent(BaseModel):
    score: float
    weight: float
    contribution: float

class SegmentOpportunity(BaseModel):
    area: str
    property_type: str
    active_listings: int
    opportunity_score: float
    label: str
    components: dict  # dim_name → OpportunityComponent

class AreaOpportunity(BaseModel):
    area: str
    opportunity_score: float
    label: str
    segment_count: int

class OpportunityResponse(BaseModel):
    segments: List[SegmentOpportunity]
    top_opportunities: List[SegmentOpportunity]
    area_scores: List[AreaOpportunity]


# ── Dashboard Summary ─────────────────────────────────────────────────────────
class DashboardSummary(BaseModel):
    total_listings: int
    total_competitors: int
    avg_price: float
    median_price: float
    total_alerts_unread: int
    market_heat_overall: float
    top_area: str
    price_trend: str
    areas: List[str]
    recent_alerts: List[AlertOut]

