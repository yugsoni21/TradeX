"""Simple price predictions from momentum and support/resistance."""

from datetime import datetime, timedelta
from typing import Any

# Symbols to predict - commodities first, then key stocks
DEFAULT_SYMBOLS = ["SLV", "GLD", "USO", "DBA", "SPY", "QQQ", "AAPL", "NVDA", "TSLA"]
SILVER_SYMBOLS = ["SLV", "AGQ", "ZSL", "SIVR"]


def _fetch_history(symbol: str, days: int = 20) -> list[dict[str, Any]]:
    """Fetch daily candles via Yahoo."""
    try:
        from src.data.yahoo import YahooDataProvider
        from src.data.symbols import to_yahoo_ticker
        provider = YahooDataProvider()
        end = datetime.utcnow()
        start = end - timedelta(days=days)
        candles = provider.get_candles(symbol, start, end, "1D")
        return [
            {"o": c.open, "h": c.high, "l": c.low, "c": c.close, "v": c.volume}
            for c in candles
        ]
    except Exception:
        return []


def predict_symbol(symbol: str, candles: list[dict] | None = None) -> dict[str, Any]:
    """
    Simple prediction: momentum + support/resistance.
    Returns direction (bullish/bearish), target, support, resistance, confidence.
    """
    if not candles:
        candles = _fetch_history(symbol)
    if not candles or len(candles) < 3:
        return {
            "symbol": symbol,
            "price": 0,
            "direction": "neutral",
            "target_approx": 0,
            "support_approx": 0,
            "resistance_approx": 0,
            "momentum_5d_pct": 0,
            "note": "Insufficient data",
        }
    closes = [c["c"] for c in candles]
    highs = [c["h"] for c in candles]
    lows = [c["l"] for c in candles]
    price = closes[-1]
    recent_high = max(highs[-10:]) if len(highs) >= 5 else max(highs)
    recent_low = min(lows[-10:]) if len(lows) >= 5 else min(lows)
    momentum_5 = (closes[-1] - closes[-6]) / closes[-6] * 100 if len(closes) >= 6 else 0
    momentum_3 = (closes[-1] - closes[-4]) / closes[-4] * 100 if len(closes) >= 4 else 0

    if momentum_5 > 1.0:
        direction = "bullish"
        target = recent_high * 1.015
        support = recent_low
        resistance = recent_high * 1.03
        confidence = min(70 + momentum_5, 85)
    elif momentum_5 < -1.0:
        direction = "bearish"
        target = recent_low * 0.985
        support = recent_low * 0.97
        resistance = recent_high
        confidence = min(70 + abs(momentum_5), 85)
    else:
        direction = "neutral"
        target = price
        support = recent_low
        resistance = recent_high
        confidence = 50

    return {
        "symbol": symbol,
        "price": round(price, 2),
        "direction": direction,
        "target_approx": round(target, 2),
        "support_approx": round(support, 2),
        "resistance_approx": round(resistance, 2),
        "momentum_5d_pct": round(momentum_5, 2),
        "momentum_3d_pct": round(momentum_3, 2),
        "confidence": round(confidence, 0),
        "note": f"Target ~${target:.2f}; support ${support:.2f}; resistance ${resistance:.2f}",
    }


def get_predictions(symbols: list[str] | None = None) -> dict[str, Any]:
    """Get predictions for symbols. Always includes silver (SLV) prominently."""
    syms = symbols or DEFAULT_SYMBOLS
    if "SLV" not in syms:
        syms = ["SLV"] + [s for s in syms if s != "SLV"]
    predictions = []
    silver_pred = None
    for s in syms[:15]:
        p = predict_symbol(s)
        predictions.append(p)
        if s == "SLV":
            silver_pred = p
    return {
        "predictions": predictions,
        "silver_daily": silver_pred or next((p for p in predictions if p["symbol"] == "SLV"), None),
        "generated_at": datetime.utcnow().isoformat() + "Z",
    }
