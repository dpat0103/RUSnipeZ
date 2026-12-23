"""Catalogs Rutgers failed to serve are retried in minutes, not at the next refresh."""

from __future__ import annotations

import contextlib
from typing import Any

import pytest

from rusnipez.services import workers
from rusnipez.settings import CATALOGS
from rusnipez.soc.client import SocError
from rusnipez.soc.term import Term

SPRING, WINTER = Term.parse("12027"), Term.parse("02027")
HOURS = 6


class Stop(BaseException):
    """Ends the endless loop; not an Exception, so the loop can't swallow it."""


class FakeClient:
    async def __aenter__(self) -> FakeClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        pass


@contextlib.asynccontextmanager
async def no_session():
    yield None


async def run_loop(monkeypatch: pytest.MonkeyPatch, outcomes: Any, *, sleeps: int):
    """Run the loop for `sleeps` sleeps. `outcomes(key, call)` raises to fail a sync."""
    synced: list[list[tuple[str, str]]] = [[]]
    waits: list[float] = []
    calls: dict[tuple[str, str], int] = {}

    async def sync(_sessions, _client, term, campus):
        key = (term.code, campus)
        calls[key] = calls.get(key, 0) + 1
        synced[-1].append(key)
        outcomes(key, calls[key])

    async def none_unlisted(*_: Any) -> int:
        return 0

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == sleeps:
            raise Stop
        synced.append([])

    monkeypatch.setattr(workers, "SocClient", FakeClient)
    monkeypatch.setattr(workers, "sync_catalog", sync)
    monkeypatch.setattr(workers, "count_unlisted_open", none_unlisted)
    monkeypatch.setattr(workers.asyncio, "sleep", sleep)
    with pytest.raises(Stop):
        await workers.catalog_loop(no_session, [SPRING, WINTER], HOURS)
    return synced, waits


async def test_only_the_failed_catalog_is_retried(monkeypatch):
    def outcomes(key, call):
        if key == ("12027", "NK") and call <= 2:
            raise SocError("down")

    synced, waits = await run_loop(monkeypatch, outcomes, sleeps=3)
    assert len(synced[0]) == 2 * len(CATALOGS)
    assert synced[1:] == [[("12027", "NK")], [("12027", "NK")]]
    # Two retries, then the rest of the usual interval.
    assert waits == [60, 120, HOURS * 3600 - 180]


async def test_no_retry_when_everything_syncs(monkeypatch):
    _, waits = await run_loop(monkeypatch, lambda *_: None, sleeps=1)
    assert waits == [HOURS * 3600]


async def test_a_long_outage_keeps_the_full_refresh_on_schedule(monkeypatch):
    def outcomes(*_):
        raise SocError("down")

    synced, waits = await run_loop(monkeypatch, outcomes, sleeps=40)
    assert waits[:6] == [60, 120, 300, 900, 900, 900]
    # The retries and the final wait add up to exactly one interval.
    first_cycle = waits[: waits.index(60, 1)]
    assert sum(first_cycle) == HOURS * 3600


async def test_a_crash_is_retried_too(monkeypatch):
    def outcomes(key, call):
        if key == ("12027", "NB") and call == 1:
            raise RuntimeError("database went away")

    synced, waits = await run_loop(monkeypatch, outcomes, sleeps=2)
    assert waits[0] == 60
    assert len(synced[1]) == 2 * len(CATALOGS)
