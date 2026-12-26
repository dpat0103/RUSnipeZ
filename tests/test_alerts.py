from __future__ import annotations

import asyncio
import contextlib
from datetime import timedelta

import pytest
from sqlalchemy import delete, select, text

from rusnipez.db.models import Alert, AlertDelivery, Identity, Opening, User
from rusnipez.services import watches
from rusnipez.services.alerts import (
    AlertJob,
    Delivery,
    Dispatcher,
    Receipt,
    backlog,
    closed_alerts,
    mark_closed_shown,
)
from rusnipez.services.poller import TermPoller
from rusnipez.settings import Settings
from rusnipez.soc.term import Term
from tests.conftest import T0, Clock, FakeSoc
from tests.test_watches import add, new_user, seed_sections

SPRING = Term.parse("12027")


class FakeNotifier:
    provider = "discord"

    def __init__(self, *outcomes: Delivery) -> None:
        self.outcomes = list(outcomes)
        self.sent: list[tuple[AlertJob, str]] = []

    async def send(self, job: AlertJob, subject: str) -> Delivery:
        self.sent.append((job, subject))
        return self.outcomes.pop(0) if self.outcomes else Delivery.SENT


async def open_after_baseline(sessions, clock: Clock, *indexes: str) -> None:
    """A first poll with everything closed, then one that opens ``indexes``."""
    poller = TermPoller(sessions, FakeSoc(set(), set(indexes)), SPRING, Settings(), clock=clock)  # type: ignore[arg-type]
    await poller.poll_once()
    clock.advance()
    await poller.poll_once()


async def alerts(sessions) -> list[Alert]:
    async with sessions() as session:
        return list(await session.scalars(select(Alert).order_by(Alert.id)))


async def test_an_opening_queues_one_alert_per_watcher(sessions) -> None:
    await seed_sections(sessions, "10001", "10002")
    first, second = await new_user(sessions, "1001"), await new_user(sessions, "1002")
    await add(sessions, first, "10001")
    await add(sessions, second, "10001")
    await add(sessions, second, "10002")
    await open_after_baseline(sessions, Clock(), "10001")
    assert [(a.watch_id, a.status) for a in await alerts(sessions)] == [
        (1, "pending"),
        (2, "pending"),
    ]


async def test_sections_open_when_tracking_starts_do_not_alert(sessions) -> None:
    await seed_sections(sessions, "10001")
    await add(sessions, await new_user(sessions), "10001")
    poller = TermPoller(sessions, FakeSoc({"10001"}), SPRING, Settings(), clock=Clock())  # type: ignore[arg-type]
    await poller.poll_once()
    assert await alerts(sessions) == []


async def test_snoozed_watches_and_banned_users_are_skipped(sessions) -> None:
    await seed_sections(sessions, "10001")
    snoozer, banned = await new_user(sessions, "1001"), await new_user(sessions, "1002")
    await add(sessions, snoozer, "10001")
    await add(sessions, banned, "10001")
    async with sessions.begin() as session:
        await watches.snooze_watch(session, snoozer.id, 1, T0 + timedelta(hours=1))
        (await session.get_one(User, banned.id)).banned_at = T0
    await open_after_baseline(sessions, Clock(), "10001")
    assert await alerts(sessions) == []


async def queued(sessions, clock: Clock) -> None:
    await seed_sections(sessions, "10001")
    await add(sessions, await new_user(sessions, "1001"), "10001")
    await open_after_baseline(sessions, clock, "10001")


async def due_now(sessions, clock: Clock) -> dict:
    async with sessions() as session:
        return await backlog(session, clock.now)


async def test_backlog_counts_only_alerts_waiting_to_be_claimed(sessions) -> None:
    clock = Clock()
    assert await due_now(sessions, clock) == {"due": 0, "oldest_due_seconds": None}
    await queued(sessions, clock)
    clock.advance(90)
    assert await due_now(sessions, clock) == {"due": 1, "oldest_due_seconds": 90}

    # A retry waiting out its backoff is not overdue yet.
    await Dispatcher(sessions, [FakeNotifier(Delivery.RETRY)], clock=clock).run_once()
    assert await due_now(sessions, clock) == {"due": 0, "oldest_due_seconds": None}
    clock.advance(45)
    assert await due_now(sessions, clock) == {"due": 1, "oldest_due_seconds": 15}

    await Dispatcher(sessions, [FakeNotifier()], clock=clock).run_once()
    assert await due_now(sessions, clock) == {"due": 0, "oldest_due_seconds": None}


async def test_dispatch_sends_with_section_details(sessions) -> None:
    clock = Clock()
    await queued(sessions, clock)
    notifier = FakeNotifier()
    assert await Dispatcher(sessions, [notifier], clock=clock).run_once() == 1
    [(job, subject)] = notifier.sent
    assert subject == "1001"
    assert (job.index, job.course_code, job.opened_at) == ("10001", "01:198:111", clock.now)
    [alert] = await alerts(sessions)
    assert (alert.status, alert.sent_at, alert.attempts) == ("sent", clock.now, 1)
    # Sent alerts are never claimed again.
    assert await Dispatcher(sessions, [notifier], clock=clock).run_once() == 0


async def test_temporary_failures_back_off_then_give_up(sessions, caplog) -> None:
    clock = Clock()
    await queued(sessions, clock)
    dispatcher = Dispatcher(
        sessions, [FakeNotifier(*[Delivery.RETRY] * 3)], max_attempts=3, clock=clock
    )
    assert await dispatcher.run_once() == 1
    [alert] = await alerts(sessions)
    assert (alert.status, alert.next_attempt_at) == ("pending", clock.now + timedelta(seconds=30))
    assert await dispatcher.run_once() == 0  # not due yet
    for _ in range(2):
        clock.advance(600)
        assert await dispatcher.run_once() == 1
    [alert] = await alerts(sessions)
    assert (alert.status, alert.attempts, alert.error) == ("failed", 3, "gave up after retries")
    [warning] = [r for r in caplog.records if r.levelname == "WARNING"]
    assert warning.getMessage() == (
        f"alert {alert.id} for 12027 10001 failed on attempt 3: gave up after retries"
    )


async def test_refused_delivery_is_remembered_and_cleared_on_success(sessions, caplog) -> None:
    clock = Clock()
    await queued(sessions, clock)
    await Dispatcher(sessions, [FakeNotifier(Delivery.REFUSED)], clock=clock).run_once()
    async with sessions() as session:
        identity = await session.scalar(select(Identity))
        assert identity.delivery_failed_at == clock.now
    [alert] = await alerts(sessions)
    assert (alert.status, alert.error) == ("failed", "refused")
    assert "failed on attempt 1: refused" in caplog.text

    clock.advance()
    await open_after_baseline(sessions, clock, "10001")  # closes, then opens again
    await Dispatcher(sessions, [FakeNotifier()], clock=clock).run_once()
    async with sessions() as session:
        assert (await session.scalar(select(Identity))).delivery_failed_at is None


async def test_an_expired_lease_is_claimed_again(sessions) -> None:
    clock = Clock()
    await queued(sessions, clock)
    dispatcher = Dispatcher(sessions, [FakeNotifier()], clock=clock)
    assert len(await dispatcher.claim()) == 1  # claimed, then the process "dies"
    assert await dispatcher.claim() == []
    clock.advance(dispatcher.lease.total_seconds())
    assert len(await dispatcher.claim()) == 1


async def test_notify_wakes_the_running_dispatcher(sessions, database_url) -> None:
    clock = Clock()
    notifier = FakeNotifier()
    dispatcher = Dispatcher(sessions, [notifier], clock=clock)
    task = asyncio.create_task(dispatcher.run(database_url, idle_seconds=60))
    try:
        await asyncio.sleep(0.5)  # listening
        await queued(sessions, clock)
        for _ in range(50):
            if notifier.sent:
                break
            await asyncio.sleep(0.1)
        assert len(notifier.sent) == 1
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


async def wait_for_sent(notifier: FakeNotifier, count: int = 1) -> None:
    for _ in range(50):
        if len(notifier.sent) >= count:
            return
        await asyncio.sleep(0.1)


async def test_dispatcher_listens_again_after_its_connection_drops(sessions, database_url) -> None:
    clock = Clock()
    notifier = FakeNotifier()
    dispatcher = Dispatcher(sessions, [notifier], clock=clock)
    # idle_seconds is far longer than the test: only NOTIFY can deliver in time.
    task = asyncio.create_task(dispatcher.run(database_url, idle_seconds=60, reconnect_seconds=0.1))
    try:
        await asyncio.sleep(0.5)  # listening
        async with sessions.begin() as session:
            killed = await session.scalar(
                text(
                    "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity"
                    " WHERE application_name = 'rusnipez-dispatcher'"
                )
            )
        assert killed == 1
        await asyncio.sleep(0.5)  # reconnected
        await queued(sessions, clock)
        await wait_for_sent(notifier)
        assert len(notifier.sent) == 1
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


class EmailNotifier(FakeNotifier):
    provider = "email"


class CrashingNotifier(FakeNotifier):
    async def send(self, job: AlertJob, subject: str) -> Delivery:
        raise RuntimeError("boom")


async def deliveries(sessions) -> list[AlertDelivery]:
    async with sessions() as session:
        return list(await session.scalars(select(AlertDelivery).order_by(AlertDelivery.id)))


async def test_each_identity_tried_gets_a_delivery_row(sessions) -> None:
    clock = Clock()
    await queued(sessions, clock)
    async with sessions.begin() as session:
        session.add(Identity(user_id=1, provider="email", subject="abc123@rutgers.edu"))
    notifiers = [FakeNotifier(), EmailNotifier(Delivery.REFUSED)]
    await Dispatcher(sessions, notifiers, clock=clock).run_once()
    rows = await deliveries(sessions)
    assert [(r.provider, r.status, r.attempted_at, r.error) for r in rows] == [
        ("discord", "sent", clock.now, None),
        ("email", "refused", clock.now, None),
    ]
    async with sessions() as session:
        ids = dict((await session.execute(select(Identity.provider, Identity.id))).all())
    assert [r.identity_id for r in rows] == [ids["discord"], ids["email"]]
    [alert] = await alerts(sessions)
    assert alert.status == "sent"


async def test_every_retry_is_recorded(sessions) -> None:
    clock = Clock()
    await queued(sessions, clock)
    dispatcher = Dispatcher(sessions, [FakeNotifier(Delivery.RETRY)], clock=clock)
    await dispatcher.run_once()
    clock.advance(600)
    await dispatcher.run_once()
    assert [r.status for r in await deliveries(sessions)] == ["retry", "sent"]


async def test_a_crashing_notifier_is_recorded_as_a_retry(sessions) -> None:
    clock = Clock()
    await queued(sessions, clock)
    await Dispatcher(sessions, [CrashingNotifier()], clock=clock).run_once()
    [row] = await deliveries(sessions)
    assert (row.status, row.error) == ("retry", "crashed: RuntimeError")


async def test_deliveries_outlive_the_identity(sessions) -> None:
    clock = Clock()
    await queued(sessions, clock)
    await Dispatcher(sessions, [FakeNotifier()], clock=clock).run_once()
    async with sessions.begin() as session:
        await session.execute(delete(Identity))
    [row] = await deliveries(sessions)
    assert (row.provider, row.identity_id, row.status) == ("discord", None, "sent")


async def test_people_who_left_the_server_are_skipped_until_they_come_back(sessions) -> None:
    await seed_sections(sessions, "10001")
    stayed, left = await new_user(sessions, "1001"), await new_user(sessions, "1002")
    await add(sessions, stayed, "10001")
    await add(sessions, left, "10001")
    async with sessions.begin() as session:
        identity = await session.scalar(select(Identity).where(Identity.subject == "1002"))
        identity.left_server_at = T0
    clock = Clock()
    await open_after_baseline(sessions, clock, "10001")
    assert [a.watch_id for a in await alerts(sessions)] == [1]

    # Any command from them clears the mark; their watch was kept.
    async with sessions.begin() as session:
        await watches.user_for(session, "discord", "1002", active_at=clock.now)
    clock.advance()
    await open_after_baseline(sessions, clock, "10001")  # closes, then opens again
    assert sorted(a.watch_id for a in await alerts(sessions)) == [1, 1, 2]


async def close_all(sessions, clock: Clock) -> None:
    clock.advance()
    poller = TermPoller(sessions, FakeSoc(set()), SPRING, Settings(), clock=clock)  # type: ignore[arg-type]
    await poller.poll_once()


async def test_an_alert_whose_seat_closed_before_sending_is_dropped(sessions) -> None:
    clock = Clock()
    await queued(sessions, clock)
    await close_all(sessions, clock)
    notifier = FakeNotifier()
    assert await Dispatcher(sessions, [notifier], clock=clock).run_once() == 0
    assert notifier.sent == []
    [alert] = await alerts(sessions)
    assert (alert.status, alert.error) == ("failed", "closed before send")


class ReceiptNotifier(FakeNotifier):
    async def send(self, job: AlertJob, subject: str) -> Receipt:
        self.sent.append((job, subject))
        return Receipt(f"500:{job.id}")


async def test_sent_alerts_are_listed_once_their_seat_closes(sessions) -> None:
    clock = Clock()
    await queued(sessions, clock)
    await Dispatcher(sessions, [ReceiptNotifier()], clock=clock).run_once()
    [alert] = await alerts(sessions)
    assert alert.status == "sent"
    async with sessions() as session:
        assert await closed_alerts(session) == []  # still open

    await close_all(sessions, clock)
    async with sessions.begin() as session:
        [found] = await closed_alerts(session)
        assert (found.message_ref, found.watch_id) == ("500:1", 1)
        assert found.closed_at == clock.now
        await mark_closed_shown(session, [found.delivery_id], clock.now)
    async with sessions() as session:
        assert await closed_alerts(session) == []


@pytest.mark.parametrize(("closures", "usual"), [(2, None), (3, 180)])
async def test_an_alert_says_how_long_seats_usually_last(sessions, closures, usual) -> None:
    await seed_sections(sessions, "10001")
    user = await new_user(sessions, "1001")
    await add(sessions, user, "10001")
    clock = Clock()
    async with sessions.begin() as session:
        for day in range(1, closures + 1):
            opened = T0 - timedelta(days=day)
            closed = opened + timedelta(seconds=180)
            session.add(
                Opening(
                    term=SPRING.code,
                    index="10001",
                    opened_at=opened,
                    open_detected_after=opened - timedelta(seconds=30),
                    closed_at=closed,
                    close_detected_after=closed - timedelta(seconds=30),
                )
            )
    await open_after_baseline(sessions, clock, "10001")
    notifier = FakeNotifier()
    await Dispatcher(sessions, [notifier], clock=clock, precise_window=75).run_once()
    assert notifier.sent[0][0].usual_open_seconds == usual


async def test_an_alert_still_goes_out_if_the_estimate_fails(sessions, monkeypatch) -> None:
    async def broken(*args, **kwargs):
        raise RuntimeError("query failed")

    monkeypatch.setattr("rusnipez.services.alerts.usual_open_seconds", broken)
    await seed_sections(sessions, "10001")
    user = await new_user(sessions, "1001")
    await add(sessions, user, "10001")
    clock = Clock()
    await open_after_baseline(sessions, clock, "10001")
    notifier = FakeNotifier()
    assert await Dispatcher(sessions, [notifier], clock=clock, precise_window=75).run_once() == 1
    assert notifier.sent[0][0].usual_open_seconds is None
