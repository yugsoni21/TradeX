"""Pytest fixtures."""

from datetime import datetime

import pytest

from src.config import AppConfig, FillModelConfig, RiskConfig
from src.models import Candle, CandleWithIndicators, OrderRequest, OrderSide, Position, Signal, SignalDirection


@pytest.fixture
def sample_candles() -> list[Candle]:
    """Sample candles for testing."""
    base = 100.0
    candles = []
    for i in range(50):
        o = base + i * 0.5
        h = o + 1
        l = o - 0.5
        c = o + 0.3
        candles.append(
            Candle(
                symbol="SPY",
                open=o,
                high=h,
                low=l,
                close=c,
                volume=1_000_000,
                timestamp=datetime(2023, 1, 1) + __import__("datetime").timedelta(days=i),
                interval="1D",
            )
        )
    return candles


@pytest.fixture
def risk_config() -> RiskConfig:
    return RiskConfig(
        max_position_pct=0.1,
        max_total_exposure_pct=0.5,
        max_positions=5,
        max_daily_loss_pct=0.02,
        max_daily_loss_abs=500,
        cooldown_after_losses=3,
    )


@pytest.fixture
def fill_config() -> FillModelConfig:
    return FillModelConfig(
        market_slippage_atr_fraction=0.1,
        spread_fraction=0.5,
        commission_per_share=0.001,
    )
