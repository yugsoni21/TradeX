#!/usr/bin/env python3
"""Generate HTML report from latest backtest output."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.reporter import generate_html_report, save_report


def main() -> None:
    out_dir = Path("output")
    if not out_dir.exists():
        print("No output directory found. Run backtest first.")
        sys.exit(1)

    metrics_files = sorted(out_dir.glob("metrics_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not metrics_files:
        print("No metrics files found.")
        sys.exit(1)

    latest = metrics_files[0]
    run_id = latest.stem.replace("metrics_", "")
    metrics = json.loads(latest.read_text())

    trades_file = out_dir / f"trades_{run_id}.csv"
    trades = []
    if trades_file.exists():
        import csv
        with open(trades_file) as f:
            for row in csv.DictReader(f):
                trades.append(row)

    html = generate_html_report(metrics, trades, run_id)
    path = save_report(html, run_id)
    print(f"Report saved: {path}")


if __name__ == "__main__":
    main()
