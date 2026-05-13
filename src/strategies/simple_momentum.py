"""Simple momentum strategy - high signal frequency for learning and iteration."""

from datetime import datetime

from src.data.symbols import is_crypto
from src.models import CandleWithIndicators, Position, Signal, SignalDirection
from src.strategies.base import BaseStrategy


class SimpleMomentumStrategy(BaseStrategy):
    """Lightweight momentum: small price moves + RSI. Designed for higher trade frequency."""

    @property
    def name(self) -> str:
        return "simple_momentum"

    def generate_signals(
        self,
        candles: dict[str, list[CandleWithIndicators]],
        positions: dict[str, Position],
        timestamp: datetime,
    ) -> list[Signal]:
        """Generate signals with relaxed thresholds for more opportunities."""
        lookback_short = self.params.get("lookback_short", 5)
        lookback_long = self.params.get("lookback_long", 12)
        mom_thresh = self.params.get("momentum_threshold", 0.004)
        mom_thresh_crypto = self.params.get("momentum_threshold_crypto", 0.002)
        rsi_overbought = self.params.get("rsi_overbought", 78)
        rsi_oversold = self.params.get("rsi_oversold", 22)
        min_bars = max(lookback_long, 14) + 2

        signals = []
        for symbol, sym_candles in candles.items():
            thresh = mom_thresh_crypto if is_crypto(symbol) else mom_thresh
            if len(sym_candles) < min_bars:
                continue
            c = sym_candles[-1]
            closes = [x.close for x in sym_candles if x.close]

            if len(closes) < lookback_long + 1:
                continue

            # Short-term and long-term momentum
            ret_short = (closes[-1] - closes[-lookback_short - 1]) / closes[-lookback_short - 1] if closes[-lookback_short - 1] else 0
            ret_long = (closes[-1] - closes[-lookback_long - 1]) / closes[-lookback_long - 1] if closes[-lookback_long - 1] else 0

            rsi = c.extra.get("rsi") if c.extra else None
            rsi_ok_long = rsi is None or rsi < rsi_overbought
            rsi_ok_short = rsi is None or rsi > rsi_oversold

            # Long: positive momentum, not overbought
            if ret_short > thresh and ret_long > thresh * 0.5 and rsi_ok_long:
                strength = min(1.0, ret_short / max(thresh, 0.01))
                signals.append(
                    Signal(
                        symbol=symbol,
                        direction=SignalDirection.LONG,
                        strength=strength,
                        timestamp=timestamp,
                        strategy_name=self.name,
                        metadata={"ret_short": ret_short, "ret_long": ret_long},
                    )
                )
            # Short: negative momentum, not oversold
            elif ret_short < -thresh and ret_long < -thresh * 0.5 and rsi_ok_short:
                strength = min(1.0, abs(ret_short) / max(thresh, 0.01))
                signals.append(
                    Signal(
                        symbol=symbol,
                        direction=SignalDirection.SHORT,
                        strength=strength,
                        timestamp=timestamp,
                        strategy_name=self.name,
                        metadata={"ret_short": ret_short, "ret_long": ret_long},
                    )
                )
            # Close: price reverted toward mean
            elif positions.get(symbol) and positions[symbol].quantity != 0:
                mean_recent = sum(closes[-lookback_long:]) / lookback_long if closes else 0
                deviation = (closes[-1] - mean_recent) / mean_recent if mean_recent else 0
                close_thresh = self.params.get("close_threshold", 0.002)  # 0.2%
                if abs(deviation) < close_thresh:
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
