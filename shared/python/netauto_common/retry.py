"""Retry with exponential backoff and full jitter.

Firewall managers and controllers throttle (HTTP 429), hold commit locks,
or time out under load. Retrying immediately makes it worse, so we back off:
``delay = min(max_delay, base * 2**attempt)`` with full jitter
(AWS Architecture Blog, "Exponential Backoff and Jitter").

Only retry errors that are *transient*. Retrying an auth failure just locks
the service account out faster.
"""

from __future__ import annotations

import functools
import logging
import random
import time
from collections.abc import Callable
from typing import ParamSpec, TypeVar

P = ParamSpec("P")
T = TypeVar("T")

log = logging.getLogger(__name__)


class TransientError(Exception):
    """Raise (or subclass) this for errors that are worth retrying."""


def backoff_delays(
    attempts: int, base: float = 0.5, max_delay: float = 30.0, jitter: bool = True
) -> list[float]:
    """Return the sleep before each retry (len == attempts - 1)."""
    delays = []
    for n in range(attempts - 1):
        cap = min(max_delay, base * (2**n))
        # random() is fine here: jitter is not a security control
        delays.append(random.uniform(0, cap) if jitter else cap)  # noqa: S311
    return delays


def retry(
    attempts: int = 4,
    base: float = 0.5,
    max_delay: float = 30.0,
    retry_on: tuple[type[BaseException], ...] = (TransientError,),
    sleep: Callable[[float], None] = time.sleep,
    jitter: bool = True,
) -> Callable[[Callable[P, T]], Callable[P, T]]:
    """Decorator: retry ``fn`` on ``retry_on`` exceptions with backoff.

    ``sleep`` is injectable so tests run instantly.
    """
    if attempts < 1:
        raise ValueError("attempts must be >= 1")

    def decorator(fn: Callable[P, T]) -> Callable[P, T]:
        @functools.wraps(fn)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            delays = backoff_delays(attempts, base, max_delay, jitter)
            for attempt in range(attempts):
                try:
                    return fn(*args, **kwargs)
                except retry_on as exc:
                    if attempt == attempts - 1:
                        raise
                    delay = delays[attempt]
                    log.warning(
                        "transient failure, retrying",
                        extra={
                            "func": fn.__name__,
                            "attempt": attempt + 1,
                            "delay_s": round(delay, 2),
                            "error": str(exc),
                        },
                    )
                    sleep(delay)
            raise AssertionError("unreachable")  # pragma: no cover

        return wrapper

    return decorator
