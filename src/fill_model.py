"""Simulation fill model for backtest and paper trading."""

import random
from datetime import datetime
from uuid import uuid4

from src.config import FillModelConfig
from src.models import CandleWithIndicators, Fill, Order, OrderRequest, OrderSide, OrderType


class SimulationFillModel:
    """
    Deterministic-capable fill model.
    market_slippage = max(spread/2, k * ATR)
    limit fill probability heuristic.
    """

    def __init__(self, config: FillModelConfig, seed: int | None = None) -> None:
        self.config = config
        self._rng = random.Random(seed)

    def simulate_market_fill(
        self,
        order: OrderRequest,
        candle: CandleWithIndicators | None,
        side: OrderSide,
    ) -> tuple[float, float]:
        """
        Simulate market order fill. Returns (fill_price, commission).
        """
        # Use close as reference price
        ref_price = candle.close if candle else 0.0
        spread = (candle.high - candle.low) if candle and candle.high > candle.low else ref_price * 0.001
        atr = candle.atr if candle and candle.atr else spread
        slippage_atr = self.config.market_slippage_atr_fraction * atr
        slippage_spread = self.config.spread_fraction * spread / 2
        slippage = max(slippage_atr, slippage_spread)
        if side == OrderSide.BUY:
            fill_price = ref_price + slippage
        else:
            fill_price = ref_price - slippage
        commission = order.quantity * self.config.commission_per_share
        return fill_price, commission

    def simulate_limit_fill(
        self,
        order: OrderRequest,
        candle: CandleWithIndicators | None,
        side: OrderSide,
    ) -> tuple[bool, float, float]:
        """
        Simulate limit order fill. Returns (filled, fill_price, commission).
        """
        if not order.limit_price or not candle:
            return False, 0.0, 0.0
        # Heuristic: fill if price crossed limit
        if side == OrderSide.BUY and candle.low <= order.limit_price:
            fill_price = order.limit_price
        elif side == OrderSide.SELL and candle.high >= order.limit_price:
            fill_price = order.limit_price
        else:
            return False, 0.0, 0.0
        # Probability modifier
        prob = self.config.limit_fill_probability_base
        if self._rng.random() > prob:
            return False, 0.0, 0.0
        commission = order.quantity * self.config.commission_per_share
        return True, fill_price, commission

    def create_fill(
        self,
        order_id: str,
        order: OrderRequest,
        fill_price: float,
        commission: float,
        timestamp: datetime,
        is_simulated: bool = True,
    ) -> Fill:
        """Create fill record."""
        return Fill(
            id=str(uuid4()),
            order_id=order_id,
            symbol=order.symbol,
            side=order.side,
            quantity=order.quantity,
            price=fill_price,
            commission=commission,
            timestamp=timestamp,
            is_simulated=is_simulated,
        )
