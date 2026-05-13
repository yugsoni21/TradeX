# Automated Trading System

A production-grade, deterministic automated trading system with data ingestion, signal generation, risk management, order execution, structured logging, and monitoring.

**Important:** LLMs are used ONLY for reporting/summarization. They never place trades. All trading decisions are deterministic and reproducible from data + config.

## Architecture

```
┌─────────────┐   ┌─────────────┐   ┌─────────────┐
│ DataProvider│──▶│  Strategy   │──▶│ RiskManager │
└─────────────┘   └─────────────┘   └──────┬──────┘
       │                    │               │
       ▼                    ▼               ▼
┌─────────────┐   ┌─────────────┐   ┌─────────────┐
│ EventBus    │◀──│ OrderManager│──▶│ExecutionBroker│
└─────────────┘   └─────────────┘   └─────────────┘
       │
       ▼
┌─────────────┐   ┌─────────────┐
│ Portfolio   │   │  Reporter   │
└─────────────┘   └─────────────┘
```

## Quick Start (No Broker Keys)

```bash
# 1. Clone and setup
cd automated_trading_system
python3 -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -e ".[dev]"

# 2. Copy env and run backtest (uses Yahoo Finance - free, no keys)
cp .env.example .env
make backtest

# 3. View report
make report
open output/report_*.html

# 4. Run paper trading (simulation mode)
make paper
```

## Docker Setup

```bash
# Start Postgres
docker compose up -d postgres

# Run backtest
docker compose run --rm app make backtest

# Run paper trading (scheduled)
docker compose --profile paper up app

# Run API for metrics
docker compose --profile api up api
# Metrics at http://localhost:8000/metrics
```

## Commands

| Command | Description |
|---------|-------------|
| `make backtest` | Run backtest with configs/backtest.yaml |
| `make paper` | Internal simulation – trades in dashboard only |
| `make paper-alpaca` | Real paper orders to Alpaca – trades in Alpaca dashboard |
| `make paper-ibkr` | Real paper orders to IBKR – trades in TWS (stocks) |
| `make live` | Run live trading (requires broker keys) |
| `make report` | Generate HTML report from latest run |
| `make kill` | Activate kill-switch (stops all trading) |
| `make kill-reset` | Deactivate kill-switch |
| `make test` | Run unit and integration tests |

## Configuration

- `configs/backtest.yaml` - Backtest parameters
- `configs/alpaca_paper.yaml` - Alpaca paper trading
- `configs/ibkr_paper.yaml` - IBKR paper/simulated
- `.env` - Secrets (API keys, DB URL) - **never commit**

## Brokers & Seeing Trades

See **TRADING_MODES.md** for details.

- **`make paper`** – Internal simulation. Dashboard shows positions; no orders in Alpaca/IBKR.
- **`make paper-alpaca`** – Sends orders to Alpaca paper. Trades show in Alpaca dashboard.
- **`make paper-ibkr`** – Sends stock orders to IBKR. TWS must be running (port 7497). Crypto is simulated.

## Risk Controls

- Max daily loss (% and absolute)
- Max position size per symbol
- Max total exposure
- Max concurrent positions
- Cooldown after consecutive losses
- Volatility spike guard
- Spread guard (max bps)
- Kill-switch: `make kill`, `TRADING_HALT=1`, or DB flag

## File Structure

```
automated_trading_system/
├── configs/           # YAML configs
├── src/               # Main package
│   ├── data/          # Data providers (Yahoo, Alpaca)
│   ├── brokers/       # Alpaca, IBKR, Simulation
│   ├── strategies/    # Momentum-MR, VWAP-EMA
│   └── ...
├── scripts/           # CLI scripts
├── tests/
├── Dockerfile
└── docker-compose.yml
```

## License

MIT
# TradeX
