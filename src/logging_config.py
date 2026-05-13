"""Structured JSON logging."""

import json
import logging
import sys
from datetime import datetime
from typing import Any


class JsonFormatter(logging.Formatter):
    """JSON log formatter."""

    def format(self, record: logging.LogRecord) -> str:
        log_obj: dict[str, Any] = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            log_obj["exception"] = self.formatException(record.exc_info)
        if hasattr(record, "extra") and record.extra:
            log_obj["extra"] = record.extra
        for k, v in record.__dict__.items():
            if k not in ("name", "msg", "args", "created", "filename", "funcName", "levelname", "levelno", "lineno", "module", "msecs", "pathname", "process", "processName", "relativeCreated", "stack_info", "exc_info", "message", "taskName"):
                if v is not None:
                    log_obj[k] = str(v) if not isinstance(v, (str, int, float, bool, list, dict)) else v
        return json.dumps(log_obj)


def setup_logging(level: str = "INFO", json_output: bool = True) -> None:
    """Configure logging."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler(sys.stdout)
    if json_output:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    if root.handlers:
        root.handlers.clear()
    root.addHandler(handler)
