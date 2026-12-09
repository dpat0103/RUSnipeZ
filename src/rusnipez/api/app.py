from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware

from rusnipez import __version__
from rusnipez.api.routes import router
from rusnipez.db import create_engine, create_sessionmaker
from rusnipez.services.workers import run_workers
from rusnipez.settings import Settings, get_settings

log = logging.getLogger(__name__)


def stop_process() -> None:
    """Shut the server down the way `docker stop` does, so Docker restarts it."""
    signal.raise_signal(signal.SIGTERM)


def _stop_if_workers_end(workers: asyncio.Task[None]) -> None:
    # The workers run until the app shuts down and cancels them. Ending any
    # other way means detection has stopped, and an API that keeps answering
    # would hide that, so take the whole process down.
    if workers.cancelled():
        return
    log.critical("background workers stopped; shutting down", exc_info=workers.exception())
    stop_process()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = create_engine(settings.database_url)
    sessions = create_sessionmaker(engine)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        workers = (
            asyncio.create_task(run_workers(sessions, settings)) if settings.run_workers else None
        )
        if workers is not None:
            workers.add_done_callback(_stop_if_workers_end)
        try:
            yield
        finally:
            if workers is not None:
                workers.cancel()
                # A failure was already logged when the workers ended.
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await workers
            await engine.dispose()

    app = FastAPI(
        title="RU SnipeZ API",
        version=__version__,
        summary="Live Rutgers open-section status, openings and history.",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessions = sessions
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.include_router(router)
    return app
