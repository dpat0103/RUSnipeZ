"""run_workers keeps detection alive when other jobs fail."""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

import pytest

import rusnipez.bot.client
from rusnipez.services import supervisor, workers
from rusnipez.services.supervisor import SupervisorGaveUp
from rusnipez.settings import Settings


class FakeSessions:
    @contextlib.asynccontextmanager
    async def begin(self):
        yield None


class FakeClient:
    def __init__(self, **_: Any) -> None:
        pass

    async def __aenter__(self) -> FakeClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        pass


async def forever(*_: Any) -> None:
    await asyncio.Event().wait()


@pytest.fixture
def jobs(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """Stub out every job; returns how many times each has started."""
    runs = {"poller": 0, "bot": 0}

    async def no_terms(*_: Any) -> None:
        pass

    def fast(name, job, **kwargs):
        return supervisor.supervise(name, job, base_delay=0, **kwargs)

    monkeypatch.setattr(workers, "ensure_terms", no_terms)
    monkeypatch.setattr(workers, "SocClient", FakeClient)
    monkeypatch.setattr(workers, "catalog_loop", forever)
    monkeypatch.setattr(workers, "prune_loop", forever)
    monkeypatch.setattr(workers, "supervise", fast)
    return runs


def poller_class(runs: dict[str, int], *, crash: bool):
    class FakePoller:
        def __init__(self, *_: Any) -> None:
            pass

        async def run(self) -> None:
            runs["poller"] += 1
            if crash:
                raise RuntimeError("poller broke")
            await forever()

    return FakePoller


async def test_a_crashing_bot_does_not_stop_polling(
    jobs: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    crashed_often = asyncio.Event()

    async def broken_bot(*_: Any) -> None:
        jobs["bot"] += 1
        if jobs["bot"] == 20:
            crashed_often.set()
        raise RuntimeError("improper token")

    monkeypatch.setattr(workers, "TermPoller", poller_class(jobs, crash=False))
    monkeypatch.setattr(rusnipez.bot.client, "run_bot", broken_bot)
    settings = Settings(active_terms=["12027"], discord_token="token")

    task = asyncio.create_task(workers.run_workers(FakeSessions(), settings))  # type: ignore[arg-type]
    await asyncio.wait_for(crashed_often.wait(), timeout=5)
    assert not task.done()
    assert jobs["poller"] == 1  # started once, never cancelled or restarted
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_a_poller_that_keeps_crashing_stops_the_workers(
    jobs: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(workers, "TermPoller", poller_class(jobs, crash=True))
    settings = Settings(active_terms=["12027"])

    with pytest.raises(ExceptionGroup) as raised:
        await workers.run_workers(FakeSessions(), settings)  # type: ignore[arg-type]
    assert raised.group_contains(SupervisorGaveUp)
    assert jobs["poller"] == 5
