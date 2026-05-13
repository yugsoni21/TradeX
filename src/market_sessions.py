"""Market session utilities - when each exchange is open for trading."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

# Exchange -> (timezone, regular_open, regular_close, pre_start, post_end)
# Times in exchange local timezone
SESSIONS = {
    "US": {
        "tz": "America/New_York",
        "open": time(9, 30),
        "close": time(16, 0),
        "pre_start": time(4, 0),
        "post_end": time(20, 0),
    },
    "TSX": {
        "tz": "America/Toronto",
        "open": time(9, 30),
        "close": time(16, 0),
        "pre_start": time(7, 0),
        "post_end": time(17, 30),
    },
    "LSE": {
        "tz": "Europe/London",
        "open": time(8, 0),
        "close": time(16, 30),
        "pre_start": time(7, 0),
        "post_end": time(16, 35),
    },
    "TSE": {
        "tz": "Asia/Tokyo",
        "open": time(9, 0),
        "close": time(15, 0),
        "pre_start": time(8, 0),
        "post_end": time(15, 30),
    },
    "CRYPTO": {
        "tz": "UTC",
        "open": time(0, 0),
        "close": time(23, 59),
        "pre_start": time(0, 0),
        "post_end": time(23, 59),
    },
    "FX": {
        "tz": "America/New_York",
        "open": time(0, 0),
        "close": time(23, 59),
        "pre_start": time(0, 0),
        "post_end": time(23, 59),
    },
}


def is_market_open(
    exchange: str,
    dt: datetime | None = None,
    include_pre: bool = True,
    include_post: bool = True,
) -> bool:
    """True if exchange is open (or in pre/post) at dt (default: now UTC)."""
    if exchange.upper() == "CRYPTO":
        return True
    if exchange.upper() == "FX":
        tz = ZoneInfo("America/New_York")
        now = (dt or datetime.now(ZoneInfo("UTC"))).astimezone(tz)
        if now.weekday() == 5:  # Saturday
            return False
        if now.weekday() == 6:  # Sunday before 5pm
            return now.hour >= 17
        if now.weekday() == 4 and now.hour >= 17:  # Friday after 5pm
            return False
        return True
    cfg = SESSIONS.get(exchange.upper())
    if not cfg:
        return False
    tz = ZoneInfo(cfg["tz"])
    now = (dt or datetime.now(ZoneInfo("UTC"))).astimezone(tz).time()
    open_t = cfg["open"]
    close_t = cfg["close"]
    if open_t <= now <= close_t:
        return True
    if include_pre and cfg["pre_start"] <= now < open_t:
        return True
    if include_post and close_t < now <= cfg["post_end"]:
        return True
    return False


def open_markets(include_pre: bool = True, include_post: bool = True) -> list[str]:
    """List of exchanges currently open (or in pre/post)."""
    return [
        ex for ex in SESSIONS
        if is_market_open(ex, include_pre=include_pre, include_post=include_post)
    ]


def next_session(exchange: str) -> tuple[str, datetime] | None:
    """Next (session_name, datetime) for exchange. Session: pre, regular, post."""
    cfg = SESSIONS.get(exchange.upper())
    if not cfg or exchange.upper() == "CRYPTO":
        return None
    tz = ZoneInfo(cfg["tz"])
    now = datetime.now(ZoneInfo("UTC")).astimezone(tz)
    today = now.date()

    pre_start = datetime.combine(today, cfg["pre_start"], tzinfo=tz)
    open_t = datetime.combine(today, cfg["open"], tzinfo=tz)
    close_t = datetime.combine(today, cfg["close"], tzinfo=tz)
    post_end = datetime.combine(today, cfg["post_end"], tzinfo=tz)

    if now < pre_start:
        return ("pre", pre_start)
    if now < open_t:
        return ("regular", open_t)
    if now < close_t:
        return ("post", close_t)
    if now < post_end:
        return ("post", post_end)
    return ("pre", pre_start + timedelta(days=1))
