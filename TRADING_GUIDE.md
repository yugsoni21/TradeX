# Trading System – Quick Start

## Small capital ($200) – recommended

```bash
# 1. Reset to start fresh with $200 (delete old state)
rm -f output/paper_state.json output/crypto_paper_state.json output/equity_history.jsonl

# 2. Run small-cap simulation (5 min interval, 5 positions max, learns from mistakes)
make paper-sim-small
```

- **$200 starting capital** – trades with fractional shares
- **5 positions max** – focused, lower risk
- **Stricter signals** – fewer but higher-quality trades
- **Cooldown after 2 losses** – reduces revenge trading
- **Learning** – blocks patterns that led to past losses
- **Adaptive strategy** – regime-aware, news-weighted, confluence filters
- **Blocked symbols** – ANSS, SQ excluded (bad data)

## Full simulation ($100k)

```bash
make kill-reset
make paper-sim
```

## Verify it’s working

```bash
make verify
```

Runs one tick and reports:
- Kill switch status
- How many orders were placed
- Equity and positions

## Dashboard

```bash
make dashboard
```

Then open http://localhost:8000. The dashboard shows positions and activity from simulation when `output/paper_state.json` exists (up to 24 hours).

## If you see no trades

1. **Kill switch** – Check with `python scripts/kill_switch.py --status`. If it prints `HALTED`, run:
   ```bash
   make kill-reset
   ```

2. **Config** – Use `make paper-sim` (not `make paper`) for maximum trading. The default `make paper` uses stricter risk settings.

3. **Max positions** – With 30 positions full, new buy signals are blocked until you close some positions. This is expected.

4. **Data** – Yahoo/15m data can be delayed. Some symbols (e.g. SQ, ANSS) may fail; the rest still trade.

## Modes

| Command        | Config         | Mode      | Where trades go          |
|----------------|----------------|-----------|---------------------------|
| `make paper-sim` | paper_sim.yaml | Simulation | `output/paper_state.json` |
| `make paper`   | alpaca_paper.yaml | Simulation | Same ( stricter risk )    |
| `make paper-alpaca` | paper_alpaca.yaml | Alpaca paper | Real Alpaca paper orders |
| `make paper-ibkr` | ibkr_paper.yaml | IBKR + sim crypto | IBKR stocks, sim crypto |

## Output files

- `output/paper_state.json` – Positions and cash
- `output/tick_summary.json` – Last tick activity (orders, blocked signals)
- `output/equity_history.jsonl` – Equity over time
