"""Tests for risk manager."""

import pytest

from src.models import OrderRequest, OrderSide, Position
from src.risk import DefaultRiskManager


def test_check_order_allowed(risk_config) -> None:
    rm = DefaultRiskManager(risk_config)
    req = OrderRequest(symbol="SPY", side=OrderSide.BUY, quantity=10, limit_price=400)
    positions = {}
    allowed, reason = rm.check_order(req, positions, 100_000, 0, 0, None, None)
    assert allowed
    assert reason == "OK"


def test_check_order_daily_loss_limit(risk_config) -> None:
    rm = DefaultRiskManager(risk_config)
    req = OrderRequest(symbol="SPY", side=OrderSide.BUY, quantity=10, limit_price=400)
    positions = {}
    allowed, _ = rm.check_order(req, positions, 100_000, -3000, 0, None, None)
    assert not allowed


def test_check_order_cooldown(risk_config) -> None:
    rm = DefaultRiskManager(risk_config)
    req = OrderRequest(symbol="SPY", side=OrderSide.BUY, quantity=10, limit_price=400)
    positions = {}
    allowed, _ = rm.check_order(req, positions, 100_000, 0, 5, None, None)
    assert not allowed


def test_is_trading_allowed(risk_config) -> None:
    rm = DefaultRiskManager(risk_config)
    allowed, _ = rm.is_trading_allowed(100_000, 0, {}, 0, None, None)
    assert allowed
