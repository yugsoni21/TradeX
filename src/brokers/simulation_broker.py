"""Simulation broker for backtest and paper trading without real broker."""

from datetime import datetime
from uuid import uuid4

from src.fill_model import SimulationFillModel
from src.interfaces import ExecutionBroker
from src.models import CandleWithIndicators, Fill, Order, OrderRequest, OrderStatus, Position


class SimulationBroker(ExecutionBroker):
    """Broker that simulates fills - used for backtest and paper without API."""

    def __init__(self, fill_model: SimulationFillModel, initial_cash: float = 100_000) -> None:
        self.fill_model = fill_model
        self.cash = initial_cash
        self.positions: dict[str, Position] = {}
        self.orders: dict[str, Order] = {}
        self.fills: list[Fill] = []

    def submit_order(self, order: OrderRequest) -> Order:
        """Submit order and simulate immediate fill for market orders."""
        order_id = str(uuid4())
        o = Order(
            id=order_id,
            symbol=order.symbol,
            side=order.side,
            quantity=order.quantity,
            filled_quantity=0,
            order_type=order.order_type,
            limit_price=order.limit_price,
            status=OrderStatus.SUBMITTED,
            signal_id=order.signal_id,
        )
        self.orders[order_id] = o
        return o

    def simulate_fill(
        self,
        order_id: str,
        candle: CandleWithIndicators | None,
        timestamp: datetime,
    ) -> Fill | None:
        """Simulate fill for an order (call from backtest loop)."""
        if order_id not in self.orders:
            return None
        order_rec = self.orders[order_id]
        if order_rec.status == OrderStatus.FILLED:
            return None
        from src.models import OrderRequest, OrderType
        req = OrderRequest(
            symbol=order_rec.symbol,
            side=order_rec.side,
            quantity=order_rec.quantity,
            order_type=order_rec.order_type,
            limit_price=order_rec.limit_price,
        )
        if order_rec.order_type == OrderType.MARKET:
            fill_price, commission = self.fill_model.simulate_market_fill(req, candle, order_rec.side)
        else:
            filled, fill_price, commission = self.fill_model.simulate_limit_fill(req, candle, order_rec.side)
            if not filled:
                return None
        fill = self.fill_model.create_fill(
            order_id=order_id,
            order=req,
            fill_price=fill_price,
            commission=commission,
            timestamp=timestamp,
            is_simulated=True,
        )
        self.fills.append(fill)
        order_rec.filled_quantity = order_rec.quantity
        order_rec.status = OrderStatus.FILLED
        order_rec.updated_at = timestamp
        self._update_position(fill)
        return fill

    def _update_position(self, fill: Fill) -> None:
        """Update position from fill."""
        if fill.symbol not in self.positions:
            self.positions[fill.symbol] = Position(
                symbol=fill.symbol,
                quantity=0,
                avg_entry_price=0,
            )
        pos = self.positions[fill.symbol]
        from src.models import OrderSide
        if fill.side == OrderSide.BUY:
            new_qty = pos.quantity + fill.quantity
            new_avg = (
                (pos.avg_entry_price * pos.quantity + fill.price * fill.quantity) / new_qty
                if new_qty else 0
            )
        else:
            new_qty = pos.quantity - fill.quantity
            if new_qty == 0:
                new_avg = 0
            elif new_qty < 0:
                new_avg = (
                    (pos.avg_entry_price * abs(pos.quantity) + fill.price * fill.quantity) / abs(new_qty)
                    if pos.quantity != 0 else fill.price
                )
            else:
                new_avg = pos.avg_entry_price
        if new_qty != 0 and new_avg <= 0 and fill.price > 0:
            new_avg = fill.price
        self.positions[fill.symbol] = Position(
            symbol=fill.symbol,
            quantity=new_qty,
            avg_entry_price=new_avg,
            last_updated=fill.timestamp,
        )
        self.cash -= fill.price * fill.quantity if fill.side == OrderSide.BUY else -fill.price * fill.quantity
        self.cash -= fill.commission

    def cancel_order(self, order_id: str) -> bool:
        """Cancel order."""
        if order_id in self.orders and self.orders[order_id].status not in (
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
        ):
            self.orders[order_id].status = OrderStatus.CANCELLED
            return True
        return False

    def get_positions(self) -> dict[str, Position]:
        """Get current positions."""
        return {k: v for k, v in self.positions.items() if v.quantity != 0}

    def get_order_status(self, order_id: str) -> Order | None:
        """Get order status."""
        return self.orders.get(order_id)

    def get_equity(self, prices: dict[str, float] | None = None) -> float:
        """Get total equity."""
        total = self.cash
        for sym, pos in self.positions.items():
            if pos.quantity != 0 and prices and sym in prices:
                total += pos.quantity * prices[sym]
            elif pos.quantity != 0:
                total += pos.quantity * pos.avg_entry_price
        return total

    def to_state(self, total_trades: int | None = None) -> dict:
        """Serialize state for persistence."""
        return {
            "cash": self.cash,
            "positions": [
                {"symbol": p.symbol, "quantity": p.quantity, "avg_entry_price": p.avg_entry_price}
                for p in self.positions.values() if p.quantity != 0
            ],
            "trades_count": total_trades if total_trades is not None else len(self.fills),
        }

    @classmethod
    def from_state(cls, state: dict, fill_model: SimulationFillModel) -> "SimulationBroker":
        """Restore broker from persisted state."""
        broker = cls(fill_model, initial_cash=float(state.get("cash", 100_000)))
        for p in state.get("positions", []):
            from src.models import Position
            broker.positions[p["symbol"]] = Position(
                symbol=p["symbol"],
                quantity=float(p["quantity"]),
                avg_entry_price=float(p["avg_entry_price"]),
            )
        return broker
