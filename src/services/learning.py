"""Learn from mistakes - record outcomes, extract rules, avoid repeats."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session


def record_closed_trade(
    session: Session,
    symbol: str,
    direction: str,
    side: str,
    entry_price: float,
    exit_price: float,
    quantity: float,
    pnl: float,
    pnl_pct: float,
    exit_reason: str,
    strategy_name: str,
    news_sentiment: float | None = None,
    market_vol: float | None = None,
    metadata: dict[str, Any] | None = None,
) -> int | None:
    """Record a closed trade with full context for learning."""
    from src.database import ClosedTradeModel

    meta = dict(metadata or {})
    if news_sentiment is not None:
        meta["news_sentiment"] = news_sentiment
    if market_vol is not None:
        meta["market_vol"] = market_vol

    m = ClosedTradeModel(
        symbol=symbol,
        direction=direction,
        side=side,
        entry_price=entry_price,
        exit_price=exit_price,
        quantity=quantity,
        pnl=pnl,
        pnl_pct=pnl_pct,
        exit_reason=exit_reason,
        strategy_name=strategy_name,
        metadata_=meta,
        closed_at=datetime.now(UTC),
    )
    session.add(m)
    session.flush()
    return m.id


def learn_from_mistakes(session: Session, min_mistakes: int = 2) -> list[dict]:
    """
    Analyze losing trades, extract patterns, create avoidance rules.
    Returns list of new rules created.
    """
    from src.database import ClosedTradeModel, MistakeRuleModel

    since = datetime.now(UTC) - timedelta(days=90)
    rows = session.execute(
        select(ClosedTradeModel)
        .where(ClosedTradeModel.closed_at >= since, ClosedTradeModel.pnl < 0)
        .order_by(ClosedTradeModel.closed_at.desc())
    ).scalars().all()
    mistakes = []
    for r in rows or []:
        mistakes.append(r[0] if hasattr(r, "__getitem__") and len(r) > 0 else r)

    by_pattern: dict[str, list] = {}
    for m in mistakes:
        meta = m.metadata_ or {}
        sent = meta.get("news_sentiment")
        vol_pct = meta.get("market_vol")
        key = None
        if sent is not None and sent < -0.3 and m.direction == "long":
            key = ("neg_news_long", m.symbol)
        elif sent is not None and sent > 0.3 and m.direction == "short":
            key = ("pos_news_short", m.symbol)
        elif vol_pct is not None and vol_pct > 3.0 and m.direction == "long":
            key = ("high_vol_long", m.symbol)
        elif vol_pct is not None and vol_pct > 3.0 and m.direction == "short":
            key = ("high_vol_short", m.symbol)
        if key:
            by_pattern.setdefault(json.dumps(key), []).append(m)

    created = []
    cond_map = {
        "neg_news_long": {"news_sentiment_max": -0.3, "dir": "long"},
        "pos_news_short": {"news_sentiment_min": 0.3, "dir": "short"},
        "high_vol_long": {"market_vol_max": 3.0, "dir": "long"},
        "high_vol_short": {"market_vol_max": 3.0, "dir": "short"},
    }
    desc_map = {
        "neg_news_long": "Avoid LONG {sym} when news sentiment < -0.3",
        "pos_news_short": "Avoid SHORT {sym} when news sentiment > 0.3",
        "high_vol_long": "Avoid LONG {sym} when volatility (ATR%) > 3%",
        "high_vol_short": "Avoid SHORT {sym} when volatility (ATR%) > 3%",
    }
    for k, group in by_pattern.items():
        if len(group) < min_mistakes:
            continue
        pat = json.loads(k)
        rule_type, symbol = pat[0], pat[1]
        existing = session.execute(
            select(MistakeRuleModel).where(
                MistakeRuleModel.rule_type == rule_type,
                MistakeRuleModel.symbol == symbol,
                MistakeRuleModel.is_active == True,
            )
        ).scalars().first()
        if existing:
            continue
        cond = cond_map.get(rule_type, {"news_sentiment_max": -0.3})
        desc = (desc_map.get(rule_type, "Avoid trade") + f" (learned from {len(group)} losses)").format(sym=symbol)
        rule = MistakeRuleModel(
            rule_type=rule_type,
            symbol=symbol,
            direction=cond.get("dir", "long"),
            condition_json=cond,
            description=desc,
            mistake_count=len(group),
            is_active=True,
        )
        session.add(rule)
        created.append({"rule_type": rule_type, "symbol": symbol, "mistake_count": len(group)})
    return created


def should_block_signal(
    session: Session,
    symbol: str,
    direction: str,
    news_sentiment: float | None = None,
    market_vol: float | None = None,
) -> tuple[bool, str]:
    """
    Check learned rules - return (block, reason) if we should avoid this trade.
    """
    from src.database import MistakeRuleModel

    rules = session.execute(
        select(MistakeRuleModel).where(
            MistakeRuleModel.is_active == True,
            (MistakeRuleModel.symbol == symbol) | (MistakeRuleModel.symbol.is_(None)),
        )
    ).scalars().all()
    for row in rules:
        r = row[0] if hasattr(row, "__getitem__") and len(row) > 0 else row
        cond = r.condition_json or {}
        if direction.lower() != (r.direction or "long"):
            continue
        if news_sentiment is not None:
            if cond.get("news_sentiment_max") is not None and news_sentiment < cond["news_sentiment_max"]:
                return True, f"Rule: {r.description}"
            if cond.get("news_sentiment_min") is not None and news_sentiment > cond["news_sentiment_min"]:
                return True, f"Rule: {r.description}"
        if market_vol is not None and cond.get("market_vol_max") is not None and market_vol > cond["market_vol_max"]:
            return True, f"Rule: {r.description}"
    return False, ""
