"""Polygon.io adapter - equities."""

import logging
import time
from datetime import datetime, timezone

from src.services.datahub.schemas import CandleHub, Quote
from src.services.datahub.vendors.base import with_retry

try:
    import requests
    _HAS_REQUESTS = True
except ImportError:
    _HAS_REQUESTS = False

logger = logging.getLogger("datahub.polygon")

BASE = "https://api.polygon.io"


def _parse_ts(ts_ms: int | None) -> datetime:
    if ts_ms is None:
        return datetime.now(timezone.utc)
    return datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)


def _interval_to_polygon(tf: str) -> tuple[int, str]:
    t = (tf or "1D").lower()
    m = {"1m": (1, "minute"), "5m": (5, "minute"), "15m": (15, "minute"),
         "1h": (1, "hour"), "1d": (1, "day")}
    return m.get(t, (1, "day"))


class PolygonAdapter:
    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def connect(self) -> bool:
        if not _HAS_REQUESTS or not self.api_key:
            return False
        try:
            r = requests.get(f"{BASE}/v2/aggs/ticker/AAPL/prev", params={"apiKey": self.api_key}, timeout=10)
            return r.status_code == 200
        except Exception:
            return True

    def disconnect(self) -> None:
        pass

    def fetch_quotes(self, symbols: list[str]) -> list[Quote]:
        if not _HAS_REQUESTS or not self.api_key or not symbols:
            return []
        quotes = []
        for symbol in symbols[:50]:
            start = time.perf_counter()
            try:
                r = requests.get(
                    f"{BASE}/v2/snapshot/locale/us/markets/stocks/tickers/{symbol}",
                    params={"apiKey": self.api_key}, timeout=10
                )
                if r.status_code == 429:
                    break
                r.raise_for_status()
                data = r.json()
            except Exception as e:
                logger.debug("fetch_quotes %s: %s", symbol, e)
                continue
            latency_ms = (time.perf_counter() - start) * 1000
            ticker = data.get("ticker", data) or {}
            day = ticker.get("day", {}) or {}
            prev = ticker.get("prevDay", {}) or {}
            last_trade = ticker.get("lastTrade", {}) or {}
            last_quote = ticker.get("lastQuote", {}) or {}
            c = float(last_trade.get("p") or day.get("c") or 0)
            if c <= 0:
                continue
            prev_c = float(prev.get("c") or c)
            change = c - prev_c if prev_c else None
            change_pct = (change / prev_c * 100) if prev_c and change is not None else None
            bid = float(last_quote.get("p")) if last_quote.get("p") is not None else None
            ask = float(last_quote.get("P")) if last_quote.get("P") is not None else None
            vol = float(day.get("v") or 0)
            ts = _parse_ts(last_trade.get("t") or day.get("t"))
            quotes.append(Quote(
                symbol=symbol, asset_class="equity", price=c, bid=bid, ask=ask,
                change=change, change_pct=change_pct, volume=vol, ts=ts,
                source="polygon", latency_ms=round(latency_ms, 1),
            ))
        return quotes

    def fetch_prev_close_quotes(self, symbols: list[str]) -> list[dict]:
        """Fallback: use previous day close when snapshot unavailable (free tier / outside hours)."""
        if not _HAS_REQUESTS or not self.api_key or not symbols:
            return []
        result = []
        now = datetime.now(timezone.utc)
        for symbol in symbols[:20]:
            try:
                r = requests.get(
                    f"{BASE}/v2/aggs/ticker/{symbol}/prev",
                    params={"apiKey": self.api_key, "adjusted": "true"},
                    timeout=10,
                )
                if r.status_code != 200:
                    continue
                data = r.json()
                res = data.get("results")
                if not res:
                    continue
                bar = res[0]
                c = float(bar.get("c", 0))
                if c <= 0:
                    continue
                o = float(bar.get("o", c))
                change = c - o
                change_pct = (change / o * 100) if o else None
                ts = _parse_ts(bar.get("t"))
                result.append({
                    "symbol": symbol, "asset_class": "equity", "price": c,
                    "bid": None, "ask": None, "change": change, "change_pct": change_pct,
                    "volume": float(bar.get("v", 0)), "ts": ts.isoformat(),
                    "source": "polygon_prev", "latency_ms": None,
                })
            except Exception as e:
                logger.debug("fetch_prev_close %s: %s", symbol, e)
        return result

    def fetch_candles(self, symbol: str, tf: str, start: datetime, end: datetime, limit: int = 500) -> list[CandleHub]:
        if not _HAS_REQUESTS or not self.api_key:
            return []
        mult, span = _interval_to_polygon(tf)
        from_ts = int(start.timestamp() * 1000)
        to_ts = int(end.timestamp() * 1000)
        ticker = symbol if "/" not in symbol else f"X:{symbol.replace('/', '')}"
        url = f"{BASE}/v2/aggs/ticker/{ticker}/range/{mult}/{span}/{from_ts}/{to_ts}"

        def _fetch():
            r = requests.get(url, params={"apiKey": self.api_key, "adjusted": "true", "sort": "asc", "limit": limit}, timeout=15)
            if r.status_code == 429:
                raise Exception("Rate limited")
            r.raise_for_status()
            results = r.json().get("results") or []
            candles = []
            for bar in results:
                ts_ms = bar.get("t", 0)
                start_dt = _parse_ts(ts_ms)
                from datetime import timedelta
                end_dt = start_dt + (timedelta(minutes=mult) if span == "minute" else timedelta(hours=mult) if span == "hour" else timedelta(days=mult))
                candles.append(CandleHub(
                    symbol=symbol, tf=tf, o=float(bar.get("o", 0)), h=float(bar.get("h", 0)),
                    l=float(bar.get("l", 0)), c=float(bar.get("c", 0)), v=float(bar.get("v", 0)),
                    start_ts=start_dt, end_ts=end_dt, source="polygon",
                ))
            return candles
        result = with_retry(_fetch)
        return result or []
