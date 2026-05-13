"""Alpaca broker adapter for live/paper trading."""

from datetime import datetime
from uuid import uuid4

from src.interfaces import ExecutionBroker
from src.models import Order, OrderRequest, OrderSide, OrderStatus, Position


class AlpacaBroker(ExecutionBroker):
    """Alpaca API broker for equities."""

    def __init__(self, api_key: str, secret_key: str, base_url: str) -> None:
        try:
            import alpaca_trade_api as ata
            self.api = ata.REST(api_key, secret_key, base_url)
        except ImportError:
            self.api = None  # type: ignore
        self._orders: dict[str, Order] = {}

    def submit_order(self, order: OrderRequest) -> Order:
        """Submit order to Alpaca."""
        order_id = str(uuid4())
        if not self.api:
            o = Order(
                id=order_id,
                symbol=order.symbol,
                side=order.side,
                quantity=order.quantity,
                filled_quantity=0,
                order_type=order.order_type,
                limit_price=order.limit_price,
                status=OrderStatus.REJECTED,
                signal_id=order.signal_id,
            )
            self._orders[order_id] = o
            return o
        try:
            side = "buy" if order.side == OrderSide.BUY else "sell"
            type_str = "market" if order.order_type.value == "market" else "limit"
            from src.data.symbols import is_crypto, to_alpaca_ticker
            qty = order.quantity
            if not is_crypto(order.symbol):
                qty = int(qty)
                if qty <= 0:
                    raise ValueError("Quantity must be >= 1 for stocks")
            sym = to_alpaca_ticker(order.symbol)
            params = {
                "symbol": sym,
                "qty": qty,
                "side": side,
                "type": type_str,
            }
            if order.limit_price:
                params["limit_price"] = str(round(order.limit_price, 2))
            submit = self.api.submit_order(**params)
            o = Order(
                id=order_id,
                symbol=order.symbol,
                side=order.side,
                quantity=order.quantity,
                filled_quantity=0,
                order_type=order.order_type,
                limit_price=order.limit_price,
                status=OrderStatus.SUBMITTED,
                broker_order_id=submit.id,
                signal_id=order.signal_id,
            )
            self._orders[order_id] = o
            return o
        except Exception as e:
            o = Order(
                id=order_id,
                symbol=order.symbol,
                side=order.side,
                quantity=order.quantity,
                filled_quantity=0,
                order_type=order.order_type,
                limit_price=order.limit_price,
                status=OrderStatus.REJECTED,
                signal_id=order.signal_id,
            )
            self._orders[order_id] = o
            raise

    def cancel_order(self, order_id: str) -> bool:
        """Cancel order."""
        o = self._orders.get(order_id)
        if not o or not o.broker_order_id or not self.api:
            return False
        try:
            self.api.cancel_order(o.broker_order_id)
            o.status = OrderStatus.CANCELLED
            o.updated_at = datetime.utcnow()
            return True
        except Exception:
            return False

    def get_equity(self, prices: dict[str, float] | None = None) -> float:
        """Get account equity from Alpaca."""
        if not self.api:
            return 0.0
        try:
            acc = self.api.get_account()
            return float(acc.equity)
        except Exception:
            return 0.0

    def get_positions(self) -> dict[str, Position]:
        """Get positions from Alpaca."""
        if not self.api:
            return {}
        positions = {}
        try:
            for p in self.api.list_positions():
                qty = float(p.qty)
                if qty == 0:
                    continue
                positions[p.symbol] = Position(
                    symbol=p.symbol,
                    quantity=qty,
                    avg_entry_price=float(p.avg_entry_price),
                    unrealized_pnl=float(p.unrealized_pl) if p.unrealized_pl else 0,
                    realized_pnl=float(p.realized_pl) if p.realized_pl else 0,
                )
        except Exception:
            pass
        return positions

    def get_order_status(self, order_id: str) -> Order | None:
        """Get order status from broker."""
        o = self._orders.get(order_id)
        if not o or not o.broker_order_id or not self.api:
            return o
        try:
            go = self.api.get_order(o.broker_order_id)
            o.filled_quantity = float(go.filled_qty or 0)
            o.status = OrderStatus(go.status) if go.status in ["filled", "canceled", "rejected"] else o.status
            o.updated_at = datetime.utcnow()
        except Exception:
            pass
        return o
