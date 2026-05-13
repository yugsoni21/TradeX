"""Paper trading runner - single tick logic.

Uses Polygon + NewsAPI via Data Hub for live news, sentiment-based decisions,
and records mistakes for learning.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

UTC = timezone.utc
from uuid import uuid4

from src.config import AppConfig, EnvSettings
from src.data.factory import get_data_provider
from src.fill_model import SimulationFillModel
from src.indicators import add_indicators
from src.kill_switch import is_halted
from src.models import CandleWithIndicators, OrderType, Position, SignalDirection
from src.order_manager import OrderManager
from src.risk import DefaultRiskManager
from src.strategies import get_strategy
from src.brokers.simulation_broker import SimulationBroker
from src.database import init_db, get_session_factory

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"
PAPER_STATE_FILE = OUTPUT_DIR / "paper_state.json"
CRYPTO_PAPER_STATE_FILE = OUTPUT_DIR / "crypto_paper_state.json"


def _load_paper_state() -> dict | None:
    """Load persisted broker state for continuous paper account."""
    if not PAPER_STATE_FILE.exists():
        return None
    try:
        return json.loads(PAPER_STATE_FILE.read_text())
    except Exception:
        return None


def _save_paper_state(broker, total_trades: int | None = None, initial_equity: float | None = None) -> None:
    """Persist broker state between ticks (SimulationBroker only)."""
    if not hasattr(broker, "to_state"):
        return
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        state = broker.to_state(total_trades=total_trades)
        if initial_equity is not None:
            state["initial_equity"] = initial_equity
        PAPER_STATE_FILE.write_text(json.dumps(state, indent=0))
    except Exception:
        pass


def _load_crypto_paper_state() -> dict | None:
    if not CRYPTO_PAPER_STATE_FILE.exists():
        return None
    try:
        return json.loads(CRYPTO_PAPER_STATE_FILE.read_text())
    except Exception:
        return None


def _save_crypto_paper_state(broker: "SimulationBroker", total_trades: int | None = None) -> None:
    if not hasattr(broker, "to_state"):
        return
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        CRYPTO_PAPER_STATE_FILE.write_text(json.dumps(broker.to_state(total_trades=total_trades), indent=0))
    except Exception:
        pass


def _create_broker(config: AppConfig):
    """Create broker from config - SimulationBroker, AlpacaBroker, or IBKRBroker."""
    broker_name = getattr(config, "broker", "alpaca") or "alpaca"
    use_real_broker = getattr(config, "use_broker_api", False)
    if broker_name == "alpaca" and use_real_broker:
        env = EnvSettings()
        if getattr(env, "alpaca_api_key", ""):
            from src.brokers.alpaca_broker import AlpacaBroker
            return AlpacaBroker(
                env.alpaca_api_key,
                env.alpaca_secret_key,
                getattr(env, "alpaca_base_url", "https://paper-api.alpaca.markets") or "https://paper-api.alpaca.markets",
            )
    if broker_name == "ibkr":
        env = EnvSettings()
        ibkr_cfg = getattr(config, "ibkr", None) or {}
        from src.brokers.ibkr_broker import IBKRBroker
        return IBKRBroker(
            host=ibkr_cfg.get("host", getattr(env, "ibkr_host", "127.0.0.1")),
            port=int(ibkr_cfg.get("port", getattr(env, "ibkr_port", 7497))),
            client_id=int(ibkr_cfg.get("client_id", getattr(env, "ibkr_client_id", 1))),
        )
    fill_model = SimulationFillModel(config.fill_model, seed=None)
    initial_cash = getattr(config, "initial_cash", 100_000) or 100_000
    saved = _load_paper_state()
    return SimulationBroker.from_state(saved, fill_model) if saved else SimulationBroker(fill_model, initial_cash=initial_cash)


def _create_crypto_broker(config: AppConfig) -> "SimulationBroker":
    """SimulationBroker for crypto when using IBKR (IBKR doesn't support spot crypto)."""
    fill_model = SimulationFillModel(config.fill_model, seed=None)
    saved = _load_crypto_paper_state()
    return SimulationBroker.from_state(saved, fill_model) if saved else SimulationBroker(fill_model, initial_cash=20_000)


def _should_block_from_learning(
    session, symbol: str, direction: str,
    news_sentiment: float | None = None, market_vol: float | None = None,
) -> tuple[bool, str]:
    """Check learned mistake rules - avoid repeating past errors."""
    try:
        from src.services.learning import should_block_signal
        return should_block_signal(session, symbol, direction, news_sentiment, market_vol)
    except Exception:
        return False, ""


def _load_peak_equity() -> float | None:
    """Load peak equity from equity_history for drawdown tracking."""
    hist_file = OUTPUT_DIR / "equity_history.jsonl"
    if not hist_file.exists():
        return None
    peak = None
    try:
        with open(hist_file) as f:
            for line in f:
                if not line.strip():
                    continue
                obj = json.loads(line)
                v = obj.get("v")
                if v is not None:
                    peak = max(peak, v) if peak is not None else v
    except Exception:
        pass
    return peak


def _get_news_sentiment(symbols: list[str], data_provider: str = "yahoo") -> dict[str, float]:
    """Fetch news sentiment. When data_provider is yahoo, skip DataHub (no Polygon) and return zeros."""
    if (data_provider or "").lower() == "yahoo":
        return {s: 0.0 for s in symbols}
    try:
        from src.data.symbols import to_news_symbol
        from src.services.datahub.hub import get_datahub
        from src.services.news_sentiment import get_sentiment_for_symbols
        hub = get_datahub()
        if not hub:
            return {s: 0.0 for s in symbols}
        hub.start()
        news_symbols = [to_news_symbol(s) for s in symbols]
        def _news_fn(syms=None, lim=50):
            return hub.get_news(symbols=news_symbols or syms or symbols, limit=lim)
        ctx_map = get_sentiment_for_symbols(symbols, _news_fn, limit=50)
        return {s: ctx_map[s].credibility_weighted for s in symbols}
    except Exception:
        return {s: 0.0 for s in symbols}


def _write_outputs(
    broker, signals: list, prices: dict, activity: list,
    news_sentiment: dict[str, float] | None = None,
    total_trades: int | None = None,
    crypto_broker=None,
) -> None:
    """Write tick_summary, equity_history, heartbeat for dashboard."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    positions = dict(broker.get_positions())
    if crypto_broker:
        for k, v in crypto_broker.get_positions().items():
            positions[k] = v
    try:
        eq = broker.get_equity(prices)
    except TypeError:
        eq = broker.get_equity()
    if crypto_broker:
        try:
            eq = (eq or 0) + crypto_broker.get_equity(prices)
        except TypeError:
            eq = (eq or 0) + crypto_broker.get_equity()
    if hasattr(broker, "fills"):
        fills_count = len(broker.fills)
    else:
        fills_count = 0
    if crypto_broker and hasattr(crypto_broker, "fills"):
        fills_count += len(crypto_broker.fills)
    if total_trades is not None:
        trades_count = total_trades
    else:
        trades_count = fills_count
    now = datetime.now(UTC).isoformat()
    (OUTPUT_DIR / "heartbeat.json").write_text(json.dumps({"last_tick": now}))
    payload = {
        "last_tick": now, "activity": activity, "equity": eq,
        "positions_count": len(positions), "signals_count": len(signals),
        "trades_count": trades_count,
    }
    if news_sentiment:
        payload["news_sentiment"] = news_sentiment
    (OUTPUT_DIR / "tick_summary.json").write_text(json.dumps(payload))
    hist_file = OUTPUT_DIR / "equity_history.jsonl"
    with open(hist_file, "a") as f:
        f.write(json.dumps({"t": now, "v": eq}) + "\n")


def run_paper_tick(config: AppConfig) -> None:
    """Run one paper trading tick - fetch data, signals, simulate fills."""
    if is_halted():
        return
    env = EnvSettings()
    init_db(database_url=env.database_url)

    data_provider = get_data_provider(config.data, env)
    end = datetime.now(UTC)
    interval = getattr(config.data, "interval", "1D") or "1D"
    lookback = config.data.lookback_days
    if interval in ("5m", "1m", "15m"):
        lookback = min(lookback, 7)
    start = end - timedelta(days=lookback)
    from src.data.symbols import is_crypto, exchange_for_symbol
    from src.market_sessions import is_market_open
    crypto_symbols = [s for s in config.symbols if is_crypto(s)]
    symbols_to_use = config.symbols
    if getattr(config.data, "filter_by_open_markets", True):
        include_pre = getattr(config.schedule, "pre_market", False) if config.schedule else False
        include_post = getattr(config.schedule, "post_market", False) if config.schedule else False
        symbols_to_use = [
            s for s in symbols_to_use
            if is_market_open(exchange_for_symbol(s), include_pre=include_pre, include_post=include_post)
        ]
    if not symbols_to_use:
        symbols_to_use = [s for s in config.symbols if is_crypto(s)]
    per_tick = getattr(config.data, "symbols_per_tick", None)
    if per_tick and len(config.symbols) > per_tick:
        import time
        idx = int(time.time() // 60) % max(1, (len(config.symbols) + per_tick - 1) // per_tick)
        start_i = idx * per_tick
        symbols_to_use = list(config.symbols[start_i : start_i + per_tick])
        for c in crypto_symbols:
            if c not in symbols_to_use:
                symbols_to_use.append(c)

    candles_raw: dict[str, list] = {}
    for sym in symbols_to_use:
        candles_raw[sym] = data_provider.get_candles(sym, start, end, interval)
    # Fallback to Yahoo: when primary returns nothing for all, or per-symbol when empty
    from src.data.yahoo import YahooDataProvider
    fallback = YahooDataProvider()
    if not any(candles_raw.values()):
        for sym in symbols_to_use:
            candles_raw[sym] = fallback.get_candles(sym, start, end, interval)
    else:
        for sym in symbols_to_use:
            if not candles_raw[sym]:
                candles_raw[sym] = fallback.get_candles(sym, start, end, interval)

    candles_with_ind: dict[str, list[CandleWithIndicators]] = {}
    params = config.strategy.params.model_dump()
    for sym, candles in candles_raw.items():
        if candles:
            candles_with_ind[sym] = add_indicators(
                candles,
                ema_fast=params.get("ema_fast", 9),
                ema_slow=params.get("ema_slow", 21),
            )

    if not candles_with_ind:
        return

    data_provider = getattr(config.data, "provider", "yahoo") or "yahoo"
    news_sentiment = _get_news_sentiment(symbols_to_use, data_provider)

    broker = _create_broker(config)
    use_ibkr = getattr(config, "broker", "alpaca") == "ibkr"
    crypto_broker = _create_crypto_broker(config) if use_ibkr else None

    def _get_merged_positions():
        pos = dict(broker.get_positions())
        if crypto_broker:
            for k, v in crypto_broker.get_positions().items():
                pos[k] = v
        return pos

    def _get_merged_equity(px=None):
        try:
            e1 = broker.get_equity(px) if px else broker.get_equity()
        except TypeError:
            e1 = broker.get_equity()
        e2 = 0.0
        if crypto_broker:
            try:
                e2 = crypto_broker.get_equity(px or {})
            except TypeError:
                e2 = crypto_broker.get_equity()
        return (e1 or 0) + (e2 or 0)

    peak = _load_peak_equity()
    risk_manager = DefaultRiskManager(config.risk, initial_peak=peak)
    initial_equity = getattr(config, "initial_cash", 100_000) or 100_000
    order_manager = OrderManager(broker, risk_manager, config.risk, initial_equity)
    strategy = get_strategy(config.strategy.name, params)

    positions = _get_merged_positions()
    prices = {s: candles_with_ind[s][-1].close for s in candles_with_ind}
    eq = _get_merged_equity(prices)
    if eq <= 0:
        eq = initial_equity
    if peak is not None and peak > eq * 3:
        peak = None
        risk_manager._peak_equity = eq
    daily_pnl = 0
    consecutive_losses = 0

    session_factory = get_session_factory(env.database_url)
    sig_fn = getattr(strategy, "generate_signals", None)
    if callable(sig_fn):
        try:
            signals = sig_fn(candles_with_ind, positions, end, news_sentiment=news_sentiment)
        except TypeError:
            signals = sig_fn(candles_with_ind, positions, end)
    else:
        signals = []
    import logging
    _log = logging.getLogger(__name__)
    _log.info("Tick: %d symbols, %d signals", len(candles_with_ind), len(signals))
    activity = []
    with session_factory() as session:
        for signal in signals:
            price = prices.get(signal.symbol, 0)
            if price <= 0:
                continue
            candle_sig = candles_with_ind.get(signal.symbol, [None])[-1]
            market_vol = (candle_sig.atr / candle_sig.close * 100) if candle_sig and candle_sig.atr and candle_sig.close else None
            block, reason = _should_block_from_learning(
                session, signal.symbol, signal.direction.value,
                news_sentiment.get(signal.symbol), market_vol,
            )
            if block:
                activity.append({"type": "blocked_learned", "symbol": signal.symbol, "reason": reason})
                continue
            current_vol = market_vol
            sizing_eq = eq
            if use_ibkr and initial_equity and eq > 10000:
                sizing_eq = min(initial_equity, eq)
            req = order_manager.signal_to_order(
                signal, positions, price, sizing_eq, daily_pnl, consecutive_losses,
                current_vol=current_vol,
            )
            if not req:
                reason = order_manager.last_block_reason or "risk/quantity"
                activity.append({"type": "blocked", "symbol": signal.symbol, "reason": reason})
                continue
            pos_before = positions.get(signal.symbol)
            entry_price = pos_before.avg_entry_price if pos_before and pos_before.quantity != 0 else 0.0
            qty_before = pos_before.quantity if pos_before else 0
            is_close = signal.direction.value == "flat" and qty_before != 0

            exec_broker = crypto_broker if (use_ibkr and is_crypto(signal.symbol)) else broker
            order = exec_broker.submit_order(req)
            activity.append({"type": "order", "symbol": signal.symbol, "side": req.side.value, "qty": req.quantity})
            fill = None
            if hasattr(exec_broker, "simulate_fill"):
                candle = candles_with_ind.get(signal.symbol, [None])[-1] if candles_with_ind.get(signal.symbol) else None
                fill = exec_broker.simulate_fill(order.id, candle, end)
            positions = _get_merged_positions()
            eq = _get_merged_equity(prices)

            if fill and is_close and entry_price and qty_before:
                exit_price = fill.price
                pnl = (exit_price - entry_price) * qty_before if qty_before > 0 else (entry_price - exit_price) * abs(qty_before)
                pnl_pct = (pnl / (abs(entry_price * qty_before))) * 100 if entry_price else 0
                try:
                    from src.services.learning import record_closed_trade, learn_from_mistakes
                    record_closed_trade(
                        session, signal.symbol, "long" if qty_before > 0 else "short",
                        "sell" if qty_before > 0 else "buy", entry_price, exit_price,
                        abs(qty_before), pnl, pnl_pct, "signal", config.strategy.name,
                        news_sentiment=news_sentiment.get(signal.symbol),
                        market_vol=candle.atr / candle.close * 100 if candle and candle.atr and candle.close else None,
                    )
                    learn_from_mistakes(session)
                except Exception:
                    pass
        try:
            session.commit()
        except Exception:
            session.rollback()
    if not activity:
        activity = [{"type": "info", "msg": "No signals"}]
    orders_this_tick = len([a for a in activity if a.get("type") == "order"])
    if use_ibkr:
        trades_file = OUTPUT_DIR / "ibkr_trades_count.json"
        prev_count = 0
        if trades_file.exists():
            try:
                prev_count = json.loads(trades_file.read_text()).get("count", 0)
            except Exception:
                pass
        total_trades = prev_count + orders_this_tick
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        try:
            trades_file.write_text(json.dumps({"count": total_trades}))
        except Exception:
            pass
    else:
        prev = _load_paper_state()
        total_trades = (prev.get("trades_count", 0) if prev else 0) + orders_this_tick
    _write_outputs(broker, signals, prices, activity, news_sentiment, total_trades=total_trades, crypto_broker=crypto_broker)
    if hasattr(broker, "to_state"):
        _save_paper_state(broker, total_trades, initial_equity=initial_equity)
    if crypto_broker:
        _save_crypto_paper_state(crypto_broker)
