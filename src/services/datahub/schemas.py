"""Canonical schemas for Data Hub."""

from datetime import datetime, timezone

from pydantic import BaseModel, Field


class Quote(BaseModel):
    """Real-time quote with provenance."""

    symbol: str
    asset_class: str = "equity"
    price: float
    bid: float | None = None
    ask: float | None = None
    change: float | None = None
    change_pct: float | None = None
    volume: float | None = None
    ts: datetime
    source: str
    latency_ms: float | None = None


class CandleHub(BaseModel):
    """OHLCV candle with provenance."""

    symbol: str
    tf: str
    o: float
    h: float
    l: float
    c: float
    v: float
    start_ts: datetime
    end_ts: datetime
    source: str


class NewsItemHub(BaseModel):
    """News item with provenance and credibility."""

    id: str
    title: str
    summary: str = ""
    url: str
    source_name: str
    source_tier: int = 2
    published_at: datetime
    fetched_at: datetime
    symbols: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    credibility_score: float = 0.5
    dedupe_cluster_id: str | None = None
    vendor: str = ""
    endpoint: str = ""
