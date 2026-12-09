"""The API process stops when its background workers do."""

from __future__ import annotations

import asyncio

import pytest

from rusnipez.api import app as app_module
from rusnipez.settings import Settings


@pytest.fixture
def stops(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    monkeypatch.setattr(app_module, "stop_process", lambda: calls.append(1))
    return calls


async def run_lifespan(monkeypatch: pytest.MonkeyPatch, workers) -> None:
    monkeypatch.setattr(app_module, "run_workers", workers)
    app = app_module.create_app(Settings(active_terms=["12027"], run_workers=True))
    async with app.router.lifespan_context(app):
        for _ in range(3):
            await asyncio.sleep(0)


async def test_failed_workers_stop_the_process(
    monkeypatch: pytest.MonkeyPatch, stops: list[int], caplog: pytest.LogCaptureFixture
) -> None:
    async def failing(*_: object) -> None:
        raise RuntimeError("poller gave up")

    await run_lifespan(monkeypatch, failing)
    assert stops == [1]
    assert "background workers stopped" in caplog.text
    assert "poller gave up" in caplog.text


async def test_workers_that_return_stop_the_process(
    monkeypatch: pytest.MonkeyPatch, stops: list[int]
) -> None:
    async def returning(*_: object) -> None:
        return None

    await run_lifespan(monkeypatch, returning)
    assert stops == [1]


async def test_a_normal_shutdown_does_not(
    monkeypatch: pytest.MonkeyPatch, stops: list[int]
) -> None:
    async def running(*_: object) -> None:
        await asyncio.Event().wait()

    await run_lifespan(monkeypatch, running)
    assert stops == []
