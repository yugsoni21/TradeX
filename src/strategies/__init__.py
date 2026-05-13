"""Trading strategies."""

from src.interfaces import Strategy
from src.strategies.adaptive_momentum import AdaptiveMomentumStrategy
from src.strategies.momentum_mean_reversion import MomentumMeanReversionStrategy
from src.strategies.simple_momentum import SimpleMomentumStrategy
from src.strategies.vwap_ema import VwapEmaCrossoverStrategy

STRATEGIES = {
    "adaptive_momentum": AdaptiveMomentumStrategy,
    "momentum_mean_reversion": MomentumMeanReversionStrategy,
    "simple_momentum": SimpleMomentumStrategy,
    "vwap_ema_crossover": VwapEmaCrossoverStrategy,
}


def get_strategy(name: str, params: dict) -> Strategy:
    """Factory for strategies."""
    cls = STRATEGIES.get(name)
    if not cls:
        raise ValueError(f"Unknown strategy: {name}")
    return cls(params)
