"""Kill switch - halt all trading via CLI, env, or DB."""

import os
from pathlib import Path

from src.config import EnvSettings
from src.database import KillSwitchModel, get_engine, get_session_factory, init_db


def is_halted(database_url: str | None = None) -> bool:
    """Check if trading is halted."""
    # 1. Environment
    if os.getenv("TRADING_HALT", "0") == "1":
        return True
    env = EnvSettings()
    if env.trading_halt == 1:
        return True
    # 2. Database
    try:
        engine = get_engine(database_url or env.database_url)
        init_db(engine=engine)
        from sqlalchemy import select
        from sqlalchemy.orm import Session
        with Session(engine) as session:
            row = session.execute(
                select(KillSwitchModel).order_by(KillSwitchModel.id.desc()).limit(1)
            ).scalars().first()
            if row and row.is_active:
                return True
    except Exception:
        pass
    return False


def activate(reason: str = "Manual activation", database_url: str | None = None) -> None:
    """Activate kill switch."""
    from datetime import datetime
    from sqlalchemy import select, update
    from sqlalchemy.orm import Session
    env = EnvSettings()
    url = database_url or env.database_url
    engine = get_engine(url)
    init_db(engine=engine)
    with Session(engine) as session:
        session.execute(update(KillSwitchModel).where(KillSwitchModel.is_active == True).values(is_active=False))
        session.add(KillSwitchModel(is_active=True, activated_at=datetime.utcnow(), reason=reason))
        session.commit()


def deactivate(database_url: str | None = None) -> None:
    """Deactivate kill switch."""
    from sqlalchemy import update
    from sqlalchemy.orm import Session
    env = EnvSettings()
    url = database_url or env.database_url
    engine = get_engine(url)
    init_db(engine=engine)
    with Session(engine) as session:
        session.execute(update(KillSwitchModel).where(KillSwitchModel.is_active == True).values(is_active=False))
        session.commit()
