"""News sentiment from Polygon + NewsAPI via Data Hub. Used for trading decisions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable
from datetime import datetime, timedelta, timezone

NEG = frozenset([
    "crash", "collapse", "plunge", "plummet", "decline", "fall", "drop", "downturn",
    "recession", "loss", "bearish", "sell", "warning", "cut", "miss", "weak", "failure",
    "fraud", "lawsuit", "recall", "layoff", "bankrupt", "default", "crisis", "panic",
    "down", "negative", "concern", "fear", "risk", "slump", "tumble", "dive",
])
POS = frozenset([
    "surge", "rally", "soar", "gain", "rise", "growth", "bullish", "beat", "raise",
    "upgrade", "approval", "breakthrough", "record", "strong", "robust", "recovery",
    "positive", "outperform", "exceed", "expansion", "profit", "boost", "deal",
])


@dataclass
class NewsContext:
    """Per-symbol news sentiment and conditions."""

    symbol: str
    sentiment: float  # -1 to 1
    news_count: int
    credibility_weighted: float
    last_updated: datetime


def _score_text(text: str) -> float:
    """Simple keyword sentiment; returns -1 to 1."""
    if not text:
        return 0.0
    t = text.lower()
    words = set(re.findall(r"\b[a-z]{3,}\b", t))
    neg_hits = len(words & NEG)
    pos_hits = len(words & POS)
    total = neg_hits + pos_hits
    if total == 0:
        return 0.0
    return (pos_hits - neg_hits) / total


def get_sentiment_for_symbols(
    symbols: list[str],
    hub_get_news: Callable[..., list],
    limit: int = 50,
) -> dict[str, NewsContext]:
    """
    Fetch news from Data Hub (Polygon + NewsAPI), compute sentiment per symbol.
    hub_get_news(symbols, limit) -> list of news items with title, summary, symbols, credibility_score.
    """
    try:
        raw = hub_get_news(symbols=symbols, limit=limit)
    except Exception:
        raw = []
    items = raw if isinstance(raw, list) else getattr(raw, "items", []) or []
    by_symbol: dict[str, list[tuple[float, float]]] = {s: [] for s in symbols}

    now = datetime.now(timezone.utc)
    for item in items:
        if isinstance(item, dict):
            title = item.get("title", "") or ""
            summary = item.get("summary", "") or ""
            cred = float(item.get("credibility_score", 0.5))
            syms = item.get("symbols", [])
            pub = item.get("published_at") or item.get("fetched_at")
        else:
            title = getattr(item, "title", "") or ""
            summary = getattr(item, "summary", "") or ""
            cred = float(getattr(item, "credibility_score", 0.5))
            syms = getattr(item, "symbols", []) or []
            pub = getattr(item, "published_at", None) or getattr(item, "fetched_at", None)

        text = f"{title} {summary}"
        score = _score_text(text)
        try:
            if pub:
                pub_dt = pub if hasattr(pub, "timestamp") else datetime.fromisoformat(str(pub).replace("Z", "+00:00"))
                age_h = (now - pub_dt).total_seconds() / 3600
                recency = max(0.3, 1.0 - age_h / 48)
                cred *= recency
        except Exception:
            pass
        syms_upper = [str(x).upper() for x in syms] if syms else []
        for s in symbols:
            s_upper = s.upper()
            news_form = s_upper.replace("-USD", "").replace("/USD", "").replace("X:", "") if "USD" in s_upper or s_upper.startswith("X:") else s_upper
            match = not syms or s_upper in syms_upper or news_form in syms_upper
            if match:
                by_symbol[s].append((score, cred))

    result: dict[str, NewsContext] = {}
    for s in symbols:
        pairs = by_symbol.get(s, [])
        if not pairs:
            result[s] = NewsContext(symbol=s, sentiment=0.0, news_count=0, credibility_weighted=0.0, last_updated=now)
            continue
        weighted = sum(sc * cr for sc, cr in pairs) / sum(cr for _, cr in pairs) if pairs else 0.0
        avg = sum(sc for sc, _ in pairs) / len(pairs)
        result[s] = NewsContext(
            symbol=s,
            sentiment=max(-1.0, min(1.0, avg)),
            news_count=len(pairs),
            credibility_weighted=max(-1.0, min(1.0, weighted)),
            last_updated=now,
        )
    return result
