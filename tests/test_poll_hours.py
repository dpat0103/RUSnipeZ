"""Hourly poll totals: what they count, and that pruning never loses them."""

from datetime import timedelta

from sqlalchemy import func, insert, select

from rusnipez.db.models import Poll, PollHour
from rusnipez.services.reports import roll_up_and_prune, roll_up_polls, service_stats
from tests.conftest import T0

HOUR = timedelta(hours=1)


def poll(term: str, seconds: float, status: str = "ok", opened: int = 0, closed: int = 0):
    at = T0 + timedelta(seconds=seconds)
    return {
        "term": term,
        "started_at": at - timedelta(seconds=1),
        "finished_at": at,
        "status": status,
        "opened": opened,
        "closed": closed,
    }


async def hours(sessions) -> dict[tuple[str, int], tuple[int, ...]]:
    """poll_hours as {(term, hours after T0): (checks, held, errors, minutes, opened, closed)}."""
    async with sessions() as session:
        rows = await session.scalars(select(PollHour))
        return {
            (row.term, int((row.hour - T0) / HOUR)): (
                row.checks,
                row.held,
                row.errors,
                row.covered_minutes,
                row.opened,
                row.closed,
            )
            for row in rows
        }


async def test_hourly_totals_count_like_the_live_stats(sessions):
    async with sessions.begin() as session:
        await session.execute(
            insert(Poll),
            [
                poll("12027", 0, opened=2),
                poll("12027", 30, closed=1),
                # A held poll reached Rutgers, but its changes were not applied.
                poll("12027", 45, "held", opened=50),
                poll("12027", 60, "error"),
                poll("12027", 90),
                poll("02027", 5),
                # The next hour is still in progress at `until`.
                poll("12027", 3600 + 10),
            ],
        )
        await roll_up_polls(session, final_from=T0 - 24 * HOUR, until=T0 + HOUR)
    assert await hours(sessions) == {
        # 4 checks (error excluded) over 2 distinct minutes; only ok polls' changes.
        ("12027", 0): (4, 1, 1, 2, 2, 1),
        ("02027", 0): (1, 0, 0, 1, 0, 0),
    }

    # Same rule as the Live page's checks figure for that window.
    async with sessions() as session:
        stats = await service_stats(
            session, ["12027"], T0 + HOUR - timedelta(seconds=1), precise_window=90
        )
    assert stats["checks_24h"] == 4

    # A poll that lands in an hour after it was recorded is picked up next time.
    async with sessions.begin() as session:
        await session.execute(insert(Poll), [poll("12027", 3599)])
        await roll_up_polls(session, final_from=T0 - 24 * HOUR, until=T0 + 2 * HOUR)
    totals = await hours(sessions)
    assert totals[("12027", 0)] == (5, 1, 1, 3, 2, 1)
    assert totals[("12027", 1)] == (1, 0, 0, 1, 0, 0)


async def test_pruning_keeps_every_hour_it_deletes(sessions):
    async with sessions.begin() as session:
        await session.execute(
            insert(Poll),
            [
                poll("12027", 0),
                poll("12027", 30),
                poll("12027", 60),
                poll("12027", 20 * 86400, "error"),
            ],
        )
    now = T0 + timedelta(days=20, minutes=30)
    async with sessions.begin() as session:
        await roll_up_and_prune(session, now, retention_days=14)
    assert await hours(sessions) == {("12027", 0): (3, 0, 0, 2, 0, 0)}

    # The term's latest successful poll survives pruning on purpose; rolling up
    # again must not replace the full hour with that single poll.
    async with sessions() as session:
        left = await session.scalar(select(func.count()).select_from(Poll))
    assert left == 2  # the kept ok poll and the recent error
    async with sessions.begin() as session:
        await roll_up_and_prune(session, now + timedelta(days=1), retention_days=14)
    totals = await hours(sessions)
    assert totals[("12027", 0)] == (3, 0, 0, 2, 0, 0)
    assert totals[("12027", 20 * 24)] == (0, 0, 1, 0, 0, 0)


async def test_the_cutoff_hour_is_kept_whole(sessions):
    # Retention ends at 14:30, mid-hour. The 14:00 hour must stay until all of it
    # is past retention, or a later roll-up would see only part of it.
    async with sessions.begin() as session:
        await session.execute(insert(Poll), [poll("12027", 10), poll("12027", 2400)])
    async with sessions.begin() as session:
        removed = await roll_up_and_prune(
            session, T0 + timedelta(days=14, minutes=30), retention_days=14
        )
    assert removed == 0
    assert (await hours(sessions))[("12027", 0)] == (2, 0, 0, 2, 0, 0)
