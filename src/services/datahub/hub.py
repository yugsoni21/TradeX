"""DataHub orchestrator."""

import hashlib
import logging
from datetime import datetime, timedelta, timezone

from src.services.datahub.bus import publish
from src.services.datahub.cache import TTL_CANDLES, TTL_NEWS, TTL_QUOTES, get_cache
from src.services.datahub.vendors.alpaca_adapter import AlpacaAdapter
from src.services.datahub.vendors.news_vendor import NewsVendor
from src.services.datahub.vendors.polygon_adapter import PolygonAdapter

logger = logging.getLogger("datahub")


class DataHub:
    def __init__(
        self,
        polygon_api_key: str = "",
        alpaca_api_key: str = "",
        alpaca_secret_key: str = "",
        alpaca_base_url: str = "https://paper-api.alpaca.markets",
        newsapi_key: str = "",
        redis_url: str | None = None,
        database_url: str | None = None,
    ) -> None:
        self.cache = get_cache(redis_url)
        self._polygon = PolygonAdapter(polygon_api_key) if polygon_api_key else None
        self._alpaca = AlpacaAdapter(alpaca_api_key, alpaca_secret_key, alpaca_base_url) if alpaca_api_key else None
        self._news = NewsVendor(newsapi_key=newsapi_key, polygon_api_key=polygon_api_key)

    def start(self) -> bool:
        ok = True
        if self._polygon:
            ok = self._polygon.connect() or ok
        if self._alpaca:
            ok = self._alpaca.connect() or ok
        self._news.connect()
        return ok

    def stop(self) -> None:
        if self._polygon:
            self._polygon.disconnect()
        if self._alpaca:
            self._alpaca.disconnect()
        self._news.disconnect()

    def get_quotes(self, symbols: list[str]) -> list[dict]:
        equities = [s for s in symbols if "/" not in s][:50]
        cache_key = f"quotes:{hashlib.md5(','.join(sorted(equities)).encode()).hexdigest()[:12]}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached
        result = []
        if equities and self._polygon:
            quotes = self._polygon.fetch_quotes(equities)
            result = [q.model_dump(mode="json") for q in quotes]
        if not result and equities and self._alpaca:
            quotes = self._alpaca.fetch_quotes(equities)
            result = [q.model_dump(mode="json") for q in quotes]
        if not result and equities and self._polygon:
            result = self._polygon.fetch_prev_close_quotes(equities)
        if result:
            self.cache.set(cache_key, result, TTL_QUOTES)
            publish("quotes", {"quotes": result, "ts": datetime.now(timezone.utc).isoformat()})
        return result

    def get_candles(self, symbol: str, tf: str = "5m", limit: int = 500) -> list[dict]:
        end = datetime.now(timezone.utc)
        start = end - (timedelta(hours=8) if tf == "1m" else timedelta(days=3) if tf == "5m" else timedelta(days=30))
        cache_key = f"candles:{symbol}:{tf}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached
        candles = []
        if self._polygon:
            candles = self._polygon.fetch_candles(symbol, tf, start, end, limit)
        if not candles and self._alpaca:
            candles = self._alpaca.fetch_candles(symbol, tf, start, end, limit)
        out = [c.model_dump(mode="json") for c in candles]
        if out:
            self.cache.set(cache_key, out, TTL_CANDLES)
            publish("candles", {"symbol": symbol, "tf": tf, "candles": out})
        return out

    def get_news(self, symbols: list[str] | None = None, limit: int = 50) -> list[dict]:
        symbols = symbols or ["SPY", "AAPL", "NVDA"]
        cache_key = f"news:{hashlib.md5(','.join(sorted(symbols)).encode()).hexdigest()[:12]}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached
        items = self._news.fetch_news(symbols=symbols, limit=limit)
        out = [i.model_dump(mode="json") for i in items]
        if out:
            self.cache.set(cache_key, out, TTL_NEWS)
            publish("news", {"items": out, "ts": datetime.now(timezone.utc).isoformat()})
        return out


def get_datahub():
    from src.config import EnvSettings
    env = EnvSettings()
    return DataHub(
        polygon_api_key=getattr(env, "polygon_api_key", "") or "",
        alpaca_api_key=getattr(env, "alpaca_api_key", "") or "",
        alpaca_secret_key=getattr(env, "alpaca_secret_key", "") or "",
        alpaca_base_url=getattr(env, "alpaca_base_url", "https://paper-api.alpaca.markets") or "https://paper-api.alpaca.markets",
        newsapi_key=getattr(env, "newsapi_key", "") or "",
        redis_url=getattr(env, "redis_url", "") or None,
        database_url=getattr(env, "database_url", "sqlite:///./data/trading.db") or "sqlite:///./data/trading.db",
    )
