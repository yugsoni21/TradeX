"""Order manager - converts signals to orders and submits via broker."""

from uuid import uuid4

from src.config import RiskConfig
from src.data.symbols import is_crypto
from src.interfaces import ExecutionBroker, RiskManager
from src.models import Order, OrderRequest, OrderSide, OrderType, Position, Signal, SignalDirection


class OrderManager:
    """Manages order flow from signals to execution."""

    def __init__(
        self,
        broker: ExecutionBroker,
        risk_manager: RiskManager,
        risk_config: RiskConfig,
        initial_equity: float,
    ) -> None:
        self.broker = broker
        self.risk_manager = risk_manager
        self.risk_config = risk_config
        self.initial_equity = initial_equity
        self.last_block_reason: str | None = None

    def signal_to_order(
        self,
        signal: Signal,
        positions: dict[str, Position],
        current_price: float,
        equity: float,
        daily_pnl: float,
        consecutive_losses: int,
        current_vol: float | None = None,
        spread_bps: float | None = None,
    ) -> OrderRequest | None:
        """Convert signal to order request if risk allows."""
        if signal.direction == SignalDirection.FLAT:
            pos = positions.get(signal.symbol)
            if not pos or pos.quantity == 0:
                return None
            return OrderRequest(
                symbol=signal.symbol,
                side=OrderSide.SELL if pos.quantity > 0 else OrderSide.BUY,
                quantity=abs(pos.quantity),
                order_type=OrderType.MARKET,
                signal_id=uuid4().hex[:16],
            )

        side = OrderSide.BUY if signal.direction == SignalDirection.LONG else OrderSide.SELL
        max_value = equity * self.risk_config.max_position_pct
        crypto = is_crypto(signal.symbol)
        if getattr(self.risk_config, "use_atr_sizing", True) and current_vol is not None and current_vol > 0 and not crypto:
            atr_pct = current_vol if current_vol <= 1 else current_vol / 100
            vol_scale = 1.0 / (1.0 + max(0, (atr_pct - 0.01) * 20))
            max_value *= max(0.5, min(1.2, vol_scale))
        if crypto:
            max_value *= 1.2
        strength = getattr(signal, "strength", 1.0) or 1.0
        if strength < 0.5:
            max_value *= 0.6
        elif strength >= 0.8:
            max_value *= 1.05
        max_position_value = equity * self.risk_config.max_position_pct
        max_value = min(max_value, max_position_value)
        if current_price <= 0:
            self.last_block_reason = "price_zero"
            return None
        if crypto:
            quantity = round(max_value / current_price, 6)
            min_notional = 10.0
            if quantity * current_price < min_notional:
                self.last_block_reason = "min_notional"
                return None
        else:
            small_capital = equity < 5_000
            if small_capital:
                quantity = round(max_value / current_price, 6)
                min_notional = 15.0
                if quantity * current_price < min_notional:
                    self.last_block_reason = "min_notional"
                    return None
            else:
                quantity = int(max_value / current_price)
        if quantity <= 0:
            self.last_block_reason = "quantity_zero"
            return None

        req = OrderRequest(
            symbol=signal.symbol,
            side=side,
            quantity=float(quantity),
            order_type=OrderType.MARKET,
            signal_id=uuid4().hex[:16],
        )
        req_check = OrderRequest(
            symbol=signal.symbol,
            side=side,
            quantity=float(quantity),
            limit_price=current_price,
        )
        allowed, reason = self.risk_manager.check_order(
            req_check,
            positions,
            equity,
            daily_pnl,
            consecutive_losses,
            current_vol,
            spread_bps,
            ref_price=current_price,
        )
        if not allowed:
            self.last_block_reason = reason or "risk"
            return None
        self.last_block_reason = None
        return req

    def submit_order(self, order: OrderRequest) -> Order:
        """Submit order via broker."""
        return self.broker.submit_order(order)
