"""SSE gateway."""

import asyncio
import json
from datetime import datetime, timezone

from src.services.datahub.bus import subscribe, unsubscribe


async def sse_stream():
    queue = asyncio.Queue()

    def handler(payload):
        try:
            queue.put_nowait(payload)
        except Exception:
            pass

    subscribe("quotes", handler)
    subscribe("news", handler)

    try:
        while True:
            try:
                payload = await asyncio.wait_for(queue.get(), timeout=30.0)
                ev = {"channel": "update", "payload": payload, "ts": datetime.now(timezone.utc).isoformat()}
                yield f"data: {json.dumps(ev, default=str)}\n\n"
            except asyncio.TimeoutError:
                yield f"data: {{\"ts\": \"{datetime.now(timezone.utc).isoformat()}\"}}\n\n"
    finally:
        unsubscribe("quotes", handler)
        unsubscribe("news", handler)
