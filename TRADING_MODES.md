# Trading Modes – How to See Trades

## Summary

| Command | What it does | Dashboard shows | Broker shows |
|---------|--------------|-----------------|--------------|
| `make paper` | Internal simulation | ✅ Positions, equity, trades | ❌ Nothing |
| `make paper-alpaca` | Real paper orders to Alpaca | ✅ From Alpaca API | ✅ Alpaca dashboard |
| `make paper-ibkr` | Real paper orders to IBKR (stocks) + sim (crypto) | ✅ From IBKR + paper state | ✅ IBKR Station (stocks) |
| `make live` | Real money via Alpaca | ✅ From Alpaca | ✅ Alpaca |

## For simulation (no broker)

```bash
make paper
make dashboard
```

- Trades are simulated; no orders sent to any broker.
- Dashboard reads from `output/paper_state.json` and `output/tick_summary.json`.
- Equity graph and positions update each tick.

## For Alpaca paper (orders visible in Alpaca)

```bash
# .env: ALPACA_API_KEY, ALPACA_SECRET_KEY, ALPACA_BASE_URL
# ALPACA_BASE_URL=https://paper-api.alpaca.markets

make paper-alpaca
make dashboard
```

- Orders are sent to Alpaca paper.
- Positions and equity come from Alpaca API.
- Trades appear in the Alpaca paper dashboard.

## For IBKR paper (orders visible in TWS)

```bash
# .env: BROKER=ibkr, IBKR_HOST, IBKR_PORT=7497
# Start TWS or IB Gateway in paper mode (port 7497)

make paper-ibkr
make dashboard
```

- Stock orders go to IBKR paper.
- Crypto is simulated (IBKR doesn’t support spot crypto).
- Stocks show in IBKR Station; crypto in the app dashboard.

## Troubleshooting

- **Equity moves but no positions**  
  Dashboard may be using broker data instead of paper state. Ensure:
  1. `make paper` (or `make paper-hf`) is running.
  2. `make dashboard` is running.
  3. Paper runner has run at least one tick in the last 5 minutes.

- **No orders in Alpaca/IBKR**  
  Use `make paper-alpaca` or `make paper-ibkr` so orders are sent to the broker.  
  `make paper` only simulates locally and does not contact Alpaca or IBKR.
