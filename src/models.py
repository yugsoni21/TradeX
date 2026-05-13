"""Domain models for the trading system."""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"


class OrderStatus(str, Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    FILLED = "filled"
    PARTIAL = "partial"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class SignalDirection(str, Enum):
    LONG = "long"
    SHORT = "short"
    FLAT = "flat"


# --- Market Data ---


class Candle(BaseModel):
    """OHLCV candle."""

    symbol: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    timestamp: datetime
    interval: str = "1D"


class CandleWithIndicators(Candle):
    """Candle with computed indicators."""

    atr: float | None = None
    ema_fast: float | None = None
    ema_slow: float | None = None
    vwap: float | None = None
    volume_sma: float | None = None
    extra: dict[str, float] = Field(default_factory=dict)


# --- Signals ---


class Signal(BaseModel):
    """Trading signal from strategy."""

    symbol: str
    direction: SignalDirection
    strength: float = 1.0
    timestamp: datetime
    strategy_name: str
    metadata: dict[str, Any] = Field(default_factory=dict)


# --- Orders ---


class OrderRequest(BaseModel):
    """Order request to broker."""

    symbol: str
    side: OrderSide
    quantity: float
    order_type: OrderType = OrderType.MARKET
    limit_price: float | None = None
    signal_id: str | None = None


class Order(BaseModel):
    """Order record."""

    id: str
    symbol: str
    side: OrderSide
    quantity: float
    filled_quantity: float = 0
    order_type: OrderType
    limit_price: float | None = None
    status: OrderStatus = OrderStatus.PENDING
    broker_order_id: str | None = None
    signal_id: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime | None = None


class Fill(BaseModel):
    """Fill record."""

    id: str
    order_id: str
    symbol: str
    side: OrderSide
    quantity: float
    price: float
    commission: float = 0
    timestamp: datetime
    is_simulated: bool = False


# --- Positions ---


class Position(BaseModel):
    """Position record."""

    symbol: str
    quantity: float
    avg_entry_price: float
    unrealized_pnl: float = 0
    realized_pnl: float = 0
    last_updated: datetime = Field(default_factory=datetime.utcnow)


# --- Risk ---


class RiskEvent(BaseModel):
    """Risk event log."""

    event_type: str
    message: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    details: dict[str, Any] = Field(default_factory=dict)
