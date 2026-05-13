#!/usr/bin/env python3
"""Verify trading is working - run one tick and check for activity."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.kill_switch import is_halted
from src.paper_runner import run_paper_tick
from src.config import AppConfig

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"


def main() -> int:
    print("=== Trading Verification ===\n")

    if is_halted():
        print("FAIL: Kill switch is HALTED - no trades will run")
        print("  Run: python scripts/kill_switch.py --deactivate")
        return 1
    print("OK: Kill switch ACTIVE (trading allowed)\n")

    config = AppConfig.from_yaml("configs/paper_sim.yaml")
    use_broker = getattr(config, "use_broker_api", False)
    print(f"Config: paper_sim.yaml | mode={'broker' if use_broker else 'simulation'}\n")

    print("Running one tick...")
    run_paper_tick(config)
    print("Tick complete.\n")

    tick_file = OUTPUT_DIR / "tick_summary.json"
    state_file = OUTPUT_DIR / "paper_state.json"
    if not tick_file.exists():
        print("FAIL: No tick_summary.json - tick may have failed")
        return 1

    tick = json.loads(tick_file.read_text())
    orders = [a for a in tick.get("activity", []) if a.get("type") == "order"]
    blocked = [a for a in tick.get("activity", []) if a.get("type") == "blocked"]
    signals = tick.get("signals_count", 0)
    equity = tick.get("equity", 0)

    print(f"Signals: {signals} | Orders: {len(orders)} | Blocked: {len(blocked)}")
    print(f"Equity: ${equity:,.2f}\n")

    if state_file.exists():
        state = json.loads(state_file.read_text())
        trades = state.get("trades_count", 0)
        positions = len(state.get("positions", []))
        print(f"Paper state: {trades} total trades | {positions} positions\n")

    if orders:
        print("PASS: Trades placed this tick:")
        for o in orders[:10]:
            print(f"  {o.get('side', '?')} {o.get('symbol', '?')} qty={o.get('qty', 0)}")
        if len(orders) > 10:
            print(f"  ... and {len(orders) - 10} more")
        return 0

    if blocked:
        print("WARN: Signals generated but all blocked. Reasons:")
        reasons = {}
        for b in blocked:
            r = b.get("reason", "unknown")
            reasons[r] = reasons.get(r, 0) + 1
        for r, c in reasons.items():
            print(f"  - {r}: {c}")
        if signals == 0:
            print("\nNo signals - market may be closed or no momentum detected")
        return 1

    print("INFO: No signals this tick (market conditions)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
