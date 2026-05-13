#!/bin/bash
# One-command: deactivate kill switch, run one tick, show result
cd "$(dirname "$0")/.."
echo "=== Deactivating kill switch ==="
python scripts/kill_switch.py --deactivate
echo ""
echo "=== Running one tick (paper_sim) ==="
python scripts/run_paper.py configs/paper_sim.yaml --once 2>&1 | tail -5
echo ""
echo "=== Tick summary ==="
cat output/tick_summary.json 2>/dev/null | python -m json.tool 2>/dev/null || cat output/tick_summary.json
echo ""
echo "=== Positions count ==="
grep -c '"symbol"' output/paper_state.json 2>/dev/null || echo "0"
