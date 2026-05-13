#!/usr/bin/env python3
"""Run paper trading (simulated fills)."""

import argparse
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.interval import IntervalTrigger

from src.config import AppConfig, EnvSettings
from src.logging_config import setup_logging
from src.kill_switch import is_halted


def tick(config: AppConfig) -> None:
    """Single tick - fetch data, generate signals, simulate fills."""
    from src.paper_runner import run_paper_tick
    import gc
    import logging
    try:
        if is_halted():
            logging.getLogger(__name__).warning("Trading HALTED - run: python scripts/kill_switch.py --deactivate")
            return
        run_paper_tick(config)
    except Exception as e:
        logging.getLogger(__name__).exception("Paper tick failed: %s", e)
    finally:
        gc.collect()


def _startup_banner(config_path: str) -> None:
    """Print startup info: config, kill switch, mode."""
    import logging
    log = logging.getLogger(__name__)
    try:
        config = AppConfig.from_yaml(config_path)
        broker_name = getattr(config, "broker", "") or ""
        use_broker = getattr(config, "use_broker_api", False)
        mode = "broker (IBKR)" if broker_name == "ibkr" else ("broker (Alpaca)" if (broker_name == "alpaca" and use_broker) else "simulation")
        halted = is_halted()
        status = "HALTED - no trades" if halted else "ACTIVE - trading allowed"
        log.info("Paper runner: config=%s | mode=%s | kill_switch=%s", config_path, mode, status)
        if broker_name == "ibkr":
            log.info("IBKR: Ensure TWS has Read-Only API DISABLED (Edit > Global Configuration > API > Settings)")
        if halted:
            log.warning("Run 'python scripts/kill_switch.py --deactivate' to allow trading")
    except Exception:
        pass


def main() -> None:
    from src.kill_switch import deactivate
    parser = argparse.ArgumentParser()
    parser.add_argument("config", nargs="?", default="configs/alpaca_paper.yaml")
    parser.add_argument("--once", action="store_true", help="Run single tick then exit")
    parser.add_argument("--ensure-active", action="store_true", help="Deactivate kill switch before starting")
    args = parser.parse_args()

    setup_logging(json_output=True)

    if args.ensure_active:
        deactivate()

    _startup_banner(args.config)

    if args.once:
        config = AppConfig.from_yaml(args.config)
        tick(config)
        return

    config = AppConfig.from_yaml(args.config)
    tz = config.schedule.timezone if config.schedule else "America/Toronto"
    scheduler = BlockingScheduler(timezone=tz)
    interval = config.schedule.interval_minutes if config.schedule else 1
    scheduler.add_job(tick, IntervalTrigger(minutes=interval), args=[config], id="paper_tick")

    def shutdown(sig, frame):
        scheduler.shutdown(wait=False)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    scheduler.start()


if __name__ == "__main__":
    main()
