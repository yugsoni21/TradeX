"""Interactive Brokers broker adapter via ib_insync."""

from datetime import datetime
from uuid import uuid4

from src.interfaces import ExecutionBroker
from src.models import Order, OrderRequest, OrderSide, OrderStatus, Position


class IBKRBroker(ExecutionBroker):
    """
    IBKR broker via ib_insync.
    Requires TWS/IB Gateway running in paper mode (port 7497) or live (7496).
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 7497, client_id: int = 1) -> None:
        self.host = host
        self.port = port
        self.client_id = client_id
        self._ib = None
        self._orders: dict[str, Order] = {}
        self._connected = False

    def _ensure_connected(self) -> bool:
        """Connect to TWS/Gateway if not connected."""
        import asyncio
        import logging
        log = logging.getLogger("ibkr")
        if self._connected and self._ib:
            return True
        try:
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
            from ib_insync import IB
            self._ib = IB()
            self._ib.connect(self.host, self.port, clientId=self.client_id)
            self._connected = True
            log.info("IBKR connected to %s:%s", self.host, self.port)
            return True
        except Exception as e:
            log.warning("IBKR connection failed: %s", e)
            return False

    @staticmethod
    def _contract_for_symbol(symbol: str):
        """
        Map our canonical symbols to IBKR contracts.
        - US stocks/ETFs: AAPL -> Stock(AAPL, SMART, USD)
        - TSX: SU.TO -> Stock(SU, TSE, CAD)
        - FX: EUR-USD -> Forex(EURUSD)
        """
        s = (symbol or "").strip().upper()
        if not s:
            return None
        # TSX (.TO / .CA)
        if s.endswith(".TO") or s.endswith(".CA"):
            base = s[:-3]
            from ib_insync import Stock
            return Stock(base, "TSE", "CAD")
        # FX (EUR-USD, USD-JPY, etc.)
        if "-" in s and len(s) == 7 and s[3] == "-":
            pair = s.replace("-", "")
            from ib_insync import Forex
            return Forex(pair)
        # Default: US equity
        from ib_insync import Stock
        return Stock(s, "SMART", "USD")

    def submit_order(self, order: OrderRequest) -> Order:
        """Submit order to IBKR."""
        order_id = str(uuid4())
        import logging
        log = logging.getLogger("ibkr")
        if not self._ensure_connected():
            log.warning("IBKR order rejected (not connected)")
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
            from ib_insync import MarketOrder, LimitOrder
            contract = self._contract_for_symbol(order.symbol)
            if contract is None:
                raise RuntimeError("Invalid symbol/contract")
            qty = float(order.quantity or 0)
            if qty <= 0:
                raise RuntimeError(f"Invalid quantity: {qty}")
            if order.order_type.value == "market":
                ib_order = MarketOrder(
                    "BUY" if order.side == OrderSide.BUY else "SELL",
                    qty,
                )
            else:
                ib_order = LimitOrder(
                    "BUY" if order.side == OrderSide.BUY else "SELL",
                    qty,
                    order.limit_price or 0,
                )
            trade = self._ib.placeOrder(contract, ib_order)
            log.info("IBKR order: %s %.4f %s", "BUY" if order.side == OrderSide.BUY else "SELL", qty, order.symbol)
            o = Order(
                id=order_id,
                symbol=order.symbol,
                side=order.side,
                quantity=order.quantity,
                filled_quantity=0,
                order_type=order.order_type,
                limit_price=order.limit_price,
                status=OrderStatus.SUBMITTED,
                broker_order_id=str(trade.order.orderId),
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
            raise RuntimeError(f"IBKR order failed: {e}") from e

    def cancel_order(self, order_id: str) -> bool:
        """Cancel order."""
        o = self._orders.get(order_id)
        if not o or not o.broker_order_id or not self._ib:
            return False
        try:
            for trade in self._ib.trades():
                if str(trade.order.orderId) == o.broker_order_id:
                    self._ib.cancelOrder(trade.order)
                    o.status = OrderStatus.CANCELLED
                    o.updated_at = datetime.utcnow()
                    return True
        except Exception:
            pass
        return False

    def get_positions(self) -> dict[str, Position]:
        """Get positions from IBKR."""
        if not self._ensure_connected():
            return {}
        positions = {}
        try:
            for pos in self._ib.positions():
                if pos.contract.secType != "STK":
                    continue
                symbol = pos.contract.symbol
                qty = float(pos.position)
                if qty == 0:
                    continue
                avg_cost = float(pos.avgCost) if pos.avgCost else 0
                positions[symbol] = Position(
                    symbol=symbol,
                    quantity=qty,
                    avg_entry_price=avg_cost / qty if qty else 0,
                )
        except Exception:
            pass
        return positions

    def get_equity(self) -> float:
        """Get account equity from IBKR. Accepts USD first, then CAD, then any currency."""
        if not self._ensure_connected():
            return 0.0
        cad_val = 0.0
        fallback = 0.0
        try:
            for v in self._ib.accountValues():
                if v.tag != "NetLiquidation":
                    continue
                val = float(v.value) if v.value else 0.0
                if val <= 0:
                    continue
                if v.currency == "USD":
                    return val
                if v.currency == "CAD":
                    cad_val = val
                elif not fallback:
                    fallback = val
            return cad_val if cad_val > 0 else fallback
        except Exception:
            pass
        return 0.0

    def get_net_liquidation_by_ccy(self) -> dict[str, float]:
        """Return NetLiquidation by currency (e.g., {'USD': 20000, 'CAD': 500})."""
        if not self._ensure_connected():
            return {}
        out: dict[str, float] = {}
        try:
            for v in self._ib.accountValues():
                if v.tag != "NetLiquidation":
                    continue
                try:
                    val = float(v.value) if v.value else 0.0
                except Exception:
                    continue
                if val == 0:
                    continue
                ccy = (v.currency or "").upper()
                if not ccy:
                    continue
                out[ccy] = val
        except Exception:
            pass
        return out

    def get_buying_power(self) -> float:
        """Get buying power. Accepts USD first, then CAD."""
        if not self._ensure_connected():
            return 0.0
        cad_val = 0.0
        try:
            for v in self._ib.accountValues():
                if v.tag != "BuyingPower":
                    continue
                val = float(v.value) if v.value else 0.0
                if v.currency == "USD":
                    return val
                if v.currency == "CAD":
                    cad_val = val
            if cad_val > 0:
                return cad_val
            return self.get_equity()
        except Exception:
            return self.get_equity()

    def get_cash_balances(self) -> dict[str, float]:
        """Return cash balances by currency from IBKR account values."""
        if not self._ensure_connected():
            return {}
        out: dict[str, float] = {}
        try:
            for v in self._ib.accountValues():
                if v.tag not in ("CashBalance", "TotalCashValue"):
                    continue
                try:
                    val = float(v.value) if v.value else 0.0
                except Exception:
                    continue
                if val == 0:
                    continue
                ccy = (v.currency or "").upper()
                if not ccy:
                    continue
                # Prefer CashBalance over TotalCashValue if both exist
                if v.tag == "CashBalance" or ccy not in out:
                    out[ccy] = val
        except Exception:
            pass
        return out

    def get_open_orders(self) -> list[dict]:
        """Get open orders for API."""
        if not self._ensure_connected():
            return []
        orders = []
        try:
            for trade in self._ib.openTrades():
                o = trade.order
                contract = trade.contract
                if contract.secType != "STK":
                    continue
                orders.append({
                    "id": str(o.orderId),
                    "symbol": contract.symbol,
                    "side": "buy" if o.action == "BUY" else "sell",
                    "qty": float(o.totalQuantity),
                    "filled_qty": float(trade.orderStatus.filled) if trade.orderStatus else 0,
                    "type": "market" if o.orderType == "MKT" else "limit",
                    "status": (trade.orderStatus.status or "pending").lower(),
                })
        except Exception:
            pass
        return orders

    def get_order_status(self, order_id: str) -> Order | None:
        """Get order status."""
        o = self._orders.get(order_id)
        if not o or not self._ib:
            return o
        try:
            for trade in self._ib.trades():
                if str(trade.order.orderId) == o.broker_order_id:
                    o.filled_quantity = float(trade.orderStatus.filled)
                    status = trade.orderStatus.status
                    if status in ("Filled", "Cancelled"):
                        o.status = OrderStatus.FILLED if status == "Filled" else OrderStatus.CANCELLED
                    o.updated_at = datetime.utcnow()
                    break
        except Exception:
            pass
        return o

    def disconnect(self) -> None:
        """Disconnect from IBKR."""
        if self._ib:
            try:
                self._ib.disconnect()
            except Exception:
                pass
            self._ib = None
        self._connected = False
