"""Technical indicators for strategies - ATR, EMA, VWAP, RSI, MACD, Bollinger, regime."""

import numpy as np
import pandas as pd

from src.models import Candle, CandleWithIndicators


def compute_rsi(closes: np.ndarray, period: int = 14) -> np.ndarray:
    """RSI - momentum filter for overbought/oversold."""
    if len(closes) < period + 1:
        return np.full(len(closes), np.nan)
    out = np.full(len(closes), np.nan)
    deltas = np.diff(closes)
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)
    avg_gain = pd.Series(gains).rolling(period, min_periods=period).mean().values
    avg_loss = pd.Series(losses).rolling(period, min_periods=period).mean().values
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = np.where(avg_loss > 1e-12, avg_gain / np.maximum(avg_loss, 1e-12), 100)
    rsi = 100 - (100 / (1 + rs))
    out[period:] = rsi[period - 1 :]
    return out


def compute_macd(closes: np.ndarray, fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """MACD line, signal line, histogram."""
    if len(closes) < slow:
        n = len(closes)
        return np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    ema_f = compute_ema(closes, fast)
    ema_s = compute_ema(closes, slow)
    macd_line = ema_f - ema_s
    sig = np.full_like(macd_line, np.nan)
    if slow - 1 < len(macd_line) and not np.isnan(macd_line[slow - 1]):
        sig[slow - 1] = macd_line[slow - 1]
    for i in range(slow, len(macd_line)):
        if np.isnan(sig[i - 1]):
            sig[i] = macd_line[i]
        else:
            sig[i] = sig[i - 1] + 2 / (signal + 1) * (macd_line[i] - sig[i - 1])
    hist = macd_line - sig
    return macd_line, sig, hist


def compute_bollinger(closes: np.ndarray, period: int = 20, std_mult: float = 2.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bollinger Bands: middle, upper, lower."""
    mid = pd.Series(closes).rolling(period, min_periods=1).mean().values
    std = pd.Series(closes).rolling(period, min_periods=1).std().values
    std = np.where(np.isnan(std), 0, std)
    upper = mid + std_mult * std
    lower = mid - std_mult * std
    return mid, upper, lower


def compute_regime(closes: np.ndarray, atr: np.ndarray, period: int = 14) -> np.ndarray:
    """Trend strength 0-1: higher = stronger trend (for regime filter)."""
    out = np.zeros(len(closes))
    if len(closes) < period + 5:
        return out
    for i in range(period, len(closes)):
        window = closes[i - period : i + 1]
        std = np.nanstd(np.diff(window)) if len(window) > 1 else 0
        atr_val = atr[i] if i < len(atr) and atr[i] and closes[i] else std * closes[i] if closes[i] else 0
        if atr_val and closes[i]:
            out[i] = min(1.0, std * np.sqrt(period) / (atr_val / closes[i] * np.sqrt(period)) if atr_val else 0)
    return out


def compute_atr(candles: list[Candle], period: int = 14) -> list[float]:
    """Compute ATR for candles."""
    if len(candles) < period + 1:
        return [0.0] * len(candles)
    highs = np.array([c.high for c in candles])
    lows = np.array([c.low for c in candles])
    closes = np.array([c.close for c in candles])
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(
        np.abs(highs[1:] - closes[:-1]),
        np.abs(lows[1:] - closes[:-1]),
    ))
    atr = np.zeros(len(candles))
    atr[period] = np.mean(tr[:period])
    for i in range(period + 1, len(candles)):
        atr[i] = (atr[i - 1] * (period - 1) + tr[i - 1]) / period
    return atr.tolist()


def compute_ema(values: np.ndarray, period: int) -> np.ndarray:
    """Compute EMA."""
    if len(values) < period:
        return np.full(len(values), np.nan)
    multiplier = 2 / (period + 1)
    ema = np.full(len(values), np.nan)
    ema[period - 1] = np.mean(values[:period])
    for i in range(period, len(values)):
        ema[i] = (values[i] - ema[i - 1]) * multiplier + ema[i - 1]
    return ema


def compute_vwap(candles: list[Candle]) -> list[float]:
    """Compute VWAP for each candle (cumulative within day - simplified)."""
    result = []
    for i, c in enumerate(candles):
        if i == 0:
            typical = (c.high + c.low + c.close) / 3
            result.append(typical)
        else:
            typical = (c.high + c.low + c.close) / 3
            cum_tp_v = sum(
                ((ch.high + ch.low + ch.close) / 3) * ch.volume
                for ch in candles[: i + 1]
            )
            cum_v = sum(ch.volume for ch in candles[: i + 1])
            result.append(cum_tp_v / cum_v if cum_v > 0 else typical)
    return result


def add_indicators(
    candles: list[Candle],
    ema_fast: int = 9,
    ema_slow: int = 21,
    atr_period: int = 14,
    rsi_period: int = 14,
) -> list[CandleWithIndicators]:
    """Add indicators to candles."""
    if not candles:
        return []
    closes = np.array([c.close for c in candles])
    volumes = np.array([c.volume for c in candles])
    atr_vals = compute_atr(candles, atr_period)
    atr_arr = np.array([x or 0 for x in atr_vals])
    ema_f = compute_ema(closes, ema_fast)
    ema_s = compute_ema(closes, ema_slow)
    vwap_vals = compute_vwap(candles)
    vol_sma = pd.Series(volumes).rolling(20, min_periods=1).mean().values
    rsi = compute_rsi(closes, rsi_period)
    macd_line, macd_sig, macd_hist = compute_macd(closes)
    bb_mid, bb_upper, bb_lower = compute_bollinger(closes)

    result = []
    for i, c in enumerate(candles):
        extra = {}
        if not np.isnan(rsi[i]):
            extra["rsi"] = float(rsi[i])
        if not np.isnan(macd_hist[i]):
            extra["macd_hist"] = float(macd_hist[i])
        if not np.isnan(bb_upper[i]) and not np.isnan(bb_lower[i]):
            extra["bb_upper"] = float(bb_upper[i])
            extra["bb_lower"] = float(bb_lower[i])
        result.append(
            CandleWithIndicators(
                symbol=c.symbol,
                open=c.open,
                high=c.high,
                low=c.low,
                close=c.close,
                volume=c.volume,
                timestamp=c.timestamp,
                interval=c.interval,
                atr=atr_vals[i] if atr_vals[i] > 0 else None,
                ema_fast=float(ema_f[i]) if not np.isnan(ema_f[i]) else None,
                ema_slow=float(ema_s[i]) if not np.isnan(ema_s[i]) else None,
                vwap=vwap_vals[i] if vwap_vals[i] > 0 else None,
                volume_sma=float(vol_sma[i]) if vol_sma[i] > 0 else None,
                extra=extra,
            )
        )
    return result
