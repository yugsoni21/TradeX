"""Tests for strategies."""

from datetime import datetime

import pytest

from src.indicators import add_indicators
from src.strategies import get_strategy


def test_momentum_mean_reversion_strategy(sample_candles) -> None:
    candles_ind = add_indicators(sample_candles, ema_fast=9, ema_slow=21)
    candles_dict = {"SPY": candles_ind}
    strategy = get_strategy("momentum_mean_reversion", {"lookback_periods": 20})
    signals = strategy.generate_signals(candles_dict, {}, datetime(2023, 2, 20))
    assert isinstance(signals, list)


def test_vwap_ema_strategy(sample_candles) -> None:
    candles_ind = add_indicators(sample_candles, ema_fast=9, ema_slow=21)
    candles_dict = {"SPY": candles_ind}
    strategy = get_strategy("vwap_ema_crossover", {"ema_fast": 9, "ema_slow": 21})
    signals = strategy.generate_signals(candles_dict, {}, datetime(2023, 2, 20))
    assert isinstance(signals, list)


def test_unknown_strategy() -> None:
    with pytest.raises(ValueError, match="Unknown strategy"):
        get_strategy("unknown", {})
