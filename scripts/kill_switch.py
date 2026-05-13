#!/usr/bin/env python3
"""Kill switch CLI - activate or deactivate trading halt."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.kill_switch import activate, deactivate, is_halted


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--activate", action="store_true", help="Activate kill switch")
    parser.add_argument("--deactivate", action="store_true", help="Deactivate kill switch")
    parser.add_argument("--status", action="store_true", help="Check status")
    parser.add_argument("--reason", default="Manual activation", help="Reason for activation")
    args = parser.parse_args()

    if args.activate:
        activate(reason=args.reason)
        print("Kill switch ACTIVATED - trading halted")
    elif args.deactivate:
        deactivate()
        print("Kill switch DEACTIVATED - trading allowed")
    elif args.status:
        halted = is_halted()
        print("HALTED" if halted else "ACTIVE")
        sys.exit(1 if halted else 0)
    else:
        parser.print_help()
        sys.exit(0)


if __name__ == "__main__":
    main()
