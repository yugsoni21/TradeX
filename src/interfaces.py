"""Abstract interfaces for the trading system."""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Protocol

from src.models import Candle, CandleWithIndicators, Fill, Order, OrderRequest, Position, Signal


class DataProvider(ABC):
    """Abstract data provider for market data."""

    @abstractmethod
    def get_candles(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        interval: str = "1D",
    ) -> list[Candle]:
        """Fetch OHLCV candles for a symbol."""
        ...

    @abstractmethod
    def get_latest_candle(self, symbol: str, interval: str = "1D") -> Candle | None:
        """Get the most recent candle (for live)."""
        ...


class Strategy(ABC):
    """Abstract trading strategy."""

    @abstractmethod
    def generate_signals(
        self,
        candles: dict[str, list[CandleWithIndicators]],
        positions: dict[str, Position],
        timestamp: datetime,
    ) -> list[Signal]:
        """Generate trading signals from candles and current positions."""
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        """Strategy name."""
        ...


class RiskManager(ABC):
    """Abstract risk manager."""

    @abstractmethod
    def check_order(
        self,
        order: OrderRequest,
        positions: dict[str, Position],
        equity: float,
        daily_pnl: float,
        consecutive_losses: int,
        current_vol: float | None,
        spread_bps: float | None,
        ref_price: float | None = None,
    ) -> tuple[bool, str]:
        """
        Check if order is allowed. Returns (allowed, reason).
        """
        ...

    @abstractmethod
    def is_trading_allowed(
        self,
        equity: float,
        daily_pnl: float,
        positions: dict[str, Position],
        consecutive_losses: int,
        current_vol: float | None,
        spread_bps: float | None,
    ) -> tuple[bool, str]:
        """Check if trading is allowed in general."""
        ...


class ExecutionBroker(ABC):
    """Abstract execution broker."""

    @abstractmethod
    def submit_order(self, order: OrderRequest) -> Order:
        """Submit order and return order record."""
        ...

    @abstractmethod
    def cancel_order(self, order_id: str) -> bool:
        """Cancel an order."""
        ...

    @abstractmethod
    def get_positions(self) -> dict[str, Position]:
        """Get current positions."""
        ...

    @abstractmethod
    def get_order_status(self, order_id: str) -> Order | None:
        """Get order status."""
        ...


class PortfolioStore(Protocol):
    """Protocol for portfolio/position storage."""

    def get_positions(self) -> dict[str, Position]:
        ...

    def update_position(self, symbol: str, position: Position) -> None:
        ...

    def get_equity(self) -> float:
        ...


class EventHandler(Protocol):
    """Protocol for event handling."""

    def on_signal(self, signal: Signal) -> None:
        ...

    def on_order(self, order: Order) -> None:
        ...

    def on_fill(self, fill: Fill) -> None:
        ...

    def on_risk_event(self, event_type: str, message: str, details: dict) -> None:
        ...
