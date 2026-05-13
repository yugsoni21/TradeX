#!/usr/bin/env python3
"""Pre-flight check before overnight run."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

def main():
    issues = []
    from src.config import EnvSettings
    env = EnvSettings()

    if getattr(env, "trading_halt", 0) == 1:
        issues.append("Kill switch is ACTIVE - run: python scripts/kill_switch.py --deactivate")

    polygon = getattr(env, "polygon_api_key", "") or ""
    if not polygon:
        issues.append("POLYGON_API_KEY not set - will use Yahoo fallback (delayed data)")

    newsapi = getattr(env, "newsapi_key", "") or ""
    if not newsapi:
        issues.append("NEWSAPI_KEY not set - news sentiment will be limited")

    out = Path("output")
    out.mkdir(exist_ok=True)
    if not (out / "paper_state.json").exists():
        print("First run - paper_state will be created")

    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        et = ZoneInfo("America/New_York")
        now_et = datetime.now(et)
        h = now_et.hour + now_et.minute / 60
        if h >= 16 or h < 4:
            issues.append("US market is CLOSED (4am-4pm ET). Fewer signals expected until market opens.")
    except Exception:
        pass

    if issues:
        print("WARNINGS:")
        for i in issues:
            print("  -", i)
    else:
        print("All checks OK")

    print("\nTo run overnight: make paper   (keep terminal open)")
    print("Dashboard: make dashboard -> http://localhost:8000/dashboard")
    return 0 if not any("kill" in i.lower() for i in issues) else 1

if __name__ == "__main__":
    sys.exit(main())
