"""Portfolio / position store."""

from datetime import datetime

from src.models import Fill, OrderSide, Position


class PortfolioStore:
    """In-memory portfolio with optional DB persistence."""

    def __init__(self, initial_cash: float = 100_000) -> None:
        self.cash = initial_cash
        self.positions: dict[str, Position] = {}
        self._realized_pnl: float = 0

    def get_positions(self) -> dict[str, Position]:
        """Get current positions."""
        return {k: v for k, v in self.positions.items() if v.quantity != 0}

    def update_position(self, symbol: str, position: Position) -> None:
        """Update position."""
        self.positions[symbol] = position
        if position.quantity == 0 and symbol in self.positions:
            del self.positions[symbol]

    def apply_fill(self, fill: Fill) -> None:
        """Apply fill to portfolio."""
        if fill.symbol not in self.positions:
            self.positions[fill.symbol] = Position(
                symbol=fill.symbol,
                quantity=0,
                avg_entry_price=0,
            )
        pos = self.positions[fill.symbol]
        if fill.side == OrderSide.BUY:
            new_qty = pos.quantity + fill.quantity
            new_avg = (
                (pos.avg_entry_price * pos.quantity + fill.price * fill.quantity) / new_qty
                if new_qty else 0
            )
            self.cash -= fill.price * fill.quantity + fill.commission
        else:
            # Realized PnL on close
            pnl = (fill.price - pos.avg_entry_price) * fill.quantity - fill.commission
            self._realized_pnl += pnl
            self.cash += fill.price * fill.quantity - fill.commission
            new_qty = pos.quantity - fill.quantity
            new_avg = pos.avg_entry_price if new_qty != 0 else 0
        self.positions[fill.symbol] = Position(
            symbol=fill.symbol,
            quantity=new_qty,
            avg_entry_price=new_avg,
            last_updated=fill.timestamp,
        )
        if new_qty == 0:
            del self.positions[fill.symbol]

    def get_equity(self, prices: dict[str, float] | None = None) -> float:
        """Total equity."""
        total = self.cash
        for sym, pos in self.positions.items():
            if pos.quantity != 0:
                px = prices.get(sym, pos.avg_entry_price) if prices else pos.avg_entry_price
                total += pos.quantity * px
        return total

    @property
    def realized_pnl(self) -> float:
        return self._realized_pnl
