"""Event-driven backtest engine."""

from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pandas as pd

from src.config import AppConfig, EnvSettings
from src.data.factory import get_data_provider
from src.fill_model import SimulationFillModel
from src.indicators import add_indicators
from src.models import Candle, CandleWithIndicators, Position, SignalDirection
from src.order_manager import OrderManager
from src.risk import DefaultRiskManager
from src.strategies import get_strategy
from src.brokers.simulation_broker import SimulationBroker


def run_backtest(config: AppConfig, database_url: str | None = None) -> dict:
    """Run backtest and return metrics + trades."""
    run_id = uuid4().hex[:16]
    env = EnvSettings()

    # Data
    data_provider = get_data_provider(config.data, env)
    start = datetime.fromisoformat(config.start_date or "2023-01-01")
    end = datetime.fromisoformat(config.end_date or "2024-01-01")

    # Load candles
    all_candles: dict[str, list[Candle]] = {}
    for sym in config.symbols:
        candles = data_provider.get_candles(sym, start, end, "1D")
        if candles:
            all_candles[sym] = candles

    if not all_candles:
        return {"error": "No data", "trades": [], "metrics": {}}

    # Add indicators
    candles_with_ind: dict[str, list[CandleWithIndicators]] = {}
    ema_fast = config.strategy.params.model_dump().get("ema_fast", 9)
    ema_slow = config.strategy.params.model_dump().get("ema_slow", 21)
    for sym, candles in all_candles.items():
        candles_with_ind[sym] = add_indicators(candles, ema_fast=ema_fast, ema_slow=ema_slow)

    # Engine
    fill_model = SimulationFillModel(config.fill_model, seed=42)
    broker = SimulationBroker(fill_model, initial_cash=100_000)
    risk_manager = DefaultRiskManager(config.risk)
    order_manager = OrderManager(broker, risk_manager, config.risk, 100_000)
    strategy = get_strategy(config.strategy.name, config.strategy.params.model_dump())

    # Timeline: all unique timestamps
    all_ts = set()
    for candles in all_candles.values():
        for c in candles:
            all_ts.add(c.timestamp)
    timeline = sorted(all_ts)

    # Track state
    portfolio_positions: dict[str, Position] = {}
    daily_pnl_start: dict[datetime, float] = {}
    daily_pnl: float = 0
    consecutive_losses = 0
    last_trade_pnl: float = 0
    initial_equity = 100_000
    trades: list[dict] = []

    for ts in timeline:
        date_key = ts.date() if hasattr(ts, "date") else ts
        if date_key not in daily_pnl_start:
            eq = broker.get_equity({s: _last_close(all_candles.get(s, []), ts) for s in config.symbols})
            daily_pnl_start[date_key] = eq
            daily_pnl = 0
        else:
            eq = broker.get_equity({s: _last_close(all_candles.get(s, []), ts) for s in config.symbols})
            daily_pnl = eq - daily_pnl_start[date_key]

        # Candles up to ts
        candle_slice: dict[str, list[CandleWithIndicators]] = {}
        for sym, candles in candles_with_ind.items():
            c_slice = [c for c in candles if c.timestamp <= ts]
            if c_slice:
                candle_slice[sym] = c_slice
        if not candle_slice:
            continue

        # Risk check
        positions = broker.get_positions()
        allowed, _ = risk_manager.is_trading_allowed(
            eq, daily_pnl, positions, consecutive_losses, None, None
        )
        if not allowed:
            continue

        # Signals
        signals = strategy.generate_signals(candle_slice, positions, ts)
        prices = {s: candle_slice[s][-1].close for s in candle_slice}

        for signal in signals:
            price = prices.get(signal.symbol, 0)
            if price <= 0:
                continue
            candle = candle_slice.get(signal.symbol, [None])[-1]
            current_vol = (candle.atr / candle.close * 100) if candle and candle.atr and candle.close else None
            req = order_manager.signal_to_order(
                signal, positions, price, eq, daily_pnl, consecutive_losses,
                current_vol=current_vol,
            )
            if not req:
                continue
            order = broker.submit_order(req)
            candle = candle_slice.get(signal.symbol, [None])[-1] if candle_slice.get(signal.symbol) else None
            fill = broker.simulate_fill(order.id, candle, ts)
            if fill:
                trades.append({
                    "timestamp": ts.isoformat(),
                    "symbol": fill.symbol,
                    "side": fill.side.value,
                    "quantity": fill.quantity,
                    "price": fill.price,
                    "commission": fill.commission,
                })
                if signal.direction == SignalDirection.FLAT:
                    # Closed position - check PnL
                    # Simplified: we'd need to track entry for each fill
                    pass

    # Metrics
    eq_final = broker.get_equity({s: all_candles[s][-1].close for s in all_candles if s in config.symbols})
    trades_df = pd.DataFrame(trades) if trades else pd.DataFrame()
    metrics = _compute_metrics(initial_equity, eq_final, trades_df, start, end)
    metrics["run_id"] = run_id
    metrics["trades_count"] = len(trades)

    # Save outputs
    out_dir = Path("output")
    out_dir.mkdir(exist_ok=True)
    if not trades_df.empty:
        trades_df.to_csv(out_dir / f"trades_{run_id}.csv", index=False)
    with open(out_dir / f"metrics_{run_id}.json", "w") as f:
        import json
        json.dump(metrics, f, indent=2)

    return {"metrics": metrics, "trades": trades, "run_id": run_id}


def _last_close(candles: list[Candle], ts: datetime) -> float:
    """Last close price at or before ts."""
    valid = [c for c in candles if c.timestamp <= ts]
    return valid[-1].close if valid else 0


def _compute_metrics(
    initial: float,
    final: float,
    trades_df: pd.DataFrame,
    start: datetime,
    end: datetime,
) -> dict:
    """Compute standard backtest metrics."""
    if initial <= 0:
        return {}
    total_return = (final - initial) / initial
    days = (end - start).days or 1
    years = days / 365.25
    cagr = (1 + total_return) ** (1 / years) - 1 if years > 0 else 0

    # Equity curve (simplified - we don't have full curve in minimal impl)
    sharpe = 0.0
    sortino = 0.0
    max_dd = 0.0
    win_rate = 0.0
    profit_factor = 0.0
    turnover = 0.0

    if not trades_df.empty and "price" in trades_df.columns and "quantity" in trades_df.columns:
        trades_df = trades_df.copy()
        trades_df["timestamp"] = pd.to_datetime(trades_df["timestamp"])
        trades_df["value"] = trades_df["price"] * trades_df["quantity"]
        wins = trades_df[trades_df["value"] > 0]
        losses = trades_df[trades_df["value"] < 0]
        n_wins = len(wins)
        n_losses = len(losses)
        total_trades = n_wins + n_losses
        win_rate = n_wins / total_trades if total_trades else 0
        gross_profit = wins["value"].sum() if n_wins else 0
        gross_loss = abs(losses["value"].sum()) if n_losses else 0
        profit_factor = gross_profit / gross_loss if gross_loss else (999.0 if gross_profit > 0 else 0)
        turnover = trades_df["value"].sum() / initial if initial else 0

    return {
        "initial_equity": initial,
        "final_equity": final,
        "total_return": total_return,
        "cagr": cagr,
        "sharpe_ratio": sharpe,
        "sortino_ratio": sortino,
        "max_drawdown": max_dd,
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "turnover": turnover,
        "total_trades": len(trades_df),
    }
