"""FastAPI status and metrics endpoint."""

import asyncio
import json
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, StreamingResponse

app = FastAPI(title="Trading System API", version="1.0.0")
PROJ_ROOT = Path(__file__).resolve().parent.parent
_DATAHUB = None
_POLL_TASK = None
_DATAHUB_ERROR: str | None = None
_API_BROKER = None

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    """Health check."""
    return {"status": "ok"}


@app.get("/metrics")
def metrics() -> dict[str, Any]:
    """Prometheus-style metrics (simple dict)."""
    out_dir = PROJ_ROOT / "output"
    if not out_dir.exists():
        return {"trading_system_equity": 0, "trading_system_trades": 0, "trading_system_return": 0}
    metrics_files = sorted(out_dir.glob("metrics_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not metrics_files:
        return {"trading_system_equity": 0, "trading_system_trades": 0, "trading_system_return": 0}
    m = json.loads(metrics_files[0].read_text())
    return {
        "trading_system_equity": m.get("final_equity", 0),
        "trading_system_trades": m.get("total_trades", 0),
        "trading_system_return": m.get("total_return", 0),
    }


OUTPUT_DIR = PROJ_ROOT / "output"
PAPER_STATE_FILE = OUTPUT_DIR / "paper_state.json"
CRYPTO_PAPER_STATE_FILE = OUTPUT_DIR / "crypto_paper_state.json"
TICK_SUMMARY_FILE = OUTPUT_DIR / "tick_summary.json"
HEARTBEAT_FILE = OUTPUT_DIR / "heartbeat.json"
CATEGORIES_FILE = OUTPUT_DIR / "dashboard_categories.json"


def _default_dashboard_categories() -> list[dict[str, Any]]:
    return [
        {"id": "c_stocks", "name": "US stocks", "description": "Liquid US equities & ETFs"},
        {"id": "c_crypto", "name": "Crypto", "description": "BTC, ETH, etc."},
    ]


def _load_dashboard_categories() -> list[dict[str, Any]]:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if not CATEGORIES_FILE.exists():
        items = _default_dashboard_categories()
        _save_dashboard_categories(items)
        return items
    try:
        raw = json.loads(CATEGORIES_FILE.read_text())
        if isinstance(raw, list):
            return raw
    except Exception:
        pass
    return _default_dashboard_categories()


def _save_dashboard_categories(items: list[dict[str, Any]]) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CATEGORIES_FILE.write_text(json.dumps(items, indent=2, ensure_ascii=False))


class DashboardCategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    id: str | None = Field(default=None, max_length=64)


class DashboardCategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)


def _safe_float(v, default=0.0):
    try:
        return float(v) if v is not None else default
    except (TypeError, ValueError):
        return default


def _get_ibkr_display_capital() -> float | None:
    """When IBKR config uses small initial_cash (e.g. 500), return it for display baseline."""
    from src.config import EnvSettings, AppConfig
    env = EnvSettings()
    if getattr(env, "broker", "") != "ibkr":
        return None
    for path in (PROJ_ROOT / "configs" / "ibkr_paper_small.yaml", PROJ_ROOT / "configs" / "ibkr_paper.yaml"):
        if path.exists():
            try:
                cfg = AppConfig.from_yaml(str(path))
                ic = getattr(cfg, "initial_cash", 0) or 0
                if 0 < ic < 10_000:
                    return float(ic)
            except Exception:
                pass
    return None


def _get_broker_for_api():
    """Resolve broker for API (Alpaca or IBKR) from env."""
    global _API_BROKER
    from src.config import EnvSettings
    env = EnvSettings()
    broker = getattr(env, "broker", "alpaca") or "alpaca"
    if broker == "ibkr":
        if _API_BROKER is None:
            from src.brokers.ibkr_broker import IBKRBroker
            _API_BROKER = IBKRBroker(
                host=getattr(env, "ibkr_host", "127.0.0.1"),
                port=int(getattr(env, "ibkr_port", 7497)),
                client_id=int(getattr(env, "ibkr_client_id", 2)),
            )
        return _API_BROKER
    return None


def _is_paper_runner_active() -> bool:
    """True if paper runner has ticked recently (within 5 min)."""
    from datetime import datetime, timezone
    if not HEARTBEAT_FILE.exists():
        return False
    try:
        data = json.loads(HEARTBEAT_FILE.read_text())
        last = data.get("last_tick", "")
        if not last:
            return False
        dt = datetime.fromisoformat(last.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).total_seconds() < 300
    except Exception:
        return False


def _is_paper_sim_active() -> bool:
    """True if paper_state exists and is recent - use it for account/positions."""
    if not PAPER_STATE_FILE.exists() and not CRYPTO_PAPER_STATE_FILE.exists():
        return False
    try:
        import time
        mtime = max(
            PAPER_STATE_FILE.stat().st_mtime if PAPER_STATE_FILE.exists() else 0,
            CRYPTO_PAPER_STATE_FILE.stat().st_mtime if CRYPTO_PAPER_STATE_FILE.exists() else 0,
        )
        return (time.time() - mtime) < 86400
    except Exception:
        return True


def _get_paper_account() -> dict[str, Any] | None:
    """Load account from paper state or crypto paper state."""
    cash = 0.0
    equity = 0.0
    state: dict[str, Any] = {}
    try:
        if PAPER_STATE_FILE.exists():
            state = json.loads(PAPER_STATE_FILE.read_text())
            cash = _safe_float(state.get("cash", 0))
        if CRYPTO_PAPER_STATE_FILE.exists():
            cstate = json.loads(CRYPTO_PAPER_STATE_FILE.read_text())
            cash += _safe_float(cstate.get("cash", 0))
            state.setdefault("positions", [])
            for p in cstate.get("positions", []):
                state["positions"].append(p)
            if "initial_equity" not in state and cstate.get("initial_equity") is not None:
                state["initial_equity"] = cstate["initial_equity"]
        if TICK_SUMMARY_FILE.exists():
            tick = json.loads(TICK_SUMMARY_FILE.read_text())
            equity = _safe_float(tick.get("equity"), 0)
        if equity <= 0:
            equity = cash
            for p in state.get("positions", []):
                qty = _safe_float(p.get("quantity", 0))
                avg = _safe_float(p.get("avg_entry_price", 0))
                if qty != 0 and avg > 0:
                    equity += qty * avg
        if equity <= 0 and cash != 0:
            equity = cash
        if equity != 0 or cash != 0:
            initial = _safe_float(state.get("initial_equity", 100_000), 100_000)
            unrealized = (equity or cash) - initial
            return {
                "equity": equity or cash,
                "cash": cash,
                "buying_power": cash,
                "status": "paper",
                "source": "paper_state",
                "initial_equity": initial,
                "unrealized_pnl": round(unrealized, 2),
            }
    except Exception:
        pass
    return None


def _fetch_prices(symbols: list[str]) -> dict[str, float]:
    """Fetch current prices via DataHub or yfinance fallback."""
    price_map: dict[str, float] = {}
    hub = _get_datahub()
    if hub:
        try:
            quotes = hub.get_quotes(symbols)
            price_map = {str(q.get("symbol", "")): _safe_float(q.get("price", 0)) for q in (quotes or []) if q.get("symbol")}
        except Exception:
            pass
    missing = [s for s in symbols if s not in price_map or price_map[s] <= 0]
    if missing:
        try:
            import yfinance as yf
            from src.data.symbols import to_yahoo_ticker
            for sym in missing[:20]:
                try:
                    t = yf.Ticker(to_yahoo_ticker(sym))
                    info = getattr(t, "fast_info", None)
                    px = None
                    if info:
                        px = getattr(info, "last_price", None) or getattr(info, "previous_close", None)
                    if not px or float(px) <= 0:
                        hist = t.history(period="5d")
                        if not hist.empty and "Close" in hist.columns:
                            px = float(hist["Close"].iloc[-1])
                    if px and float(px) > 0:
                        price_map[sym] = float(px)
                except Exception:
                    pass
        except Exception:
            pass
    return price_map


def _get_paper_positions() -> dict[str, Any] | None:
    """Load positions from paper state or crypto paper state; compute unrealized P&L."""
    if not PAPER_STATE_FILE.exists() and not CRYPTO_PAPER_STATE_FILE.exists():
        return None
    try:
        state: dict = json.loads(PAPER_STATE_FILE.read_text()) if PAPER_STATE_FILE.exists() else {}
        if not isinstance(state, dict):
            state = {}
        if CRYPTO_PAPER_STATE_FILE.exists():
            try:
                crypto_state = json.loads(CRYPTO_PAPER_STATE_FILE.read_text())
                state.setdefault("positions", [])
                for p in crypto_state.get("positions", []):
                    state["positions"].append(p)
                state["cash"] = (state.get("cash", 0) or 0) + (crypto_state.get("cash", 0) or 0)
                if "initial_equity" not in state and crypto_state.get("initial_equity") is not None:
                    state["initial_equity"] = crypto_state["initial_equity"]
            except Exception:
                pass
        tick = {}
        if TICK_SUMMARY_FILE.exists():
            tick = json.loads(TICK_SUMMARY_FILE.read_text())
        equity = _safe_float(tick.get("equity"), 0)
        if equity <= 0:
            equity = _safe_float(state.get("cash", 0), 0)
            for p in state.get("positions", []):
                qty = _safe_float(p.get("quantity", 0))
                avg = _safe_float(p.get("avg_entry_price", 0))
                if qty != 0 and avg > 0:
                    equity += qty * avg
        if equity <= 0:
            equity = _safe_float(state.get("cash", 0), 0)
        pos_list = []
        symbols_all: list[str] = []
        for p in state.get("positions", []):
            qty = _safe_float(p.get("quantity", 0))
            if qty == 0:
                continue
            avg = _safe_float(p.get("avg_entry_price", 0))
            sym = str(p.get("symbol", ""))
            if not sym:
                continue
            if avg <= 0:
                symbols_all.append(sym)
            pos_list.append({
                "symbol": sym,
                "quantity": qty,
                "side": "long" if qty > 0 else "short",
                "avg_entry_price": avg,
                "market_value": abs(qty) * avg if avg > 0 else 0,
                "unrealized_pl": 0.0,
            })
        if not symbols_all:
            symbols_all = [p["symbol"] for p in pos_list]
        price_map = _fetch_prices(symbols_all)
        total_unrealized = 0.0
        for p in pos_list:
            if p["avg_entry_price"] <= 0 and p["symbol"] in price_map:
                p["avg_entry_price"] = price_map[p["symbol"]]
                p["market_value"] = abs(p["quantity"]) * p["avg_entry_price"]
            px = price_map.get(p["symbol"], p["avg_entry_price"])
            if px and px > 0:
                if p["quantity"] > 0:
                    u = (px - p["avg_entry_price"]) * p["quantity"]
                else:
                    u = (p["avg_entry_price"] - px) * abs(p["quantity"])
                p["unrealized_pl"] = round(u, 2)
                p["market_value"] = abs(p["quantity"]) * px
                total_unrealized += u
        initial = _safe_float(state.get("initial_equity", 100_000), 100_000)
        return {
            "positions": pos_list,
            "equity": equity,
            "unrealized_pl": round(total_unrealized, 2),
            "source": "paper_state",
            "initial_equity": initial,
        }
    except Exception:
        return None


@app.get("/kill_switch")
def kill_switch_status() -> dict[str, Any]:
    """Kill switch status."""
    from src.kill_switch import is_halted
    return {"halted": is_halted()}


@app.post("/kill_switch/activate")
def kill_switch_activate(reason: str = "Dashboard") -> dict[str, Any]:
    from src.kill_switch import activate
    activate(reason=reason)
    return {"halted": True, "message": "Trading halted"}


@app.post("/kill_switch/deactivate")
def kill_switch_deactivate() -> dict[str, Any]:
    from src.kill_switch import deactivate
    deactivate()
    return {"halted": False, "message": "Trading resumed"}


@app.get("/account")
def account() -> dict[str, Any]:
    """Account: equity, buying power, cash. When BROKER=ibkr, prefer IBKR over paper_state."""
    from src.config import EnvSettings
    env = EnvSettings()
    broker = getattr(env, "broker", "alpaca") or "alpaca"
    if broker == "ibkr":
        try:
            b = _get_broker_for_api()
            if b:
                eq = b.get_equity()
                bp = b.get_buying_power()
                cash_by_ccy = {}
                netliq_by_ccy = {}
                try:
                    cash_by_ccy = b.get_cash_balances()
                except Exception:
                    cash_by_ccy = {}
                try:
                    netliq_by_ccy = b.get_net_liquidation_by_ccy()
                except Exception:
                    netliq_by_ccy = {}
                if eq > 0 or (bp or 0) != 0:
                    display_cap = _get_ibkr_display_capital()
                    init_eq = display_cap if display_cap else eq
                    return {
                        "equity": eq,
                        "cash": bp or 0,
                        "buying_power": bp or 0,
                        "cash_by_ccy": cash_by_ccy,
                        "netliq_by_ccy": netliq_by_ccy,
                        "status": "ACTIVE",
                        "source": "ibkr",
                        "initial_equity": init_eq,
                        "is_paper": str(getattr(env, "ibkr_port", 7497)) == "7497",
                    }
        except Exception as e:
            pass
    paper = _get_paper_account()
    if paper and (paper.get("equity", 0) > 0 or paper.get("cash", 0) != 0):
        display_cap = _get_ibkr_display_capital() if broker == "ibkr" else None
        if display_cap:
            paper = dict(paper)
            paper["initial_equity"] = display_cap
        return paper
    result = {"equity": 0, "cash": 0, "buying_power": 0, "status": "unknown"}
    if broker == "ibkr":
        try:
            b = _get_broker_for_api()
            if not b:
                result.update({"status": "error", "error": "IBKR unavailable"})
            else:
                eq = b.get_equity()
                bp = b.get_buying_power()
                display_cap = _get_ibkr_display_capital()
                init_eq = display_cap if display_cap else eq
                result = {"equity": eq, "cash": bp or 0, "buying_power": bp or 0, "status": "ACTIVE", "source": "ibkr", "initial_equity": init_eq, "is_paper": str(getattr(env, "ibkr_port", 7497)) == "7497"}
        except Exception as e:
            result.update({"status": "error", "error": str(e)[:200]})
    else:
        if not getattr(env, "alpaca_api_key", ""):
            result["status"] = "no_keys"
        else:
            try:
                import alpaca_trade_api as ata
                api = ata.REST(env.alpaca_api_key, env.alpaca_secret_key, env.alpaca_base_url)
                acc = api.get_account()
                eq = _safe_float(acc.equity)
                cash = _safe_float(acc.cash)
                bp = _safe_float(getattr(acc, "buying_power", cash))
                result = {"equity": eq, "cash": cash, "buying_power": bp, "status": str(getattr(acc, "status", "ACTIVE")), "is_paper": "paper" in (env.alpaca_base_url or "")}
            except Exception as e:
                result.update({"equity": 0, "cash": 0, "buying_power": 0, "status": "error", "error": str(e)[:200]})
    if result.get("equity", 0) <= 0:
        paper = _get_paper_account()
        if paper and paper.get("equity", 0) > 0:
            return paper
    return result


@app.get("/positions")
def positions() -> dict[str, Any]:
    """Current positions. When BROKER=ibkr, prefer IBKR over paper_state."""
    from src.config import EnvSettings
    env = EnvSettings()
    broker = getattr(env, "broker", "alpaca") or "alpaca"
    result: dict[str, Any] = {"positions": [], "equity": 0}
    if broker == "ibkr":
        try:
            b = _get_broker_for_api()
            if b:
                pos_map = b.get_positions()
                equity = b.get_equity()
                pos_list = [{"symbol": s, "quantity": p.quantity, "side": "long" if p.quantity > 0 else "short", "avg_entry_price": p.avg_entry_price, "market_value": abs(p.quantity) * p.avg_entry_price, "unrealized_pl": getattr(p, "unrealized_pnl", 0)} for s, p in pos_map.items()]
                display_cap = _get_ibkr_display_capital()
                init_eq = display_cap if display_cap else equity
                result = {"positions": pos_list, "equity": equity, "source": "ibkr", "initial_equity": init_eq}
            else:
                result["error"] = "IBKR unavailable"
        except Exception as e:
            result["error"] = str(e)[:200]
    if broker == "ibkr" and result.get("source") == "ibkr":
        return result
    if result.get("equity", 0) <= 0 and not result.get("positions"):
        paper = _get_paper_positions()
        if paper and (paper.get("positions") or paper.get("equity", 0) > 0):
            display_cap = _get_ibkr_display_capital() if broker == "ibkr" else None
            if display_cap:
                paper = dict(paper)
                paper["initial_equity"] = display_cap
            return paper
    if broker != "ibkr":
        if getattr(env, "alpaca_api_key", ""):
            try:
                import alpaca_trade_api as ata
                api = ata.REST(env.alpaca_api_key, env.alpaca_secret_key, env.alpaca_base_url)
                equity = _safe_float(api.get_account().equity)
                pos_list = []
                for p in api.list_positions():
                    qty = _safe_float(getattr(p, "qty", 0))
                    if qty == 0:
                        continue
                    pos_list.append({"symbol": str(p.symbol), "quantity": qty, "side": "long" if qty > 0 else "short", "avg_entry_price": _safe_float(p.avg_entry_price), "market_value": _safe_float(p.market_value), "unrealized_pl": _safe_float(getattr(p, "unrealized_pl", 0))})
                result = {"positions": pos_list, "equity": equity}
            except Exception as e:
                result["error"] = str(e)[:200]
    if result.get("equity", 0) <= 0 or not result.get("positions"):
        paper = _get_paper_positions()
        if paper and (paper.get("positions") or paper.get("equity", 0) > 0):
            if broker == "ibkr":
                dc = _get_ibkr_display_capital()
                if dc:
                    paper = dict(paper)
                    paper["initial_equity"] = dc
            return paper
    return result


@app.get("/orders")
def orders() -> dict[str, Any]:
    """Open orders from broker."""
    from src.config import EnvSettings
    env = EnvSettings()
    broker = getattr(env, "broker", "alpaca") or "alpaca"
    if broker == "ibkr":
        try:
            b = _get_broker_for_api()
            if not b:
                return {"orders": []}
            return {"orders": b.get_open_orders()}
        except Exception as e:
            return {"orders": [], "error": str(e)[:200]}
    if not getattr(env, "alpaca_api_key", ""):
        return {"orders": []}
    try:
        import alpaca_trade_api as ata
        api = ata.REST(env.alpaca_api_key, env.alpaca_secret_key, env.alpaca_base_url)
        order_list = [{"id": o.id, "symbol": o.symbol, "side": o.side, "qty": float(o.qty or 0), "filled_qty": float(o.filled_qty or 0), "type": o.type, "status": o.status} for o in api.list_orders(status="open")]
        return {"orders": order_list}
    except Exception as e:
        return {"orders": [], "error": str(e)[:200]}


def _get_paper_pnl() -> dict[str, Any] | None:
    """P&L from paper sim: equity change + win rate from closed trades + recent orders."""
    from src.config import EnvSettings
    env = EnvSettings()
    paper_acc = _get_paper_account()
    if not paper_acc or paper_acc.get("source") != "paper_state":
        return None
    equity = _safe_float(paper_acc.get("equity", 0))
    initial = _safe_float(paper_acc.get("initial_equity", 0)) or 100_000
    if getattr(env, "broker", "") == "ibkr":
        dc = _get_ibkr_display_capital()
        if dc:
            initial = dc
    unrealized = equity - initial
    tick_data = {}
    if TICK_SUMMARY_FILE.exists():
        try:
            tick_data = json.loads(TICK_SUMMARY_FILE.read_text())
        except Exception:
            pass
    trades_count = int(tick_data.get("trades_count", 0))
    activity = tick_data.get("activity", [])
    orders = [a for a in activity if a.get("type") == "order"]
    recent = [
        {"symbol": a.get("symbol", ""), "side": a.get("side", ""), "quantity": a.get("qty", 0), "direction": a.get("side", ""), "entry_price": None, "exit_price": None, "pnl": None, "closed_at": "open", "exit_reason": "open"}
        for a in reversed(orders[-30:])
    ]
    wins, losses, win_rate = 0, 0, 0.0
    closed_recent = []
    try:
        from src.config import EnvSettings
        from src.database import init_db, get_session_factory
        from src.trade_history import get_recent_trades
        env = EnvSettings()
        init_db(database_url=env.database_url)
        factory = get_session_factory(env.database_url)
        with factory() as session:
            trades = get_recent_trades(session, hours=24 * 30)
            if trades:
                wins = sum(1 for t in trades if _safe_float(getattr(t, "pnl", 0)) >= 0)
                losses = max(0, len(trades) - wins)
                win_rate = (wins / len(trades) * 100) if trades else 0
                closed_recent = [{"symbol": str(getattr(t, "symbol", "")), "direction": str(getattr(t, "direction", "")), "side": str(getattr(t, "side", "")), "entry_price": _safe_float(getattr(t, "entry_price")), "exit_price": _safe_float(getattr(t, "exit_price")), "quantity": _safe_float(getattr(t, "quantity")), "pnl": _safe_float(getattr(t, "pnl")), "exit_reason": str(getattr(t, "exit_reason", "")), "closed_at": str(getattr(t, "closed_at", ""))} for t in trades[:30]]
    except Exception:
        pass
    if closed_recent:
        recent = closed_recent
    return {
        "total_pnl": round(unrealized, 2),
        "unrealized_pnl": round(unrealized, 2),
        "trades_count": trades_count,
        "wins": wins,
        "losses": losses,
        "win_rate": round(win_rate, 1),
        "recent": recent,
        "source": "paper_state",
        "initial_equity": initial,
    }


@app.get("/pnl")
def pnl() -> dict[str, Any]:
    """P&L: from paper sim (equity change) or closed trades in DB."""
    paper_pnl = _get_paper_pnl()
    if paper_pnl:
        return paper_pnl
    from src.config import EnvSettings
    from src.database import init_db, get_session_factory
    from src.trade_history import get_recent_trades
    env = EnvSettings()
    try:
        init_db(database_url=env.database_url)
        factory = get_session_factory(env.database_url)
        session = factory()
        try:
            trades = get_recent_trades(session, hours=24 * 7)
            total_pnl = sum(_safe_float(getattr(t, "pnl", 0)) for t in trades)
            wins = sum(1 for t in trades if _safe_float(getattr(t, "pnl", 0)) >= 0)
            losses = max(0, len(trades) - wins)
            recent = [{"symbol": str(getattr(t, "symbol", "")), "direction": str(getattr(t, "direction", "")), "side": str(getattr(t, "side", "")), "entry_price": _safe_float(getattr(t, "entry_price")), "exit_price": _safe_float(getattr(t, "exit_price")), "quantity": _safe_float(getattr(t, "quantity")), "pnl": _safe_float(getattr(t, "pnl")), "pnl_pct": _safe_float(getattr(t, "pnl_pct")), "exit_reason": str(getattr(t, "exit_reason", "")), "closed_at": str(getattr(t, "closed_at", ""))} for t in trades[:30]]
            win_rate = (wins / len(trades) * 100) if trades else 0
            return {"total_pnl": total_pnl, "trades_count": len(trades), "wins": wins, "losses": losses, "win_rate": win_rate, "recent": recent}
        finally:
            session.close()
    except Exception as e:
        return {"total_pnl": 0, "trades_count": 0, "wins": 0, "losses": 0, "win_rate": 0, "recent": [], "error": str(e)[:200]}


@app.get("/activity")
def activity() -> dict[str, Any]:
    """Last tick from paper runner."""
    path = OUTPUT_DIR / "tick_summary.json"
    if not path.exists():
        return {"last_tick": None, "activity": [], "equity": None, "positions_count": 0, "signals_count": 0}
    try:
        data = json.loads(path.read_text())
        return {"last_tick": data.get("last_tick"), "activity": data.get("activity", []), "equity": data.get("equity"), "positions_count": data.get("positions_count", 0), "signals_count": data.get("signals_count", 0), "trades_count": data.get("trades_count", 0)}
    except Exception:
        return {"last_tick": None, "activity": [], "equity": None, "positions_count": 0, "signals_count": 0}


@app.get("/config")
def config_info() -> dict[str, Any]:
    """Config summary."""
    from src.config import AppConfig, EnvSettings
    env = EnvSettings()
    broker = getattr(env, "broker", "alpaca") or "alpaca"
    cfg_path = PROJ_ROOT / "configs" / ("ibkr_paper_small.yaml" if broker == "ibkr" else "alpaca_paper.yaml")
    if broker == "ibkr" and not cfg_path.exists():
        cfg_path = PROJ_ROOT / "configs" / "ibkr_paper.yaml"
    if not cfg_path.exists():
        return {"mode": "", "broker": "", "strategy": "", "symbols_count": 0}
    try:
        cfg = AppConfig.from_yaml(str(cfg_path))
        dc = cfg.data if hasattr(cfg, "data") and cfg.data else None
        out = {"mode": cfg.mode, "broker": cfg.broker, "strategy": cfg.strategy.name, "symbols_count": len(cfg.symbols), "data_provider": getattr(dc, "provider", "yahoo") if dc else "yahoo", "data_interval": getattr(dc, "interval", "1D") if dc else "1D", "interval_minutes": cfg.schedule.interval_minutes if cfg.schedule else 1}
        ic = getattr(cfg, "initial_cash", None)
        if ic is not None and 0 < ic < 100_000:
            out["initial_cash"] = ic
        return out
    except Exception:
        return {"mode": "", "broker": "", "strategy": "", "symbols_count": 0}


@app.get("/api/categories")
def list_dashboard_categories() -> dict[str, Any]:
    """User-defined categories for the dashboard (stored under output/)."""
    return {"categories": _load_dashboard_categories()}


@app.post("/api/categories")
def create_dashboard_category(body: DashboardCategoryCreate) -> dict[str, Any]:
    items = _load_dashboard_categories()
    cid = (body.id or "").strip() or f"cat_{uuid.uuid4().hex[:12]}"
    if any(c.get("id") == cid for c in items):
        return {"ok": False, "error": "id already exists"}
    cat = {"id": cid, "name": body.name.strip(), "description": (body.description or "").strip()}
    items.append(cat)
    _save_dashboard_categories(items)
    return {"ok": True, "category": cat}


@app.put("/api/categories/{category_id}")
def update_dashboard_category(category_id: str, body: DashboardCategoryUpdate) -> dict[str, Any]:
    items = _load_dashboard_categories()
    patch = body.model_dump(exclude_unset=True)
    if not patch:
        return {"ok": False, "error": "no fields to update"}
    for i, c in enumerate(items):
        if c.get("id") != category_id:
            continue
        if "name" in patch:
            items[i]["name"] = str(patch["name"]).strip()
        if "description" in patch:
            items[i]["description"] = str(patch["description"] or "").strip()
        _save_dashboard_categories(items)
        return {"ok": True, "category": items[i]}
    return {"ok": False, "error": "not found"}


@app.delete("/api/categories/{category_id}")
def delete_dashboard_category(category_id: str) -> dict[str, Any]:
    items = _load_dashboard_categories()
    new_items = [c for c in items if c.get("id") != category_id]
    if len(new_items) == len(items):
        return {"ok": False, "error": "not found"}
    _save_dashboard_categories(new_items)
    return {"ok": True}


@app.get("/markets")
def markets() -> dict[str, Any]:
    """Which exchanges are currently open (US, TSX, LSE, TSE, CRYPTO)."""
    try:
        from src.market_sessions import open_markets, SESSIONS
        open_list = open_markets(include_pre=True, include_post=True)
        return {"open": open_list, "all": list(SESSIONS.keys())}
    except Exception:
        return {"open": [], "all": ["US", "TSX", "CRYPTO"]}


@app.get("/equity_history")
def equity_history() -> dict[str, Any]:
    """Equity curve from output file."""
    history = []
    hist_file = OUTPUT_DIR / "equity_history.jsonl"
    if hist_file.exists():
        try:
            for line in hist_file.read_text().strip().split("\n")[-200:]:
                if line.strip():
                    d = json.loads(line)
                    history.append({"t": d.get("t", "")[:19], "v": d.get("v", 0)})
        except Exception:
            pass
    return {"history": history}


@app.get("/stats")
def stats() -> dict[str, Any]:
    """Full trading stats: invested, return %, Sharpe, max drawdown, profit factor, etc."""
    from src.config import EnvSettings
    env = EnvSettings()
    broker = getattr(env, "broker", "alpaca") or "alpaca"
    initial = 100_000.0
    equity = 0.0
    display_cap = _get_ibkr_display_capital() if broker == "ibkr" else None
    if broker == "ibkr" and display_cap:
        initial = display_cap
    if broker == "ibkr":
        try:
            b = _get_broker_for_api()
            if b:
                eq = b.get_equity()
                if eq > 0:
                    equity = eq
                    if not display_cap:
                        initial = eq
        except Exception:
            pass
    paper = _get_paper_account()
    if not equity and paper and not display_cap:
        initial = _safe_float(paper.get("initial_equity", 0), 100_000) or 100_000
    elif not equity and not display_cap and PAPER_STATE_FILE.exists():
        try:
            st = json.loads(PAPER_STATE_FILE.read_text())
            initial = _safe_float(st.get("initial_equity", 100_000), 100_000) or 100_000
        except Exception:
            pass
    if not equity:
        equity = _safe_float(paper.get("equity", 0), 0) if paper else 0
    if not equity and PAPER_STATE_FILE.exists():
        tick = {}
        if TICK_SUMMARY_FILE.exists():
            try:
                tick = json.loads(TICK_SUMMARY_FILE.read_text())
                equity = _safe_float(tick.get("equity"), 0)
            except Exception:
                pass
    hist_file = OUTPUT_DIR / "equity_history.jsonl"
    max_dd = 0.0
    sharpe = 0.0
    peak = initial
    returns: list[float] = []
    if hist_file.exists() and initial > 0:
        try:
            vals = []
            for line in hist_file.read_text().strip().split("\n")[-500:]:
                if line.strip():
                    d = json.loads(line)
                    v = _safe_float(d.get("v"), 0)
                    vals.append(v)
            for v in vals:
                if v > peak:
                    peak = v
                dd = (peak - v) / peak if peak > 0 else 0
                if dd > max_dd:
                    max_dd = dd
            for i in range(1, len(vals)):
                if vals[i - 1] and vals[i - 1] > 0:
                    r = (vals[i] - vals[i - 1]) / vals[i - 1]
                    returns.append(r)
            if returns:
                import math
                mean_r = sum(returns) / len(returns)
                std_r = math.sqrt(sum((x - mean_r) ** 2 for x in returns) / len(returns)) if len(returns) > 1 else 0
                sharpe = (mean_r / std_r * math.sqrt(252)) if std_r > 0 else 0
        except Exception:
            pass
    return_pct = ((equity - initial) / initial * 100) if initial > 0 and equity else 0
    out: dict[str, Any] = {
        "invested": initial,
        "equity": equity,
        "return_pct": round(return_pct, 2),
        "max_drawdown_pct": round(max_dd * 100, 2),
        "sharpe_ratio": round(sharpe, 2),
        "profit_factor": 0,
        "best_trade": 0,
        "worst_trade": 0,
        "avg_win": 0,
        "avg_loss": 0,
        "total_trades": 0,
    }
    try:
        from src.config import EnvSettings
        from src.database import init_db, get_session_factory
        from src.trade_history import get_recent_trades
        env = EnvSettings()
        init_db(database_url=env.database_url)
        factory = get_session_factory(env.database_url)
        with factory() as session:
            trades = get_recent_trades(session, hours=24 * 30)
            if trades:
                gross_profit = sum(_safe_float(t.pnl) for t in trades if _safe_float(t.pnl) > 0)
                gross_loss = abs(sum(_safe_float(t.pnl) for t in trades if _safe_float(t.pnl) < 0))
                out["profit_factor"] = round((gross_profit / gross_loss) if gross_loss > 0 else gross_profit, 2)
                pnls = [_safe_float(t.pnl) for t in trades]
                wins = [p for p in pnls if p > 0]
                losses = [p for p in pnls if p < 0]
                out["best_trade"] = max(pnls)
                out["worst_trade"] = min(pnls)
                out["avg_win"] = round(sum(wins) / len(wins), 2) if wins else 0
                out["avg_loss"] = round(sum(losses) / len(losses), 2) if losses else 0
                out["total_trades"] = len(trades)
    except Exception:
        pass
    return out


@app.get("/status")
def status() -> dict[str, Any]:
    """Process running + kill switch."""
    from datetime import datetime, timezone
    from src.kill_switch import is_halted
    halted = is_halted()
    process_running = False
    last_tick = None
    hb = PROJ_ROOT / "output" / "heartbeat.json"
    if hb.exists():
        try:
            data = json.loads(hb.read_text())
            last = data.get("last_tick", "")
            if last:
                try:
                    dt = datetime.fromisoformat(last.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    age_sec = (datetime.now(timezone.utc) - dt).total_seconds()
                    process_running = age_sec < 300
                    last_tick = last
                except Exception:
                    pass
        except Exception:
            pass
    return {"halted": halted, "process_running": process_running, "last_tick": last_tick, "status": "active" if process_running and not halted else ("halted" if halted else "stopped")}


@app.get("/", response_class=HTMLResponse)
@app.get("/dashboard", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    """Serve dashboard."""
    dashboard_path = PROJ_ROOT / "static" / "dashboard.html"
    if dashboard_path.exists():
        return HTMLResponse(dashboard_path.read_text())
    return HTMLResponse(
        """<!DOCTYPE html><html><head><title>Trading System</title></head><body>
        <h1>Trading System</h1>
        <p><a href="/health">Health</a> | <a href="/metrics">Metrics</a></p>
        </body></html>"""
    )


def _get_datahub():
    global _DATAHUB, _DATAHUB_ERROR
    if _DATAHUB is None:
        _DATAHUB_ERROR = None
        try:
            from src.services.datahub.hub import get_datahub
            _DATAHUB = get_datahub()
            _DATAHUB.start()
        except Exception as e:
            import traceback
            _DATAHUB_ERROR = f"{type(e).__name__}: {e}"
            import logging
            logging.getLogger("api").warning("DataHub init failed: %s", e)
            logging.getLogger("api").debug(traceback.format_exc())
    return _DATAHUB


@app.on_event("startup")
async def _startup_datahub():
    global _POLL_TASK
    hub = _get_datahub()
    if hub:

        async def _poll():
            while True:
                try:
                    await asyncio.sleep(15)
                    hub.get_quotes(["SPY", "QQQ", "AAPL", "NVDA"])
                    await asyncio.sleep(30)
                    hub.get_news(["SPY", "AAPL", "NVDA"], limit=20)
                except asyncio.CancelledError:
                    break
                except Exception:
                    pass

        _POLL_TASK = asyncio.create_task(_poll())


@app.on_event("shutdown")
async def _shutdown_datahub():
    global _DATAHUB, _POLL_TASK
    if _POLL_TASK:
        _POLL_TASK.cancel()
        try:
            await _POLL_TASK
        except asyncio.CancelledError:
            pass
        _POLL_TASK = None
    if _DATAHUB:
        _DATAHUB.stop()
        _DATAHUB = None


@app.get("/api/quotes")
def api_quotes(symbols: str = "SPY,QQQ,AAPL,NVDA") -> dict[str, Any]:
    """Real-time quotes from DataHub with Yahoo fallback."""
    from datetime import datetime, timezone
    sym_list = [s.strip() for s in symbols.split(",") if s.strip()][:20]
    quotes: list[dict[str, Any]] = []
    hub = _get_datahub()
    if hub:
        quotes = hub.get_quotes(sym_list) or []
    if not quotes and sym_list:
        price_map = _fetch_prices(sym_list)
        quotes = [{"symbol": s, "price": p, "change_pct": None} for s, p in price_map.items() if p and p > 0]
    return {"quotes": quotes, "fetched_at": datetime.now(timezone.utc).isoformat()}


@app.get("/api/candles")
def api_candles(symbol: str = "SPY", tf: str = "5m", limit: int = 500) -> dict[str, Any]:
    """OHLCV candles from DataHub."""
    hub = _get_datahub()
    if not hub:
        return {"candles": [], "error": "DataHub unavailable"}
    candles = hub.get_candles(symbol, tf, limit)
    return {"symbol": symbol, "tf": tf, "candles": candles}


@app.get("/api/predictions")
def api_predictions(symbols: str = "SLV,GLD,USO,DBA,SPY,QQQ,AAPL,NVDA,TSLA") -> dict[str, Any]:
    """Price predictions: direction, target, support, resistance. Silver featured daily."""
    try:
        from src.services.predictions import get_predictions
        sym_list = [s.strip() for s in symbols.split(",") if s.strip()] if symbols else None
        return get_predictions(sym_list)
    except Exception as e:
        return {"predictions": [], "silver_daily": None, "error": str(e)[:200]}


@app.get("/api/news")
def api_news(symbols: str = "", limit: int = 50) -> dict[str, Any]:
    """News from DataHub."""
    hub = _get_datahub()
    if not hub:
        return {"items": [], "error": f"DataHub unavailable. {_DATAHUB_ERROR or ''}"}
    sym_list = [s.strip() for s in symbols.split(",") if s.strip()] if symbols else None
    items = hub.get_news(sym_list, limit)
    from datetime import datetime, timezone
    return {"items": items, "fetched_at": datetime.now(timezone.utc).isoformat()}


@app.get("/api/datahub/debug")
def api_datahub_debug() -> dict[str, Any]:
    """Debug DataHub init - shows error if failed."""
    hub = _get_datahub()
    return {
        "connected": hub is not None,
        "error": _DATAHUB_ERROR,
        "env_loaded": bool((PROJ_ROOT / ".env").exists()),
    }


@app.get("/api/datahub/status")
def api_datahub_status() -> dict[str, Any]:
    """DataHub connection status."""
    hub = _get_datahub()
    redis_ok = False
    if hub:
        from src.services.datahub.cache import RedisCache
        if isinstance(hub.cache, RedisCache):
            try:
                redis_ok = hub.cache._client() is not None
            except Exception:
                pass
    return {"connected": hub is not None, "redis": redis_ok}


@app.get("/api/learned_rules")
def api_learned_rules() -> dict[str, Any]:
    """Learned mistake rules - avoid repeating past errors."""
    from sqlalchemy import select
    from src.database import MistakeRuleModel, get_session_factory
    from src.config import EnvSettings
    env = EnvSettings()
    factory = get_session_factory(env.database_url)
    rules = []
    with factory() as session:
        rows = session.execute(
            select(MistakeRuleModel).where(MistakeRuleModel.is_active == True)
        ).scalars().all()
        for r in rows:
            m = r[0]
            rules.append({
                "rule_type": m.rule_type,
                "symbol": m.symbol,
                "direction": m.direction,
                "description": m.description,
                "mistake_count": m.mistake_count,
            })
    return {"rules": rules}


@app.get("/api/sse")
async def api_sse():
    """Server-Sent Events - real-time quotes, news."""
    try:
        from src.services.datahub.gateway import sse_stream
        return StreamingResponse(
            sse_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
        )
    except ImportError:
        async def fallback():
            from datetime import datetime, timezone
            while True:
                yield f"data: {{\"ts\": \"{datetime.now(timezone.utc).isoformat()}\"}}\n\n"
                await asyncio.sleep(30)
        return StreamingResponse(
            fallback(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )
