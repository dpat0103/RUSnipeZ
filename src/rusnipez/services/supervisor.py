"""Keep a long-running job alive: log each crash and restart it with backoff."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

log = logging.getLogger(__name__)


class SupervisorGaveUp(RuntimeError):
    """A job kept crashing soon after each restart."""


async def supervise(
    name: str,
    job: Callable[[], Awaitable[None]],
    *,
    max_crashes: int | None = 5,
    healthy_seconds: float = 600,
    base_delay: float = 1,
    max_delay: float = 300,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] | None = None,
) -> None:
    """Run `job()` forever, restarting it after it crashes or returns.

    A job that returns counts as a crash: every job here is meant to run until
    cancelled. Restarts wait `base_delay`, doubling up to `max_delay`. A run
    that lasts `healthy_seconds` resets the count. After `max_crashes` crashes
    in a row this raises `SupervisorGaveUp`; with `None` it retries forever.
    Cancellation is never caught.
    """
    now = clock or asyncio.get_running_loop().time
    streak = 0
    while True:
        started = now()
        try:
            await job()
        except Exception:
            log.exception("%s crashed", name)
        else:
            log.error("%s stopped unexpectedly", name)
        streak = 1 if now() - started >= healthy_seconds else streak + 1
        if max_crashes is not None and streak >= max_crashes:
            raise SupervisorGaveUp(f"{name} crashed {streak} times in a row")
        delay = min(base_delay * 2 ** (streak - 1), max_delay)
        log.warning("restarting %s in %.0f s", name, delay)
        await sleep(delay)
