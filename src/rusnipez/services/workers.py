"""Long-running jobs started with the API: one poller per term, catalog refresh,
pruning and, when configured, the Discord bot."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import async_sessionmaker

from rusnipez.services.alerts import drop_orphaned
from rusnipez.services.catalog import count_unlisted_open, ensure_terms, sync_catalog
from rusnipez.services.poller import TermPoller
from rusnipez.services.reports import roll_up_and_prune
from rusnipez.services.supervisor import supervise
from rusnipez.services.watches import prune_inactive_watches
from rusnipez.settings import CATALOGS, Settings
from rusnipez.soc.client import SocClient, SocError
from rusnipez.soc.term import Term

log = logging.getLogger(__name__)

# How long to wait before each retry of failed catalogs. The last wait repeats
# until they succeed or the next full refresh is due.
CATALOG_RETRY_SECONDS = (60, 120, 300, 900)

CatalogKey = tuple[Term, str]


async def refresh_catalogs(
    sessions: async_sessionmaker, terms: list[Term], only: list[CatalogKey] | None = None
) -> list[CatalogKey]:
    """Sync every catalog of `terms`, or just those in `only`. Returns the ones
    Rutgers failed to serve."""
    failed: list[CatalogKey] = []
    async with SocClient() as client:
        for term in terms:
            campuses = [c for c in CATALOGS if only is None or (term, c) in only]
            if not campuses:
                continue
            for campus in campuses:
                try:
                    await sync_catalog(sessions, client, term, campus)
                except SocError as error:
                    log.warning("catalog %s %s failed: %s", term.code, campus, error)
                    failed.append((term, campus))
            # A jump here means Rutgers added a location or changed its catalog.
            async with sessions() as session:
                unlisted = await count_unlisted_open(session, term.code)
            log.info("catalog %s: %d open sections are in no catalog", term.code, unlisted)
    return failed


async def catalog_loop(sessions: async_sessionmaker, terms: list[Term], hours: float) -> None:
    """Refresh every catalog each `hours`, retrying failed ones sooner: until a
    catalog syncs, its new sections can't be watched."""
    while True:
        remaining = hours * 3600
        only: list[CatalogKey] | None = None
        attempt = 0
        while True:
            try:
                only = await refresh_catalogs(sessions, terms, only)
            except Exception:
                # Which catalogs were done is unknown, so retry the same ones.
                log.exception("catalog refresh crashed")
            else:
                if not only:
                    break
            delay = CATALOG_RETRY_SECONDS[min(attempt, len(CATALOG_RETRY_SECONDS) - 1)]
            if delay >= remaining:
                break
            attempt += 1
            await asyncio.sleep(delay)
            remaining -= delay
        await asyncio.sleep(remaining)


async def prune_loop(
    sessions: async_sessionmaker, retention_days: int, active_terms: list[str]
) -> None:
    while True:
        try:
            async with sessions.begin() as session:
                removed = await roll_up_and_prune(session, datetime.now(UTC), retention_days)
                ended = await prune_inactive_watches(session, active_terms)
                await drop_orphaned(session)
            if removed:
                log.info("pruned %d old poll rows", removed)
            if ended:
                log.info("removed %d watches for terms no longer polled", ended)
        except Exception:
            log.exception("poll pruning crashed")
        await asyncio.sleep(3600)


async def run_workers(sessions: async_sessionmaker, settings: Settings) -> None:
    terms = [Term.parse(code) for code in settings.active_terms]
    async with sessions.begin() as session:
        await ensure_terms(session, terms)
    async with (
        SocClient(timeout=settings.poll_timeout_seconds) as client,
        asyncio.TaskGroup() as group,
    ):
        # Detection jobs give up after repeated crashes, which stops the
        # process so Docker restarts it. Discord trouble must never stop
        # detection, so the bot retries forever instead.
        for term in terms:
            poller = TermPoller(sessions, client, term, settings)
            group.create_task(supervise(f"poller {term.code}", poller.run))
        group.create_task(
            supervise(
                "catalog refresh",
                lambda: catalog_loop(sessions, terms, settings.catalog_refresh_hours),
            )
        )
        group.create_task(
            supervise(
                "pruning",
                lambda: prune_loop(
                    sessions, settings.poll_log_retention_days, settings.active_terms
                ),
            )
        )
        if settings.discord_token is not None:
            from rusnipez.bot.client import run_bot

            group.create_task(
                supervise("Discord bot", lambda: run_bot(sessions, settings), max_crashes=None)
            )
        else:
            log.info("no Discord token; running without the bot")
