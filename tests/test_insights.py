"""GET /api/v1/terms/{term}/insights: openings and open durations by Eastern period."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from rusnipez.db.models import Opening, Poll, TermRow
from rusnipez.services.catalog import ensure_terms
from rusnipez.soc.term import Term
from tests.conftest import T0

TRACKING = datetime(2026, 11, 14, 15, 0, tzinfo=UTC)  # Saturday 10:00 AM Eastern
AS_OF = T0 + timedelta(minutes=5)  # Monday 9:05 AM Eastern; now is 9:10


def opening(
    at: datetime,
    *,
    detect_gap: float | None = 30,
    open_for: float | None = None,
    close_gap: float = 30,
    term: str = "12027",
    index: str = "10001",
) -> Opening:
    """One opening detected ``detect_gap`` seconds after the previous check
    (None for a baseline), closed ``open_for`` seconds later (None: still open)."""
    closed = at + timedelta(seconds=open_for) if open_for is not None else None
    return Opening(
        term=term,
        index=index,
        opened_at=at,
        open_detected_after=at - timedelta(seconds=detect_gap) if detect_gap is not None else None,
        closed_at=closed,
        close_detected_after=closed - timedelta(seconds=close_gap) if closed else None,
    )


async def seed(sessions) -> None:
    async with sessions.begin() as session:
        await session.execute(
            update(TermRow).where(TermRow.code == "12027").values(tracking_started_at=TRACKING)
        )
        session.add(
            Poll(term="12027", started_at=AS_OF, finished_at=AS_OF, status="ok", opened=0, closed=0)
        )
        # A later failed check does not move "as of".
        session.add(
            Poll(
                term="12027",
                started_at=AS_OF,
                finished_at=AS_OF + timedelta(minutes=1),
                status="error",
            )
        )
        session.add_all(
            [
                # Saturday 11:00 AM Eastern, gone in 45 s.
                opening(datetime(2026, 11, 14, 16, 0, tzinfo=UTC), open_for=45),
                # Sunday 03:30 UTC is still Saturday, 10:30 PM Eastern. Open 615 s.
                opening(datetime(2026, 11, 15, 3, 30, tzinfo=UTC), open_for=615, index="10002"),
                # Monday 8:00 AM Eastern, still open at 9:05.
                opening(datetime(2026, 11, 16, 13, 0, tzinfo=UTC), index="10003"),
                # Open when tracking began: never an opening.
                opening(datetime(2026, 11, 16, 13, 30, tzinfo=UTC), detect_gap=None, index="1"),
                # Detected ten minutes after the previous check: counted, not timed.
                opening(
                    datetime(2026, 11, 16, 13, 40, tzinfo=UTC),
                    detect_gap=600,
                    open_for=120,
                    index="10004",
                ),
                # After "as of": not seen yet.
                opening(AS_OF + timedelta(seconds=30), index="10005"),
                # The other term never mixes in.
                opening(datetime(2026, 11, 16, 13, 0, tzinfo=UTC), open_for=10, term="02027"),
            ]
        )


def gone(*shares: tuple[int, float | None, int]) -> list[dict]:
    return [{"seconds": s, "share": share, "samples": n} for s, share, n in shares]


async def test_daily_insights(api, sessions) -> None:
    await seed(sessions)
    response = await api.get("/api/v1/terms/12027/insights?period=day")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=120, s-maxage=300"
    body = response.json()
    assert body["term"] == "12027"
    assert body["period"] == "day"
    assert body["timezone"] == "America/New_York"
    assert body["finished"] is False
    assert body["asOf"] == "2026-11-16T14:05:00Z"
    assert body["trackingSince"] == "2026-11-14T15:00:00Z"

    # Eastern midnights; Sunday had no openings but still has a bucket.
    assert body["buckets"] == [
        {
            "start": "2026-11-14T05:00:00Z",
            "openings": 2,
            "medianOpenSeconds": 330,
            "timedClosures": 2,
        },
        {
            "start": "2026-11-15T05:00:00Z",
            "openings": 0,
            "medianOpenSeconds": None,
            "timedClosures": 0,
        },
        {
            "start": "2026-11-16T05:00:00Z",
            "openings": 2,
            "medianOpenSeconds": None,
            "timedClosures": 0,
        },
    ]

    # Today: the open seat has been open over 30 minutes; the late-detected one
    # is counted but not timed.
    assert body["current"] == {
        "start": "2026-11-16T05:00:00Z",
        "end": "2026-11-17T05:00:00Z",
        "openings": 2,
        "medianOpenSeconds": None,
        "openSecondsP25": None,
        "openSecondsP75": None,
        "timedClosures": 0,
        "goneWithin": gone((60, 0.0, 1), (300, 0.0, 1), (1800, 0.0, 1)),
    }
    assert body["previous"]["start"] == "2026-11-15T05:00:00Z"
    assert body["previous"]["openings"] == 0
    assert body["previous"]["goneWithin"] == gone((60, None, 0), (300, None, 0), (1800, None, 0))

    overall = body["overall"]
    assert overall["start"] is None and overall["end"] is None
    assert overall["openings"] == 4
    assert overall["timedClosures"] == 2
    assert overall["medianOpenSeconds"] == 330
    assert overall["openSecondsP25"] == round(45 + 0.25 * 570)
    assert overall["openSecondsP75"] == round(45 + 0.75 * 570)
    # 45 s is gone within a minute; 615 s was still open at its check before
    # 10 minutes, so it counts as staying past 1 and 5 minutes.
    assert overall["goneWithin"] == gone((60, 0.3333, 3), (300, 0.3333, 3), (1800, 0.6667, 3))

    week = body["openingsByWeekdayHour"]
    assert len(week) == 7 and all(len(day) == 24 for day in week)
    assert week[5][11] == 1 and week[5][22] == 1 and week[0][8] == 1
    assert sum(map(sum, week)) == 3


async def test_weekly_and_monthly_insights(api, sessions) -> None:
    await seed(sessions)
    week = (await api.get("/api/v1/terms/12027/insights?period=week")).json()
    # Weeks start on Monday.
    assert [b["start"] for b in week["buckets"]] == ["2026-11-09T05:00:00Z", "2026-11-16T05:00:00Z"]
    assert [b["openings"] for b in week["buckets"]] == [2, 2]
    assert week["current"]["end"] == "2026-11-23T05:00:00Z"
    assert week["previous"]["start"] == "2026-11-09T05:00:00Z"
    assert week["previous"]["openings"] == 2

    month = (await api.get("/api/v1/terms/12027/insights?period=month")).json()
    # November 1 began in daylight time, before the clocks changed at 2 AM.
    assert month["buckets"] == [
        {
            "start": "2026-11-01T04:00:00Z",
            "openings": 4,
            "medianOpenSeconds": 330,
            "timedClosures": 2,
        }
    ]
    assert month["current"]["end"] == "2026-12-01T05:00:00Z"
    # Tracking began this month, so there is nothing before it to compare.
    assert month["previous"] is None


async def test_insights_for_a_term_with_no_data(api) -> None:
    body = (await api.get("/api/v1/terms/02027/insights")).json()
    assert body["period"] == "day"
    assert body["trackingSince"] is None
    assert body["asOf"] == "2026-11-16T14:10:00Z"
    assert body["buckets"] == []
    assert body["previous"] is None
    assert body["current"]["openings"] == 0
    assert body["overall"]["medianOpenSeconds"] is None
    assert body["openingsByWeekdayHour"] == [[0] * 24 for _ in range(7)]


async def test_finished_terms_stay_available_and_cache_for_days(api, sessions) -> None:
    ended = datetime(2026, 9, 1, 16, 0, tzinfo=UTC)
    async with sessions.begin() as session:
        await ensure_terms(session, [Term.parse("72026")])
        await session.execute(
            update(TermRow)
            .where(TermRow.code == "72026")
            .values(tracking_started_at=ended - timedelta(days=2))
        )
        session.add(
            Poll(term="72026", started_at=ended, finished_at=ended, status="ok", opened=0, closed=0)
        )
        session.add(opening(ended - timedelta(hours=3), open_for=60, term="72026"))
    response = await api.get("/api/v1/terms/72026/insights")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=86400, s-maxage=604800"
    body = response.json()
    assert body["finished"] is True
    # Anchored at the term's last check, not today.
    assert body["asOf"] == "2026-09-01T16:00:00Z"
    assert body["current"]["start"] == "2026-09-01T04:00:00Z"
    assert body["current"]["openings"] == 1
    assert len(body["buckets"]) == 3

    # Other endpoints still only serve the terms being checked.
    assert (await api.get("/api/v1/terms/72026/stats")).status_code == 404


async def test_insights_reject_unknown_terms_and_periods(api) -> None:
    assert (await api.get("/api/v1/terms/12099/insights")).status_code == 404
    assert (await api.get("/api/v1/terms/12027/insights?period=year")).status_code == 422


def test_periods_follow_eastern_wall_clock() -> None:
    from rusnipez.services.reports import from_eastern, next_period, period_start

    sunday = datetime(2026, 11, 1, 23, 0)
    assert period_start(sunday, "week") == datetime(2026, 10, 26)
    assert period_start(sunday, "month") == datetime(2026, 11, 1)
    assert next_period(datetime(2026, 12, 1), "month") == datetime(2027, 1, 1)
    # The day the clocks change is 25 hours long.
    day = datetime(2026, 11, 1)
    assert from_eastern(next_period(day, "day")) - from_eastern(day) == timedelta(hours=25)


async def seed_contested(sessions) -> None:
    from rusnipez.services.catalog import store_catalog
    from tests.conftest import course

    await seed(sessions)
    await store_catalog(
        sessions,
        Term.parse("12027"),
        "NB",
        [
            course("01:198:111", "INTRO COMPUTER SCI", ("10001", "01"), ("10002", "02")),
            course("01:355:101", "COLLEGE WRITING", ("10003", "01")),
        ],
    )
    async with sessions.begin() as session:
        # 10001 also opens three times on Monday morning, gone in 30-50 s.
        session.add_all(
            opening(datetime(2026, 11, 16, 13, minute, tzinfo=UTC), open_for=seconds)
            for minute, seconds in ((10, 30), (20, 40), (30, 50))
        )


def ranked(rows: list[dict]) -> list[tuple[str, int]]:
    return [(row["index"], row["openings"]) for row in rows]


async def test_contested_over_the_whole_term(api, sessions) -> None:
    await seed_contested(sessions)
    response = await api.get("/api/v1/terms/12027/insights/contested")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=120, s-maxage=300"
    body = response.json()
    assert body["span"] == "term" and body["start"] is None
    # 10004 opened but was never cataloged, so it has no name to show.
    assert ranked(body["mostOpenings"]) == [("10001", 4), ("10002", 1), ("10003", 1)]
    top = body["mostOpenings"][0]
    assert top == {
        "index": "10001",
        "courseCode": "01:198:111",
        "courseTitle": "INTRO COMPUTER SCI",
        "sectionNumber": "01",
        "campus": "NB",
        "openings": 4,
        "medianOpenSeconds": round(42.5),
        "timedClosures": 4,
    }
    # Only 10001 has the three timed closures needed to rank as fastest.
    assert ranked(body["fastest"]) == [("10001", 4)]
    assert [(c["courseCode"], c["openings"], c["sections"]) for c in body["courses"]] == [
        ("01:198:111", 5, 2),
        ("01:355:101", 1, 1),
    ]
    assert body["subjects"] == [
        {"code": "198", "name": "Test Subject", "openings": 5},
        {"code": "355", "name": "Test Subject", "openings": 1},
    ]
    assert body["campuses"] == [{"code": "NB", "openings": 6}]


async def test_contested_this_period_and_filters(api, sessions) -> None:
    await seed_contested(sessions)
    today = (await api.get("/api/v1/terms/12027/insights/contested?span=period")).json()
    assert today["start"] == "2026-11-16T05:00:00Z"
    assert ranked(today["mostOpenings"]) == [("10001", 3), ("10003", 1)]

    writing = (await api.get("/api/v1/terms/12027/insights/contested?subject=355")).json()
    assert ranked(writing["mostOpenings"]) == [("10003", 1)]
    # Subject choices ignore the subject filter, so the others stay selectable.
    assert [s["code"] for s in writing["subjects"]] == ["198", "355"]
    assert writing["campuses"] == [{"code": "NB", "openings": 1}]

    newark = (await api.get("/api/v1/terms/12027/insights/contested?campus=NK")).json()
    assert newark["mostOpenings"] == [] and newark["courses"] == [] and newark["subjects"] == []
    assert newark["campuses"] == [{"code": "NB", "openings": 6}]


async def test_contested_rejects_bad_filters(api) -> None:
    base = "/api/v1/terms/12027/insights/contested"
    assert (await api.get(f"{base}?campus=XX")).status_code == 422
    assert (await api.get(f"{base}?subject=19")).status_code == 422
    assert (await api.get(f"{base}?span=year")).status_code == 422
    assert (await api.get("/api/v1/terms/12099/insights/contested")).status_code == 404
