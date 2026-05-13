"""News vendor - NewsAPI + RSS."""

import hashlib
import logging
from datetime import datetime, timezone

from src.services.datahub.schemas import NewsItemHub

try:
    import requests
    _HAS_REQUESTS = True
except ImportError:
    _HAS_REQUESTS = False

logger = logging.getLogger("datahub.news")

TIER_1 = {"reuters", "ap", "financial times", "wsj", "bloomberg", "dow jones"}
TIER_2 = {"sec", "prnewswire", "business wire", "cnbc", "marketwatch", "yahoo"}
RSS_FEEDS = [
    "https://feeds.reuters.com/reuters/businessNews",
    "https://finance.yahoo.com/rss/headline?s=AAPL,SPY,QQQ,NVDA",
    "https://feeds.bloomberg.com/markets/news.rss",
]


def _tier(name: str) -> int:
    n = (name or "").lower()
    if any(s in n for s in TIER_1):
        return 1
    if any(s in n for s in TIER_2):
        return 2
    return 3


def _cred(tier: int) -> float:
    return {1: 0.9, 2: 0.7, 3: 0.4}.get(tier, 0.5)


def _make_id(title: str, url: str, pub: str) -> str:
    return f"n_{hashlib.sha256(f'{title}|{url}|{pub}'.encode()).hexdigest()[:16]}"


class NewsVendor:
    def __init__(self, newsapi_key: str = "", polygon_api_key: str = "") -> None:
        self.newsapi_key = newsapi_key
        self.polygon_api_key = polygon_api_key

    def connect(self) -> bool:
        return bool(self.newsapi_key or RSS_FEEDS)

    def disconnect(self) -> None:
        pass

    def fetch_news(self, symbols: list[str] | None = None, query: str = "", limit: int = 50) -> list[NewsItemHub]:
        items = []
        fetched_at = datetime.now(timezone.utc)
        if self.newsapi_key and _HAS_REQUESTS:
            items.extend(self._newsapi(query or "stock market", limit // 2, fetched_at))
        items.extend(self._rss(limit // 2, fetched_at))
        if self.polygon_api_key and _HAS_REQUESTS:
            items.extend(self._polygon(symbols or ["SPY"], limit // 2, fetched_at))
        seen = set()
        unique = []
        for i in items:
            k = (i.title[:80], i.url)
            if k not in seen:
                seen.add(k)
                unique.append(i)
        unique.sort(key=lambda x: x.published_at, reverse=True)
        return unique[:limit]

    def _newsapi(self, query: str, limit: int, fetched_at: datetime) -> list[NewsItemHub]:
        if not _HAS_REQUESTS or not self.newsapi_key:
            return []
        try:
            import urllib.parse
            url = f"https://newsapi.org/v2/everything?q={urllib.parse.quote(query)}&apiKey={self.newsapi_key}&pageSize={limit}&sortBy=publishedAt"
            r = requests.get(url, timeout=12)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            logger.warning("NewsAPI: %s", e)
            return []
        result = []
        for a in data.get("articles", [])[:limit]:
            pub = a.get("publishedAt", "")
            try:
                pub_dt = datetime.fromisoformat(pub.replace("Z", "+00:00"))
            except Exception:
                pub_dt = fetched_at
            src_name = (a.get("source") or {}).get("name", "newsapi") or "newsapi"
            tier = _tier(src_name)
            result.append(NewsItemHub(
                id=_make_id(a.get("title", ""), a.get("url", ""), pub),
                title=(a.get("title") or "")[:500], summary=(a.get("description") or "")[:1000],
                url=a.get("url", ""), source_name=src_name, source_tier=tier,
                published_at=pub_dt, fetched_at=fetched_at, credibility_score=_cred(tier),
                vendor="newsapi", endpoint="v2/everything",
            ))
        return result

    def _rss(self, limit: int, fetched_at: datetime) -> list[NewsItemHub]:
        result = []
        for feed_url in RSS_FEEDS[:5]:
            try:
                xml = requests.get(feed_url, headers={"User-Agent": "TradingBot/1.0"}, timeout=12).text if _HAS_REQUESTS else ""
                if not xml:
                    continue
            except Exception:
                continue
            import xml.etree.ElementTree as ET
            try:
                root = ET.fromstring(xml)
            except Exception:
                continue
            domain = feed_url.split("/")[2] if "/" in feed_url else "rss"
            tier = _tier(domain)
            for item in root.findall(".//item")[:limit]:
                title_el = item.find("title")
                link_el = item.find("link")
                pub_el = item.find("pubDate")
                title = (title_el.text or "").strip() if title_el is not None else ""
                link = (link_el.text or "").strip() if link_el is not None else ""
                pub = (pub_el.text or "").strip() if pub_el is not None else ""
                try:
                    from email.utils import parsedate_to_datetime
                    pub_dt = parsedate_to_datetime(pub)
                except Exception:
                    pub_dt = fetched_at
                result.append(NewsItemHub(
                    id=_make_id(title, link, pub), title=title[:500], summary="", url=link,
                    source_name=domain, source_tier=tier, published_at=pub_dt, fetched_at=fetched_at,
                    credibility_score=_cred(tier), vendor="rss", endpoint=feed_url,
                ))
        return result

    def _polygon(self, symbols: list[str], limit: int, fetched_at: datetime) -> list[NewsItemHub]:
        if not _HAS_REQUESTS or not self.polygon_api_key:
            return []
        try:
            ticker = ",".join(symbols[:5])
            r = requests.get("https://api.polygon.io/v2/reference/news",
                params={"apiKey": self.polygon_api_key, "ticker": ticker, "limit": limit}, timeout=12)
            if r.status_code == 429:
                return []
            r.raise_for_status()
            data = r.json()
        except Exception:
            return []
        result = []
        for art in data.get("results", [])[:limit]:
            pub = art.get("published_utc", "")
            try:
                pub_dt = datetime.fromisoformat(pub.replace("Z", "+00:00"))
            except Exception:
                pub_dt = fetched_at
            publisher = (art.get("publisher") or {}).get("name", "polygon")
            result.append(NewsItemHub(
                id=str(art.get("id", _make_id(art.get("title", ""), art.get("article_url", ""), pub))),
                title=(art.get("title") or "")[:500], summary=(art.get("description") or "")[:1000],
                url=art.get("article_url") or art.get("link", ""), source_name=publisher,
                source_tier=_tier(publisher), published_at=pub_dt, fetched_at=fetched_at,
                symbols=art.get("tickers", [])[:10], credibility_score=_cred(_tier(publisher)),
                vendor="polygon", endpoint="v2/reference/news",
            ))
        return result
