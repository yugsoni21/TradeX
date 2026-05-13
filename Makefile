.PHONY: install test lint format backtest paper live report kill clean dashboard

install:
	pip install -e ".[dev]"

test:
	pytest tests/ -v --tb=short

dashboard:
	./venv/bin/python -m uvicorn src.api:app --host 0.0.0.0 --port 8000

lint:
	ruff check src tests

format:
	ruff format src tests
	black src tests

backtest:
	python scripts/run_backtest.py configs/backtest.yaml

walkforward:
	python scripts/run_walkforward.py configs/backtest.yaml

paper:
	./venv/bin/python scripts/run_paper.py configs/alpaca_paper.yaml

paper-sim:
	./venv/bin/python scripts/run_paper.py configs/paper_sim.yaml --ensure-active

paper-sim-once:
	./venv/bin/python scripts/run_paper.py configs/paper_sim.yaml --ensure-active --once

paper-sim-small:
	./venv/bin/python scripts/run_paper.py configs/paper_sim_small.yaml --ensure-active

paper-sim-small-once:
	./venv/bin/python scripts/run_paper.py configs/paper_sim_small.yaml --ensure-active --once

paper-hf:
	./venv/bin/python scripts/run_paper.py configs/paper_high_freq.yaml

paper-alpaca:
	./venv/bin/python scripts/run_paper.py configs/paper_alpaca.yaml

paper-ibkr:
	./venv/bin/python scripts/run_paper.py configs/ibkr_paper.yaml

paper-ibkr-small:
	./venv/bin/python scripts/run_paper.py configs/ibkr_paper_small.yaml --ensure-active

paper-ibkr-small-once:
	./venv/bin/python scripts/run_paper.py configs/ibkr_paper_small.yaml --ensure-active --once

paper-ibkr-hf:
	./venv/bin/python scripts/run_paper.py configs/ibkr_paper_high_freq.yaml

check:
	python scripts/check_ready.py

verify:
	python scripts/kill_switch.py --deactivate 2>/dev/null || true
	python scripts/verify_trading.py

live:
	python scripts/run_live.py configs/alpaca_paper.yaml

report:
	python scripts/generate_report.py

kill:
	python scripts/kill_switch.py --activate

kill-reset:
	python scripts/kill_switch.py --deactivate

paper-multi:
	python scripts/run_paper.py configs/paper_multi_market.yaml --ensure-active

paper-multi-once:
	python scripts/run_paper.py configs/paper_multi_market.yaml --ensure-active --once

reset-paper:
	rm -f output/paper_state.json output/crypto_paper_state.json output/equity_history.jsonl output/tick_summary.json output/heartbeat.json
	@echo "Paper state reset - next run starts fresh"

clean:
	rm -rf .ruff_cache __pycache__ src/__pycache__ tests/__pycache__
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
