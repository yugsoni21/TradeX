"""Base vendor with retry logic."""

import logging
import time

logger = logging.getLogger("datahub.vendor")


def with_retry(fn, max_retries: int = 3, base_delay: float = 1.0):
    """Execute fn with exponential backoff."""
    last_err = None
    for attempt in range(max_retries):
        try:
            return fn()
        except Exception as e:
            last_err = e
            if attempt < max_retries - 1:
                time.sleep(base_delay * (2**attempt))
    logger.warning("All retries failed: %s", last_err)
    return None
