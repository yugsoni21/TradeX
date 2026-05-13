#!/usr/bin/env python3
"""Walk-forward backtest - train on in-sample, test on out-of-sample."""

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import AppConfig
from src.backtest import run_backtest
from src.logging_config import setup_logging


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("config", nargs="?", default="configs/backtest.yaml")
    parser.add_argument("--folds", type=int, default=3, help="Number of walk-forward folds")
    args = parser.parse_args()

    setup_logging(json_output=True)
    config = AppConfig.from_yaml(args.config)
    wf = config.walk_forward
    if not wf or not wf.enabled:
        print("Walk-forward disabled in config. Set walk_forward.enabled: true")
        sys.exit(1)

    start = datetime.fromisoformat(config.start_date or "2023-01-01")
    end = datetime.fromisoformat(config.end_date or "2024-01-01")
    total_days = (end - start).days
    test_days = wf.test_days
    train_days = wf.train_days
    step = test_days

    results = []
    for fold in range(args.folds):
        test_end = end - timedelta(days=fold * step)
        test_start = test_end - timedelta(days=test_days)
        train_end = test_start
        train_start = train_end - timedelta(days=train_days)
        if (test_end - test_start).days < test_days // 2:
            break
        config.start_date = train_start.isoformat()[:10]
        config.end_date = train_end.isoformat()[:10]
        r = run_backtest(config)
        if "error" in r:
            print(f"Fold {fold} train error: {r['error']}")
            continue
        config.start_date = test_start.isoformat()[:10]
        config.end_date = test_end.isoformat()[:10]
        r_test = run_backtest(config)
        if "error" in r_test:
            print(f"Fold {fold} test error: {r_test['error']}")
            continue
        m = r_test.get("metrics", {})
        results.append({
            "fold": fold,
            "test_start": config.start_date,
            "test_end": config.end_date,
            "return": m.get("total_return", 0),
            "trades": m.get("total_trades", 0),
            "win_rate": m.get("win_rate", 0),
        })
        print(f"Fold {fold}: return={m.get('total_return', 0):.2%} trades={m.get('total_trades', 0)} win_rate={m.get('win_rate', 0):.1%}")

    if results:
        avg_return = sum(x["return"] for x in results) / len(results)
        avg_wr = sum(x["win_rate"] for x in results) / len(results)
        print(json.dumps({"avg_return": avg_return, "avg_win_rate": avg_wr, "folds": results}, indent=2))
    sys.exit(0)


if __name__ == "__main__":
    main()
