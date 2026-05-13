"""Integration test for backtest."""

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from src.config import AppConfig
from src.backtest import run_backtest
from src.models import Candle


def _mock_get_candles(symbol: str, start: datetime, end: datetime, interval: str = "1D") -> list[Candle]:
    """Mock candles for SPY."""
    from datetime import timedelta
    candles = []
    current = start
    base = 400.0
    for _ in range(126):
        candles.append(
            Candle(
                symbol=symbol,
                open=base,
                high=base + 2,
                low=base - 1,
                close=base + 0.5,
                volume=1_000_000,
                timestamp=current,
                interval=interval,
            )
        )
        base += 0.3
        current = current + timedelta(days=1)
    return candles


@pytest.fixture
def backtest_config() -> AppConfig:
    data = {
        "mode": "backtest",
        "start_date": "2023-01-01",
        "end_date": "2023-06-01",
        "symbols": ["SPY"],
        "strategy": {"name": "momentum_mean_reversion", "params": {"lookback_periods": 20}},
        "fill_model": {"market_slippage_atr_fraction": 0.1, "spread_fraction": 0.5},
        "risk": {"max_position_pct": 0.1, "max_positions": 5},
    }
    return AppConfig.model_validate(data)


def test_backtest_runs(backtest_config) -> None:
    with patch("src.backtest.get_data_provider") as mock_get:
        mock_provider = type("MockProvider", (), {"get_candles": _mock_get_candles})()
        mock_get.return_value = mock_provider
        result = run_backtest(backtest_config)
    assert "error" not in result
    assert "metrics" in result
    metrics = result["metrics"]
    assert "total_return" in metrics
    assert "run_id" in result
