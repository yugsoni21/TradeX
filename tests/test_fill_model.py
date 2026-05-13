"""Tests for fill model."""

from datetime import datetime

import pytest

from src.fill_model import SimulationFillModel
from src.models import CandleWithIndicators, OrderRequest, OrderSide, OrderType


def test_simulate_market_fill(fill_config) -> None:
    fm = SimulationFillModel(fill_config, seed=42)
    req = OrderRequest(symbol="SPY", side=OrderSide.BUY, quantity=10, order_type=OrderType.MARKET)
    candle = CandleWithIndicators(
        symbol="SPY",
        open=400,
        high=401,
        low=399,
        close=400.5,
        volume=1e6,
        timestamp=datetime.utcnow(),
        atr=1.5,
    )
    price, commission = fm.simulate_market_fill(req, candle, OrderSide.BUY)
    assert price >= 400
    assert commission == 10 * 0.001


def test_create_fill(fill_config) -> None:
    fm = SimulationFillModel(fill_config, seed=42)
    req = OrderRequest(symbol="SPY", side=OrderSide.BUY, quantity=10)
    fill = fm.create_fill("ord-1", req, 400.5, 0.01, datetime.utcnow(), is_simulated=True)
    assert fill.symbol == "SPY"
    assert fill.quantity == 10
    assert fill.price == 400.5
    assert fill.is_simulated
