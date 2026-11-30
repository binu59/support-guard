"""Rate-limited Groq gateway with bounded exponential retry for transient failures."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from groq import (
    APIConnectionError,
    APITimeoutError,
    Groq,
    InternalServerError,
    RateLimitError,
)

from app.config import get_settings

_THROTTLE_LOCK = threading.Lock()
_LAST_REQUEST_AT = 0.0
_RETRYABLE_ERRORS = (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    RateLimitError,
)


class GroqGateway:
    def __init__(
        self,
        *,
        client: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        settings = get_settings()
        self._settings = settings
        self._client = client or (
            Groq(api_key=settings.groq_api_key) if settings.groq_api_key else None
        )
        self._sleep = sleep
        self._clock = clock

    def complete(self, **kwargs: Any) -> Any:
        if self._client is None:
            raise RuntimeError("GROQ_API_KEY is required to run the agent.")

        global _LAST_REQUEST_AT
        for attempt in range(self._settings.groq_max_retries + 1):
            self._throttle()
            try:
                return self._client.chat.completions.create(**kwargs)
            except _RETRYABLE_ERRORS:
                if attempt >= self._settings.groq_max_retries:
                    raise
                self._sleep(min(0.5 * (2**attempt), 8.0))
                with _THROTTLE_LOCK:
                    _LAST_REQUEST_AT = 0.0
        raise RuntimeError("Groq retry loop ended unexpectedly.")

    def _throttle(self) -> None:
        global _LAST_REQUEST_AT
        with _THROTTLE_LOCK:
            elapsed = self._clock() - _LAST_REQUEST_AT
            wait = self._settings.groq_min_interval_seconds - elapsed
            if wait > 0:
                self._sleep(wait)
            _LAST_REQUEST_AT = self._clock()
