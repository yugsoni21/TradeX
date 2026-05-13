"""Momentum + Mean Reversion hybrid strategy."""

from datetime import datetime

from src.indicators import add_indicators
from src.models import Candle, CandleWithIndicators, Position, Signal, SignalDirection
from src.strategies.base import BaseStrategy


class MomentumMeanReversionStrategy(BaseStrategy):
    """Hybrid strategy: momentum for trend, mean reversion for pullbacks."""

    @property
    def name(self) -> str:
        return "momentum_mean_reversion"

    def generate_signals(
        self,
        candles: dict[str, list[CandleWithIndicators]],
        positions: dict[str, Position],
        timestamp: datetime,
    ) -> list[Signal]:
        """Generate signals with strict filters."""
        lookback = self.params.get("lookback_periods", 20)
        mr_thresh = self.params.get("mean_reversion_threshold", 0.02)
        mom_thresh = self.params.get("momentum_threshold", 0.05)
        vol_lookback = self.params.get("vol_lookback", 20)
        min_vol = self.params.get("min_volume", 1_000_000)

        signals = []
        for symbol, sym_candles in candles.items():
            if len(sym_candles) < lookback + 5:
                continue
            c = sym_candles[-1]
            if c.volume is None or c.volume < min_vol:
                continue
            if c.volume_sma and c.volume < c.volume_sma * 0.5:
                continue

            closes = [x.close for x in sym_candles[-lookback - 1 :]]
            ret_short = (closes[-1] - closes[-5]) / closes[-5] if closes[-5] else 0
            ret_long = (closes[-1] - closes[-lookback]) / closes[-lookback] if closes[-lookback] else 0

            # Mean reversion: price deviated from recent mean
            mean_price = sum(closes[:-1]) / (len(closes) - 1)
            deviation = (closes[-1] - mean_price) / mean_price if mean_price else 0

            # Volatility filter
            vol_ok = True
            if c.atr and c.close:
                atr_pct = c.atr / c.close
                hist_vol = self._rolling_vol(sym_candles[-vol_lookback:])
                if hist_vol and atr_pct > hist_vol * 2:
                    vol_ok = False
            if not vol_ok:
                continue

            rsi = c.extra.get("rsi") if c.extra else None
            rsi_ok_long = rsi is None or rsi < 70
            rsi_ok_short = rsi is None or rsi > 30
            if ret_long > mom_thresh and deviation < -mr_thresh and rsi_ok_long:
                signals.append(
                    Signal(
                        symbol=symbol,
                        direction=SignalDirection.LONG,
                        strength=min(1.0, abs(deviation) / mr_thresh),
                        timestamp=timestamp,
                        strategy_name=self.name,
                        metadata={"ret_long": ret_long, "deviation": deviation},
                    )
                )
            elif ret_long < -mom_thresh and deviation > mr_thresh and rsi_ok_short:
                signals.append(
                    Signal(
                        symbol=symbol,
                        direction=SignalDirection.SHORT,
                        strength=min(1.0, abs(deviation) / mr_thresh),
                        timestamp=timestamp,
                        strategy_name=self.name,
                        metadata={"ret_long": ret_long, "deviation": deviation},
                    )
                )
            elif abs(deviation) < mr_thresh * 0.5 and positions.get(symbol) and positions[symbol].quantity != 0:
                signals.append(
                    Signal(
                        symbol=symbol,
                        direction=SignalDirection.FLAT,
                        strength=1.0,
                        timestamp=timestamp,
                        strategy_name=self.name,
                        metadata={"deviation": deviation},
                    )
                )
        return signals

    def _rolling_vol(self, candles: list[CandleWithIndicators]) -> float | None:
        """Simple volatility estimate."""
        if len(candles) < 5:
            return None
        rets = []
        for i in range(1, len(candles)):
            if candles[i - 1].close:
                rets.append((candles[i].close - candles[i - 1].close) / candles[i - 1].close)
        if not rets:
            return None
        import statistics
        return statistics.stdev(rets)
