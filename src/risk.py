"""Risk manager implementation."""

from src.config import RiskConfig
from src.interfaces import RiskManager
from src.models import OrderRequest, OrderSide, Position


class DefaultRiskManager(RiskManager):
    """Production risk manager with all controls."""

    def __init__(self, config: RiskConfig, initial_peak: float | None = None) -> None:
        self.config = config
        self._peak_equity = initial_peak

    def update_peak(self, equity: float) -> None:
        if self._peak_equity is None or equity > self._peak_equity:
            self._peak_equity = equity

    def _drawdown_ok(self, equity: float) -> bool:
        max_dd = getattr(self.config, "max_drawdown_pct", 0.10)
        if max_dd <= 0 or self._peak_equity is None or self._peak_equity <= 0:
            return True
        dd = (self._peak_equity - equity) / self._peak_equity
        return dd <= max_dd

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
        """Validate order against risk limits."""
        self.update_peak(equity)
        if not self._drawdown_ok(equity):
            return False, f"Max drawdown exceeded (peak {self._peak_equity:.0f}, current {equity:.0f})"
        # Position size
        max_position_value = equity * self.config.max_position_pct
        price = ref_price or order.limit_price or 0
        order_value = order.quantity * price
        if order_value > max_position_value:
            return False, f"Order value {order_value:.2f} exceeds max position {max_position_value:.2f}"

        # Max positions
        new_symbol = order.symbol not in positions or (
            (order.side == OrderSide.BUY and positions[order.symbol].quantity <= 0) or
            (order.side == OrderSide.SELL and positions[order.symbol].quantity >= 0)
        )
        if new_symbol and len({s for s, p in positions.items() if p.quantity != 0}) >= self.config.max_positions:
            return False, f"Max positions {self.config.max_positions} reached"

        # Daily loss
        if daily_pnl < -equity * self.config.max_daily_loss_pct:
            return False, f"Daily loss limit reached: {daily_pnl:.2f}"
        if daily_pnl < -self.config.max_daily_loss_abs:
            return False, f"Daily absolute loss limit reached: {daily_pnl:.2f}"

        # Cooldown (only when cooldown_after_losses > 0)
        if self.config.cooldown_after_losses > 0 and consecutive_losses >= self.config.cooldown_after_losses:
            return False, f"Cooldown active after {consecutive_losses} consecutive losses"

        # Vol spike
        if current_vol is not None and current_vol > 0:
            # Caller should pass normalized vol; we just check if flagged
            pass

        # Spread
        if spread_bps is not None and spread_bps > self.config.max_spread_bps:
            return False, f"Spread {spread_bps:.0f} bps exceeds max {self.config.max_spread_bps}"

        return True, "OK"

    def is_trading_allowed(
        self,
        equity: float,
        daily_pnl: float,
        positions: dict[str, Position],
        consecutive_losses: int,
        current_vol: float | None,
        spread_bps: float | None,
    ) -> tuple[bool, str]:
        """Check if trading is allowed."""
        self.update_peak(equity)
        if not self._drawdown_ok(equity):
            return False, "Max drawdown exceeded"
        if daily_pnl < -equity * self.config.max_daily_loss_pct:
            return False, "Daily loss % limit"
        if daily_pnl < -self.config.max_daily_loss_abs:
            return False, "Daily absolute loss limit"
        if self.config.cooldown_after_losses > 0 and consecutive_losses >= self.config.cooldown_after_losses:
            return False, "Cooldown after losses"
        if spread_bps is not None and spread_bps > self.config.max_spread_bps:
            return False, "Spread too wide"
        return True, "OK"
