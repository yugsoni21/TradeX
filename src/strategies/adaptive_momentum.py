"""Adaptive momentum strategy - regime-aware, news-weighted, high-confluence.
Designed for profitability: only trades when multiple factors align."""

from datetime import datetime

from src.data.symbols import is_crypto
from src.models import CandleWithIndicators, Position, Signal, SignalDirection
from src.strategies.base import BaseStrategy


class AdaptiveMomentumStrategy(BaseStrategy):
    """Regime-aware momentum: adapts to vol, uses news sentiment, requires confluence."""

    @property
    def name(self) -> str:
        return "adaptive_momentum"

    def generate_signals(
        self,
        candles: dict[str, list[CandleWithIndicators]],
        positions: dict[str, Position],
        timestamp: datetime,
        *,
        news_sentiment: dict[str, float] | None = None,
        **kwargs: object,
    ) -> list[Signal]:
        """Generate signals with dynamic thresholds and news weighting."""
        news_sentiment = news_sentiment or {}
        lookback_short = self.params.get("lookback_short", 4)
        lookback_long = self.params.get("lookback_long", 12)
        mom_base = self.params.get("momentum_threshold", 0.01)
        mom_crypto = self.params.get("momentum_threshold_crypto", 0.006)
        rsi_overbought = self.params.get("rsi_overbought", 72)
        rsi_oversold = self.params.get("rsi_oversold", 28)
        min_bars = max(lookback_long, 14) + 2

        vol_regime = self._compute_vol_regime(candles)
        thresh_mult = 1.0 + (vol_regime * 0.5)
        mom_thresh = mom_base * thresh_mult
        mom_thresh_crypto = mom_crypto * thresh_mult

        signals = []
        for symbol, sym_candles in candles.items():
            thresh = mom_thresh_crypto if is_crypto(symbol) else mom_thresh
            if len(sym_candles) < min_bars:
                continue
            c = sym_candles[-1]
            closes = [x.close for x in sym_candles if x.close]
            if len(closes) < lookback_long + 1:
                continue

            ret_short = (closes[-1] - closes[-lookback_short - 1]) / closes[-lookback_short - 1] if closes[-lookback_short - 1] else 0
            ret_long = (closes[-1] - closes[-lookback_long - 1]) / closes[-lookback_long - 1] if closes[-lookback_long - 1] else 0

            rsi = c.extra.get("rsi") if c.extra else None
            rsi_ok_long = rsi is None or rsi < rsi_overbought
            rsi_ok_short = rsi is None or rsi > rsi_oversold

            sent = news_sentiment.get(symbol, 0) or 0

            volume_confirm = True
            vol_sma = getattr(c, "volume_sma", None)
            if vol_sma and vol_sma > 0 and c.volume:
                volume_confirm = c.volume >= vol_sma * 0.8

            if not volume_confirm:
                continue

            if ret_short > thresh and ret_long > thresh * 0.6 and rsi_ok_long:
                if sent < -0.25:
                    continue
                strength = min(1.0, ret_short / max(thresh, 0.005))
                strength *= 1.0 + (sent * 0.3)
                strength = max(0.5, min(1.0, strength))
                signals.append(
                    Signal(
                        symbol=symbol,
                        direction=SignalDirection.LONG,
                        strength=strength,
                        timestamp=timestamp,
                        strategy_name=self.name,
                        metadata={"ret_short": ret_short, "ret_long": ret_long, "sentiment": sent},
                    )
                )
            elif ret_short < -thresh and ret_long < -thresh * 0.6 and rsi_ok_short:
                if sent > 0.25:
                    continue
                strength = min(1.0, abs(ret_short) / max(thresh, 0.005))
                strength *= 1.0 - (sent * 0.3)
                strength = max(0.5, min(1.0, strength))
                signals.append(
                    Signal(
                        symbol=symbol,
                        direction=SignalDirection.SHORT,
                        strength=strength,
                        timestamp=timestamp,
                        strategy_name=self.name,
                        metadata={"ret_short": ret_short, "ret_long": ret_long, "sentiment": sent},
                    )
                )
            elif positions.get(symbol) and positions[symbol].quantity != 0:
                mean_recent = sum(closes[-lookback_long:]) / lookback_long if closes else 0
                deviation = (closes[-1] - mean_recent) / mean_recent if mean_recent else 0
                close_thresh = self.params.get("close_threshold", 0.004)
                take_profit = self.params.get("take_profit_pct", 0.02)
                pos = positions[symbol]
                entry = pos.avg_entry_price
                if entry and entry > 0:
                    pnl_pct = (closes[-1] - entry) / entry if pos.quantity > 0 else (entry - closes[-1]) / entry
                    if pnl_pct >= take_profit or abs(deviation) < close_thresh:
                        signals.append(
                            Signal(
                                symbol=symbol,
                                direction=SignalDirection.FLAT,
                                strength=1.0,
                                timestamp=timestamp,
                                strategy_name=self.name,
                                metadata={"deviation": deviation, "pnl_pct": pnl_pct},
                            )
                        )
        return signals

    def _compute_vol_regime(self, candles: dict[str, list[CandleWithIndicators]]) -> float:
        """0 = calm, 1 = elevated vol. Used to raise momentum threshold."""
        atr_pcts = []
        for sym_candles in candles.values():
            if len(sym_candles) < 2:
                continue
            c = sym_candles[-1]
            if c.atr and c.close and c.close > 0:
                atr_pcts.append(c.atr / c.close * 100)
        if not atr_pcts:
            return 0.0
        avg_atr = sum(atr_pcts) / len(atr_pcts)
        if avg_atr < 1.5:
            return 0.0
        if avg_atr > 4.0:
            return 1.0
        return min(1.0, (avg_atr - 1.5) / 2.5)
