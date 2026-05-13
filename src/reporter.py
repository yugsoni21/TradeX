"""Report generation - HTML report and optional LLM summarization (sandboxed)."""

from pathlib import Path
from typing import Any


def generate_html_report(metrics: dict[str, Any], trades: list[dict], run_id: str) -> str:
    """Generate HTML report. LLM NEVER places trades - only summarization."""
    html = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Trading Report - {run_id}</title>
    <style>
        body {{ font-family: system-ui; max-width: 900px; margin: 2em auto; padding: 0 1em; }}
        table {{ border-collapse: collapse; width: 100%; }}
        th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
        th {{ background: #f5f5f5; }}
        .metrics {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 1em; margin: 1em 0; }}
        .metric {{ background: #f9f9f9; padding: 1em; border-radius: 6px; }}
        .metric .value {{ font-size: 1.5em; font-weight: bold; }}
        .positive {{ color: green; }} .negative {{ color: red; }}
    </style>
</head>
<body>
    <h1>Trading Report</h1>
    <p>Run ID: <code>{run_id}</code></p>
    <h2>Metrics</h2>
    <div class="metrics">
        <div class="metric">
            <div class="label">Total Return</div>
            <div class="value {'positive' if metrics.get('total_return', 0) >= 0 else 'negative'}">
                {metrics.get('total_return', 0) * 100:.2f}%
            </div>
        </div>
        <div class="metric">
            <div class="label">CAGR</div>
            <div class="value {'positive' if metrics.get('cagr', 0) >= 0 else 'negative'}">
                {metrics.get('cagr', 0) * 100:.2f}%
            </div>
        </div>
        <div class="metric">
            <div class="label">Win Rate</div>
            <div class="value">{metrics.get('win_rate', 0) * 100:.1f}%</div>
        </div>
        <div class="metric">
            <div class="label">Profit Factor</div>
            <div class="value">{metrics.get('profit_factor', 0):.2f}</div>
        </div>
        <div class="metric">
            <div class="label">Total Trades</div>
            <div class="value">{metrics.get('total_trades', 0)}</div>
        </div>
        <div class="metric">
            <div class="label">Final Equity</div>
            <div class="value">${metrics.get('final_equity', 0):,.2f}</div>
        </div>
    </div>
    <h2>Trades</h2>
    <table>
        <tr><th>Timestamp</th><th>Symbol</th><th>Side</th><th>Qty</th><th>Price</th><th>Commission</th></tr>
"""
    for t in trades[:500]:  # Limit rows
        html += f"        <tr><td>{t.get('timestamp','')}</td><td>{t.get('symbol','')}</td><td>{t.get('side','')}</td><td>{t.get('quantity',0)}</td><td>{t.get('price',0):.2f}</td><td>{t.get('commission',0):.4f}</td></tr>\n"
    if len(trades) > 500:
        html += f"        <tr><td colspan='6'>... and {len(trades) - 500} more</td></tr>\n"
    html += """
    </table>
</body>
</html>
"""
    return html


def save_report(html: str, run_id: str) -> Path:
    """Save HTML report to file."""
    out = Path("output") / f"report_{run_id}.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
