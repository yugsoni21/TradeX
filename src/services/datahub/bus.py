"""In-process event bus."""

import logging
import threading
from collections import deque
from typing import Any, Callable

logger = logging.getLogger("datahub.bus")

_listeners: dict[str, list[Callable[[Any], None]]] = {}
_lock = threading.Lock()
_recent: dict[str, deque] = {}
_MAX_RECENT = 100


def subscribe(channel: str, handler: Callable[[Any], None]) -> None:
    with _lock:
        _listeners.setdefault(channel, []).append(handler)
        if channel not in _recent:
            _recent[channel] = deque(maxlen=_MAX_RECENT)


def unsubscribe(channel: str, handler: Callable[[Any], None]) -> None:
    with _lock:
        if channel in _listeners:
            try:
                _listeners[channel].remove(handler)
            except ValueError:
                pass


def publish(channel: str, payload: Any) -> None:
    with _lock:
        if channel in _recent:
            _recent[channel].append(payload)
        handlers = list(_listeners.get(channel, []))
    for h in handlers:
        try:
            h(payload)
        except Exception as e:
            logger.warning("Bus handler error: %s", e)
