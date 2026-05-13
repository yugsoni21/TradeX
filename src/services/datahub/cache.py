"""Cache - Redis with in-memory fallback."""

import json
import logging
from datetime import datetime, timezone

logger = logging.getLogger("datahub.cache")

TTL_QUOTES = 5
TTL_CANDLES = 60
TTL_NEWS = 120


class MemoryCache:
    """In-memory cache fallback."""

    def __init__(self) -> None:
        self._store: dict[str, tuple[object, float]] = {}

    def get(self, key: str) -> object | None:
        entry = self._store.get(key)
        if not entry:
            return None
        val, expiry = entry
        if datetime.now(timezone.utc).timestamp() > expiry:
            del self._store[key]
            return None
        return val

    def set(self, key: str, value: object, ttl: int) -> None:
        self._store[key] = (value, datetime.now(timezone.utc).timestamp() + ttl)


class RedisCache:
    """Redis cache."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._redis = None

    def _client(self):
        if self._redis is None:
            try:
                import redis
                self._redis = redis.from_url(self._url, decode_responses=True)
                self._redis.ping()
            except Exception as e:
                logger.warning("Redis connect failed: %s", e)
                return None
        return self._redis

    def get(self, key: str) -> object | None:
        r = self._client()
        if not r:
            return None
        try:
            raw = r.get(key)
            return json.loads(raw) if raw else None
        except Exception:
            return None

    def set(self, key: str, value: object, ttl: int) -> None:
        r = self._client()
        if r:
            try:
                r.setex(key, ttl, json.dumps(value, default=str))
            except Exception:
                pass


def get_cache(redis_url: str | None = None) -> MemoryCache | RedisCache:
    """Return Redis cache if URL provided and working, else in-memory."""
    if redis_url and str(redis_url).strip().startswith("redis"):
        try:
            import redis
            r = redis.from_url(redis_url, decode_responses=True)
            r.ping()
            return RedisCache(redis_url)
        except ImportError:
            logger.warning("redis not installed; using in-memory cache")
        except Exception as e:
            logger.warning("Redis connect failed, using in-memory: %s", e)
    return MemoryCache()
