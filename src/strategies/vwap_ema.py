"""VWAP/EMA crossover strategy with volatility and regime filter."""

from datetime import datetime

from src.indicators import add_indicators
from src.models import CandleWithIndicators, Position, Signal, SignalDirection
from src.strategies.base import BaseStrategy


class VwapEmaCrossoverStrategy(BaseStrategy):
    """EMA crossover with VWAP deviation and volatility regime filter."""

    @property
    def name(self) -> str:
        return "vwap_ema_crossover"

    def generate_signals(
        self,
        candles: dict[str, list[CandleWithIndicators]],
        positions: dict[str, Position],
        timestamp: datetime,
    ) -> list[Signal]:
        """Generate signals."""
        ema_fast = self.params.get("ema_fast", 9)
        ema_slow = self.params.get("ema_slow", 21)
        vwap_dev = self.params.get("vwap_deviation_threshold", 0.005)
        vol_lookback = self.params.get("vol_regime_lookback", 20)
        high_vol_mult = self.params.get("high_vol_multiplier", 1.5)

        signals = []
        for symbol, sym_candles in candles.items():
            if len(sym_candles) < ema_slow + vol_lookback:
                continue
            c = sym_candles[-1]
            if c.ema_fast is None or c.ema_slow is None or c.vwap is None:
                continue

            # Regime: high vol = wider thresholds
            hist_vol = self._rolling_vol(sym_candles[-vol_lookback:])
            mult = high_vol_mult if (hist_vol and c.atr and hist_vol < c.atr / c.close * 2) else 1.0
            vwap_thresh = vwap_dev * mult

            vwap_deviation = (c.close - c.vwap) / c.vwap if c.vwap else 0
            ema_bull = c.ema_fast > c.ema_slow
            ema_bear = c.ema_fast < c.ema_slow
            rsi = c.extra.get("rsi") if c.extra else None
            rsi_ok_long = rsi is None or rsi < 70
            rsi_ok_short = rsi is None or rsi > 30

            if ema_bull and vwap_deviation > vwap_thresh and rsi_ok_long:
                signals.append(
                    Signal(
                        symbol=symbol,
                        direction=SignalDirection.LONG,
                        strength=min(1.0, vwap_deviation / vwap_thresh),
                        timestamp=timestamp,
                        strategy_name=self.name,
                        metadata={"vwap_dev": vwap_deviation, "ema_cross": "bull"},
                    )
                )
            elif ema_bear and vwap_deviation < -vwap_thresh and rsi_ok_short:
                signals.append(
                    Signal(
                        symbol=symbol,
                        direction=SignalDirection.SHORT,
                        strength=min(1.0, abs(vwap_deviation) / vwap_thresh),
                        timestamp=timestamp,
                        strategy_name=self.name,
                        metadata={"vwap_dev": vwap_deviation, "ema_cross": "bear"},
                    )
                )
            elif abs(vwap_deviation) < vwap_thresh * 0.3 and positions.get(symbol) and positions[symbol].quantity != 0:
                signals.append(
                    Signal(
                        symbol=symbol,
                        direction=SignalDirection.FLAT,
                        strength=1.0,
                        timestamp=timestamp,
                        strategy_name=self.name,
                        metadata={"vwap_dev": vwap_deviation},
                    )
                )
        return signals

    def _rolling_vol(self, candles: list[CandleWithIndicators]) -> float | None:
        """Volatility estimate."""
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
