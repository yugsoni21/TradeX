#!/usr/bin/env python3
"""Run live trading. Requires broker keys and TRADING_HALT=0."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import EnvSettings
from src.kill_switch import is_halted
from src.logging_config import setup_logging


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("config", nargs="?", default="configs/alpaca_paper.yaml")
    args = parser.parse_args()

    setup_logging(json_output=True)

    if is_halted():
        import logging
        logging.getLogger("run_live").warning("Trading halted - kill switch active")
        sys.exit(1)

    env = EnvSettings()
    if not env.alpaca_api_key and "alpaca" in args.config:
        import logging
        logging.getLogger("run_live").error("ALPACA_API_KEY required for live")
        sys.exit(1)

    # Reuse paper runner but with live broker
    from scripts.run_paper import tick
    from src.config import AppConfig
    config = AppConfig.from_yaml(args.config)
    config.mode = "live"
    import os
    os.environ["TRADING_MODE"] = "live"
    tick(args.config)


if __name__ == "__main__":
    main()
