"""Base strategy class."""

from abc import ABC
from typing import Any

from src.interfaces import Strategy
from src.models import CandleWithIndicators, Position, Signal


class BaseStrategy(Strategy, ABC):
    """Base class with common logic."""

    def __init__(self, params: dict[str, Any]) -> None:
        self.params = params
