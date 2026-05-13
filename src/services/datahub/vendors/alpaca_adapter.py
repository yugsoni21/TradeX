"""Alpaca adapter - stocks and crypto."""

import logging
import time
from datetime import datetime, timezone

from src.services.datahub.schemas import CandleHub, Quote
from src.services.datahub.vendors.base import with_retry

logger = logging.getLogger("datahub.alpaca")


def _parse_ts(ts) -> datetime:
    if ts is None:
        return datetime.now(timezone.utc)
    if hasattr(ts, "to_pydatetime"):
        return ts.to_pydatetime()
    if isinstance(ts, str):
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return datetime.now(timezone.utc)


class AlpacaAdapter:
    def __init__(self, api_key: str, secret_key: str, base_url: str) -> None:
        self.api_key = api_key
        self.secret_key = secret_key
        self.base_url = base_url
        self._api = None

    def connect(self) -> bool:
        if not self.api_key:
            return False
        try:
            import alpaca_trade_api as ata
            self._api = ata.REST(self.api_key, self.secret_key, self.base_url)
            self._api.get_account()
            return True
        except Exception as e:
            logger.warning("Alpaca connect: %s", e)
            return False

    def disconnect(self) -> None:
        self._api = None

    def fetch_quotes(self, symbols: list[str]) -> list[Quote]:
        if not self._api or not symbols:
            return []
        quotes = []
        for symbol in symbols[:50]:
            start = time.perf_counter()
            try:
                if "/" in symbol:
                    bars = self._api.get_crypto_bars(symbol, "1Hour", limit=1, loc="us")
                    if not bars:
                        continue
                    b = bars[-1]
                    raw = getattr(b, "_raw", {}) if hasattr(b, "_raw") else {}
                    c = float(raw.get("c", raw.get("close", 0)))
                    v = float(raw.get("v", raw.get("volume", 0)))
                    ts = _parse_ts(raw.get("t", getattr(b, "t", None)))
                else:
                    bars = self._api.get_bars(symbol, "1Hour", limit=1, feed="iex").df
                    if bars.empty:
                        continue
                    row = bars.iloc[-1]
                    c = float(row.get("close", row.get("c", 0)))
                    v = float(row.get("volume", row.get("v", 0)))
                    ts = _parse_ts(bars.index[-1])
                latency_ms = (time.perf_counter() - start) * 1000
                quotes.append(Quote(
                    symbol=symbol, asset_class="crypto" if "/" in symbol else "equity",
                    price=c, bid=None, ask=None, change=None, change_pct=None, volume=v,
                    ts=ts, source="alpaca", latency_ms=round(latency_ms, 1),
                ))
            except Exception as e:
                logger.debug("fetch_quotes %s: %s", symbol, e)
        return quotes

    def fetch_candles(self, symbol: str, tf: str, start: datetime, end: datetime, limit: int = 500) -> list[CandleHub]:
        if not self._api:
            return []
        try:
            from alpaca_trade_api.rest import TimeFrame, TimeFrameUnit
            atf = TimeFrame.Minute if tf == "1m" else TimeFrame(5, TimeFrameUnit.Minute) if tf == "5m" else TimeFrame.Hour if tf == "1h" else TimeFrame.Day
        except Exception:
            atf = "1Hour" if tf != "1D" else "1Day"
        start_str = start.strftime("%Y-%m-%dT%H:%M:%SZ")
        end_str = end.strftime("%Y-%m-%dT%H:%M:%SZ")
        candles = []
        try:
            if "/" in symbol:
                bars = self._api.get_crypto_bars(symbol, atf, start=start_str, end=end_str, limit=limit, loc="us")
                for b in bars or []:
                    raw = getattr(b, "_raw", {}) if hasattr(b, "_raw") else {}
                    ts = _parse_ts(raw.get("t", getattr(b, "t", None)))
                    from datetime import timedelta
                    end_ts = ts + (timedelta(hours=1) if tf != "1D" else timedelta(days=1))
                    candles.append(CandleHub(symbol=symbol, tf=tf, o=float(raw.get("o", 0)), h=float(raw.get("h", 0)),
                        l=float(raw.get("l", 0)), c=float(raw.get("c", 0)), v=float(raw.get("v", 0)),
                        start_ts=ts, end_ts=end_ts, source="alpaca"))
            else:
                bars = self._api.get_bars(symbol, atf, start_str, end_str, adjustment="all", feed="iex").df
                for ts_idx, row in bars.iterrows():
                    ts = _parse_ts(ts_idx)
                    from datetime import timedelta
                    end_ts = ts + (timedelta(hours=1) if tf != "1D" else timedelta(days=1))
                    candles.append(CandleHub(symbol=symbol, tf=tf, o=float(row.get("open", row.get("o", 0))),
                        h=float(row.get("high", row.get("h", 0))), l=float(row.get("low", row.get("l", 0))),
                        c=float(row.get("close", row.get("c", 0))), v=float(row.get("volume", row.get("v", 0))),
                        start_ts=ts, end_ts=end_ts, source="alpaca"))
        except Exception as e:
            logger.debug("fetch_candles %s: %s", symbol, e)
        return candles
