from __future__ import annotations

import asyncio

import pytest

from rusnipez.services.supervisor import SupervisorGaveUp, supervise


class Steps:
    """A fake clock and sleep: each sleep advances the clock."""

    def __init__(self) -> None:
        self.time = 0.0
        self.delays: list[float] = []

    def clock(self) -> float:
        return self.time

    async def sleep(self, seconds: float) -> None:
        self.delays.append(seconds)
        self.time += seconds


def crashing(runs: list[int]):
    async def job() -> None:
        runs.append(1)
        raise RuntimeError("boom")

    return job


async def test_gives_up_after_crashes_in_a_row_with_doubling_delays() -> None:
    steps, runs = Steps(), []
    with pytest.raises(SupervisorGaveUp, match="crashed 4 times in a row"):
        await supervise("job", crashing(runs), max_crashes=4, sleep=steps.sleep, clock=steps.clock)
    assert len(runs) == 4
    assert steps.delays == [1, 2, 4]


async def test_delay_is_capped() -> None:
    steps, runs = Steps(), []
    with pytest.raises(SupervisorGaveUp):
        await supervise(
            "job",
            crashing(runs),
            max_crashes=6,
            max_delay=5,
            sleep=steps.sleep,
            clock=steps.clock,
        )
    assert steps.delays == [1, 2, 4, 5, 5]


async def test_runs_lasting_the_healthy_period_never_give_up() -> None:
    steps, runs = Steps(), []

    async def job() -> None:
        runs.append(1)
        steps.time += 600
        if len(runs) == 10:
            raise asyncio.CancelledError
        raise RuntimeError("boom")

    with pytest.raises(asyncio.CancelledError):
        await supervise("job", job, max_crashes=2, sleep=steps.sleep, clock=steps.clock)
    assert len(runs) == 10
    assert steps.delays == [1] * 9


async def test_retries_forever_without_a_limit() -> None:
    steps, runs = Steps(), []

    async def job() -> None:
        runs.append(1)
        if len(runs) == 20:
            raise asyncio.CancelledError
        raise RuntimeError("boom")

    with pytest.raises(asyncio.CancelledError):
        await supervise(
            "bot", job, max_crashes=None, max_delay=300, sleep=steps.sleep, clock=steps.clock
        )
    assert len(runs) == 20
    assert steps.delays[-1] == 300


async def test_a_job_that_returns_is_restarted(caplog: pytest.LogCaptureFixture) -> None:
    steps, runs = Steps(), []

    async def job() -> None:
        runs.append(1)

    with pytest.raises(SupervisorGaveUp):
        await supervise("job", job, max_crashes=3, sleep=steps.sleep, clock=steps.clock)
    assert len(runs) == 3
    assert "job stopped unexpectedly" in caplog.text


async def test_cancellation_stops_the_job() -> None:
    started = asyncio.Event()

    async def job() -> None:
        started.set()
        await asyncio.Event().wait()

    task = asyncio.create_task(supervise("job", job))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
