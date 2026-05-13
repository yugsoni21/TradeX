"""Event bus for decoupled component communication."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from src.models import Fill, Order, RiskEvent, Signal


@dataclass
class EventBus:
    """Simple in-process event bus."""

    _handlers: dict[str, list[Callable[..., None]]] = field(default_factory=dict)

    def subscribe(self, event_type: str, handler: Callable[..., None]) -> None:
        """Subscribe to event type."""
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)

    def publish(self, event_type: str, *args: Any, **kwargs: Any) -> None:
        """Publish event to all subscribers."""
        for handler in self._handlers.get(event_type, []):
            try:
                handler(*args, **kwargs)
            except Exception as e:
                # Log but don't fail
                import logging
                logging.getLogger(__name__).exception("Event handler error: %s", e)

    def on_signal(self, signal: Signal) -> None:
        """Publish signal event."""
        self.publish("signal", signal=signal)

    def on_order(self, order: Order) -> None:
        """Publish order event."""
        self.publish("order", order=order)

    def on_fill(self, fill: Fill) -> None:
        """Publish fill event."""
        self.publish("fill", fill=fill)

    def on_risk_event(self, event: RiskEvent) -> None:
        """Publish risk event."""
        self.publish("risk_event", event=event)
