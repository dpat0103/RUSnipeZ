"""Alerts: queued by the poller, delivered by the dispatcher.

The poller calls ``queue_alerts`` inside the transaction that records the
openings, so an opening and its alerts are saved together or not at all. The
same transaction sends ``NOTIFY alerts``; PostgreSQL delivers it on commit,
which wakes the dispatcher without polling.

The dispatcher claims due alerts by pushing ``next_attempt_at`` a lease into
the future and committing, then sends with no transaction open. If the process
dies mid-send, the lease expires and the alert is sent again, so delivery is
at least once; the unique (watch, opening) key keeps it to one alert per
opening.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Protocol

import asyncpg
from sqlalchemy import bindparam, insert, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from rusnipez.db.models import Alert, AlertDelivery, Identity
from rusnipez.services.reports import usual_open_seconds

log = logging.getLogger(__name__)

CHANNEL = "alerts"


async def queue_alerts(session: AsyncSession, opening_ids: Sequence[int], now: datetime) -> int:
    """One pending alert per watcher of each opening, skipping snoozed watches,
    banned, deleted or merged users, and users with no identity left to reach
    (every one has left the Discord server). Returns how many were queued.

    Alerts are due at ``now``, the poller's observation time, not the database's
    clock: the dispatcher compares ``next_attempt_at`` against its own clock."""
    if not opening_ids:
        return 0
    queued = await session.execute(
        text("""
            INSERT INTO alerts (watch_id, opening_id, next_attempt_at)
            SELECT w.id, o.id, :now
              FROM openings o
              JOIN watches w ON w.term = o.term AND w.index = o.index
              JOIN users u ON u.id = w.user_id
             WHERE o.id IN :ids
               AND u.banned_at IS NULL
               AND u.deleted_at IS NULL
               AND u.merged_into_id IS NULL
               AND (w.snoozed_until IS NULL OR w.snoozed_until <= :now)
               AND EXISTS (
                   SELECT 1 FROM identities i
                    WHERE i.user_id = u.id AND i.left_server_at IS NULL
               )
            ON CONFLICT DO NOTHING
        """).bindparams(bindparam("ids", expanding=True)),
        {"ids": list(opening_ids), "now": now},
    )
    if queued.rowcount:
        await session.execute(text(f"NOTIFY {CHANNEL}"))
    return queued.rowcount


async def drop_orphaned(session: AsyncSession) -> int:
    """Pending alerts whose watch was removed before they were sent."""
    dropped = await session.execute(
        update(Alert)
        .where(Alert.status == "pending", Alert.watch_id.is_(None))
        .values(status="failed", error="watch removed")
    )
    return dropped.rowcount


async def backlog(session: AsyncSession, now: datetime) -> dict:
    """Alerts due now that no dispatcher holds, and how long the oldest has
    waited. Leased and backed-off alerts are due later, so they don't count.
    A growing wait means alerts are not going out."""
    due, oldest = (
        await session.execute(
            text(
                "SELECT count(*), min(next_attempt_at) FROM alerts"
                " WHERE status = 'pending' AND next_attempt_at <= :now"
            ),
            {"now": now},
        )
    ).one()
    waited = None if oldest is None else max(0, int((now - oldest).total_seconds()))
    return {"due": due, "oldest_due_seconds": waited}


@dataclass(frozen=True, slots=True)
class AlertJob:
    """Everything a notifier needs to send one alert."""

    id: int
    watch_id: int
    user_id: int
    attempts: int
    term: str
    index: str
    opened_at: datetime
    # None when Rutgers has not listed the section yet.
    course_code: str | None
    course_title: str | None
    section_number: str | None
    instructors: str | None
    # Needs a special permission number to register.
    spn: bool
    # (provider, subject) for every way to reach the user.
    identities: tuple[tuple[str, str], ...]
    # How long seats here usually stay open; None with too little history.
    usual_open_seconds: int | None = None


class Delivery(Enum):
    SENT = "sent"
    # Temporary trouble (rate limit, outage): try again later.
    RETRY = "retry"
    # This identity cannot receive alerts (closed DMs, deleted account).
    REFUSED = "refused"


@dataclass(frozen=True, slots=True)
class Receipt:
    """A sent alert, and where the provider put it, so it can be updated later.
    For Discord, ``"<channel id>:<message id>"``."""

    ref: str


@dataclass(frozen=True, slots=True)
class Outcome:
    """What happened when one identity was tried for one alert."""

    provider: str
    subject: str
    delivery: Delivery
    at: datetime
    error: str | None = None
    ref: str | None = None


class Notifier(Protocol):
    provider: str

    async def send(self, job: AlertJob, subject: str) -> Delivery | Receipt: ...


def utcnow() -> datetime:
    return datetime.now(UTC)


class Dispatcher:
    def __init__(
        self,
        sessions: async_sessionmaker,
        notifiers: Sequence[Notifier],
        *,
        batch: int = 50,
        concurrency: int = 10,
        lease: timedelta = timedelta(minutes=2),
        max_attempts: int = 6,
        clock: Callable[[], datetime] = utcnow,
        precise_window: float | None = None,
    ) -> None:
        self.sessions = sessions
        self.notifiers = {notifier.provider: notifier for notifier in notifiers}
        self.batch = batch
        self.lease = lease
        self.max_attempts = max_attempts
        self.clock = clock
        self.precise_window = precise_window
        self._limit = asyncio.Semaphore(concurrency)
        self._wake = asyncio.Event()

    async def claim(self) -> list[AlertJob]:
        """Lease up to one batch of due alerts, oldest watches first. Due
        alerts whose seat has closed again fail instead: sending one would
        announce a seat that is gone."""
        now = self.clock()
        async with self.sessions.begin() as session:
            expired = await session.execute(
                text("""
                    UPDATE alerts a
                       SET status = 'failed', error = 'closed before send'
                      FROM openings o
                     WHERE o.id = a.opening_id
                       AND a.status = 'pending' AND a.next_attempt_at <= :now
                       AND o.closed_at IS NOT NULL
                """),
                {"now": now},
            )
            if expired.rowcount:
                log.info(
                    "dropped %d alerts whose seat closed before they were sent", expired.rowcount
                )
            rows = await session.execute(
                text("""
                    WITH due AS (
                        SELECT a.id
                          FROM alerts a
                          JOIN watches w ON w.id = a.watch_id
                         WHERE a.status = 'pending' AND a.next_attempt_at <= :now
                         ORDER BY w.created_at, a.id
                         LIMIT :batch
                           FOR UPDATE OF a SKIP LOCKED
                    )
                    UPDATE alerts a
                       SET next_attempt_at = :lease_until, attempts = a.attempts + 1
                      FROM due, watches w, openings o
                      LEFT JOIN sections s ON s.term = o.term AND s.index = o.index
                     WHERE a.id = due.id AND w.id = a.watch_id AND o.id = a.opening_id
                 RETURNING a.id, a.watch_id, w.user_id, a.attempts, o.term, o.index,
                           o.opened_at, s.course_code, s.course_title, s.section_number,
                           s.instructors, coalesce(s.spn, false) AS spn, w.created_at
                """),
                {"now": now, "batch": self.batch, "lease_until": now + self.lease},
            )
            claimed = sorted(rows, key=lambda row: (row.created_at, row.id))
            identities: dict[int, list[tuple[str, str]]] = {}
            if claimed:
                found = await session.execute(
                    text(
                        "SELECT user_id, provider, subject FROM identities"
                        " WHERE user_id IN :users ORDER BY id"
                    ).bindparams(bindparam("users", expanding=True)),
                    {"users": list({row.user_id for row in claimed})},
                )
                for user_id, provider, subject in found:
                    identities.setdefault(user_id, []).append((provider, subject))
        usual = await self._usual_open_seconds({(row.term, row.index) for row in claimed}, now)
        return [
            AlertJob(
                *row[:12],
                identities=tuple(identities.get(row.user_id, ())),
                usual_open_seconds=usual.get((row.term, row.index)),
            )
            for row in claimed
        ]

    async def _usual_open_seconds(
        self, sections: set[tuple[str, str]], now: datetime
    ) -> dict[tuple[str, str], int]:
        if not sections or self.precise_window is None:
            return {}
        # Outside the claim's transaction, and never fatal: the line is extra,
        # the alert is not.
        try:
            async with self.sessions() as session:
                return await usual_open_seconds(
                    session, list(sections), now, precise_window=self.precise_window
                )
        except Exception:
            log.exception("could not work out how long seats usually last")
            return {}

    async def deliver(self, job: AlertJob) -> None:
        targets = [(p, s) for p, s in job.identities if p in self.notifiers]
        outcomes: list[Outcome] = []
        async with self._limit:
            for provider, subject in targets:
                error = None
                try:
                    result = await self.notifiers[provider].send(job, subject)
                except Exception as crash:
                    log.exception("alert %d via %s crashed", job.id, provider)
                    result, error = Delivery.RETRY, f"crashed: {type(crash).__name__}"
                ref = result.ref if isinstance(result, Receipt) else None
                outcome = Delivery.SENT if isinstance(result, Receipt) else result
                outcomes.append(Outcome(provider, subject, outcome, self.clock(), error, ref))
        await self.record(job, outcomes)

    async def record(self, job: AlertJob, outcomes: list[Outcome]) -> None:
        now = self.clock()
        results = {outcome.delivery for outcome in outcomes}
        if Delivery.SENT in results:
            status, error, retry_at = "sent", None, None
        elif Delivery.RETRY in results and job.attempts < self.max_attempts:
            # 30 s, 1, 2, 4, 8 minutes.
            status, error = "pending", "retrying"
            retry_at = now + timedelta(seconds=15 * 2**job.attempts)
        else:
            status, retry_at = "failed", None
            error = "no reachable identity" if not outcomes else "gave up after retries"
            if results == {Delivery.REFUSED}:
                error = "refused"
        values: dict = {"status": status, "error": error}
        if status == "sent":
            values["sent_at"] = now
        if retry_at is not None:
            values["next_attempt_at"] = retry_at
        async with self.sessions.begin() as session:
            await session.execute(update(Alert).where(Alert.id == job.id).values(**values))
            for outcome in outcomes:
                identity = (Identity.provider == outcome.provider) & (
                    Identity.subject == outcome.subject
                )
                await session.execute(
                    insert(AlertDelivery).values(
                        alert_id=job.id,
                        provider=outcome.provider,
                        identity_id=select(Identity.id).where(identity).scalar_subquery(),
                        status=outcome.delivery.value,
                        attempted_at=outcome.at,
                        error=outcome.error,
                        message_ref=outcome.ref,
                    )
                )
                if outcome.delivery is not Delivery.RETRY:
                    refused = outcome.delivery is Delivery.REFUSED
                    await session.execute(
                        update(Identity)
                        .where(identity)
                        .values(delivery_failed_at=now if refused else None)
                    )
        # WARNING reaches #admin-log; retries are routine, so they stay at INFO.
        if status == "failed":
            log.warning(
                "alert %d for %s %s failed on attempt %d: %s",
                job.id,
                job.term,
                job.index,
                job.attempts,
                error,
            )
        elif status == "pending":
            log.info("alert %d will retry at %s", job.id, retry_at.isoformat())

    async def run_once(self) -> int:
        """Send every alert that is due now. Returns how many were attempted."""
        total = 0
        while jobs := await self.claim():
            await asyncio.gather(*(self.deliver(job) for job in jobs))
            total += len(jobs)
        return total

    def wake(self, *_: object) -> None:
        self._wake.set()

    async def run(
        self, database_url: str, idle_seconds: float = 15.0, reconnect_seconds: float = 5.0
    ) -> None:
        """Send alerts as they are queued. NOTIFY wakes it at once; the idle
        timeout picks up retries and anything queued while disconnected.

        A dropped listen connection raises nothing on its own, so NOTIFYs
        would silently stop. A termination listener notices a closed
        connection at once, a ``SELECT 1`` on every idle wake-up catches one
        that died quietly, and either way it reconnects and listens again."""
        url = make_url(database_url).set(drivername="postgresql")
        while True:
            try:
                connection = await asyncpg.connect(
                    url.render_as_string(hide_password=False),
                    server_settings={"application_name": "rusnipez-dispatcher"},
                )
                lost = asyncio.Event()
                try:
                    connection.add_termination_listener(
                        lambda *_, lost=lost: (lost.set(), self.wake())
                    )
                    await connection.add_listener(CHANNEL, self.wake)
                    await self._serve(connection, lost, idle_seconds)
                finally:
                    with contextlib.suppress(Exception):
                        await connection.close(timeout=5)
            except Exception:
                log.exception("alert dispatcher lost its connection; reconnecting")
                await asyncio.sleep(reconnect_seconds)

    async def _serve(
        self, connection: asyncpg.Connection, lost: asyncio.Event, idle_seconds: float
    ) -> None:
        while True:
            # Cleared before sending, so a NOTIFY that arrives mid-batch is not lost.
            self._wake.clear()
            sent = await self.run_once()
            if sent:
                log.info("dispatched %d alerts", sent)
            try:
                await asyncio.wait_for(self._wake.wait(), idle_seconds)
            except TimeoutError:
                # Quiet for a while: make sure NOTIFYs can still reach us.
                await asyncio.wait_for(connection.fetchval("SELECT 1"), 5)
            if lost.is_set() or connection.is_closed():
                raise ConnectionError("listen connection closed")


@dataclass(frozen=True, slots=True)
class ClosedAlert:
    """A sent alert whose seat has closed again."""

    delivery_id: int
    provider: str
    message_ref: str
    opened_at: datetime
    closed_at: datetime
    # None once the watch was removed.
    watch_id: int | None


async def closed_alerts(session: AsyncSession, limit: int = 50) -> list[ClosedAlert]:
    """Sent alerts, oldest first, whose seat closed and that are not marked yet."""
    rows = await session.execute(
        text("""
            SELECT d.id, d.provider, d.message_ref, o.opened_at, o.closed_at, a.watch_id
              FROM alert_deliveries d
              JOIN alerts a ON a.id = d.alert_id
              JOIN openings o ON o.id = a.opening_id
             WHERE d.message_ref IS NOT NULL AND d.closed_shown_at IS NULL
               AND o.closed_at IS NOT NULL
             ORDER BY d.id
             LIMIT :limit
        """),
        {"limit": limit},
    )
    return [ClosedAlert(*row) for row in rows]


async def mark_closed_shown(session: AsyncSession, delivery_ids: Sequence[int], now) -> None:
    if delivery_ids:
        await session.execute(
            update(AlertDelivery)
            .where(AlertDelivery.id.in_(delivery_ids))
            .values(closed_shown_at=now)
        )
