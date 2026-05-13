#!/usr/bin/env python3
"""Run backtest from config."""

import argparse
import json
import sys
from pathlib import Path

# Add project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import AppConfig
from src.backtest import run_backtest
from src.logging_config import setup_logging
from src.reporter import generate_html_report, save_report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("config", nargs="?", default="configs/backtest.yaml", help="Config YAML path")
    parser.add_argument("--no-html", action="store_true", help="Skip HTML report")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    setup_logging(level="DEBUG" if args.verbose else "INFO", json_output=True)

    config = AppConfig.from_yaml(args.config)
    result = run_backtest(config)

    if "error" in result:
        print(json.dumps(result, indent=2))
        sys.exit(1)

    run_id = result.get("run_id", "unknown")
    metrics = result.get("metrics", {})
    trades = result.get("trades", [])

    print(json.dumps(metrics, indent=2))

    if not args.no_html:
        html = generate_html_report(metrics, trades, run_id)
        path = save_report(html, run_id)
        print(f"Report saved: {path}")

    sys.exit(0)


if __name__ == "__main__":
    main()
