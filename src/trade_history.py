"""Trade history - closed trades for P&L and learning."""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session


def get_recent_trades(session: Session, hours: int = 168) -> list[Any]:
    """Get closed trades from last N hours."""
    from src.database import ClosedTradeModel
    since = datetime.utcnow() - timedelta(hours=hours)
    rows = session.execute(
        select(ClosedTradeModel).where(ClosedTradeModel.closed_at >= since).order_by(ClosedTradeModel.closed_at.desc())
    ).scalars().all()
    return [r[0] for r in rows] if rows else []
