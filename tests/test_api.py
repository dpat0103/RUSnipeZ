from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import insert

from rusnipez.api import routes
from rusnipez.db.models import Opening, Poll
from rusnipez.services import watches
from rusnipez.services.catalog import store_catalog
from rusnipez.services.poller import TermPoller
from rusnipez.settings import Settings
from rusnipez.soc.term import Term
from tests.conftest import T0, TERMS, Clock, FakeSoc, course

SPRING = Term.parse("12027")
COURSES = [
    course("01:198:111", "INTRO COMPUTER SCI", ("10001", "01"), ("10002", "02")),
    course("01:355:101", "COLLEGE WRITING", ("10003", "01")),
]


async def seed(sessions) -> None:
    """Catalog plus three polls: 10001 open from the start, 10002 opens, then closes."""
    await store_catalog(sessions, SPRING, "NB", COURSES)
    clock = Clock()
    soc = FakeSoc({"10001"}, {"10001", "10002"}, {"10001"})
    poller = TermPoller(sessions, soc, SPRING, Settings(), clock=clock)  # type: ignore[arg-type]
    for _ in range(3):
        await poller.poll_once()
        clock.advance()


async def test_health(api) -> None:
    response = await api.get("/api/health")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"status": "ok", "alerts": {"due": 0, "oldestDueSeconds": None}}


async def test_meta_lists_active_terms_in_priority_order(api, sessions) -> None:
    await seed(sessions)
    body = (await api.get("/api/v1/meta")).json()
    assert body["defaultTerm"] == "12027"
    assert body["pollSeconds"] == 30
    assert body["rules"] == {
        "changeGuardSeconds": 600,
        "changeGuardMinimum": 10,
        "changeGuardRatio": 0.02,
        "watchLimit": 15,
        "minAccountAgeDays": 7,
        "catalogRefreshHours": 6,
        "pollLogRetentionDays": 14,
    }
    spring, winter = body["terms"]
    assert spring["code"] == "12027" and spring["name"] == "Spring 2027"
    assert spring["openCount"] == 1
    assert spring["catalogs"][0]["campus"] == "NB" and spring["catalogs"][0]["sections"] == 3
    assert spring["lastPollAt"] == "2026-11-16T14:01:00Z"
    assert winter == {
        "code": "02027",
        "name": "Winter 2027",
        "catalogs": [],
        "lastPollAt": None,
        "openCount": 0,
    }
    assert body["pastTerms"] == []


async def test_meta_lists_past_terms_newest_first(api, sessions) -> None:
    from sqlalchemy import update

    from rusnipez.db.models import TermRow
    from rusnipez.services.catalog import ensure_terms

    async with sessions.begin() as session:
        await ensure_terms(session, [Term.parse("72026"), Term.parse("92026"), Term.parse("12026")])
        for code, started in (
            ("72026", T0 - timedelta(days=200)),
            ("92026", T0 - timedelta(days=90)),
        ):
            await session.execute(
                update(TermRow).where(TermRow.code == code).values(tracking_started_at=started)
            )
    body = (await api.get("/api/v1/meta")).json()
    # 12026 was never tracked, so it has nothing to show.
    assert [(t["code"], t["name"]) for t in body["pastTerms"]] == [
        ("92026", "Fall 2026"),
        ("72026", "Summer 2026"),
    ]
    assert [t["code"] for t in body["terms"]] == ["12027", "02027"]


async def test_meta_keeps_trusted_data_time_when_a_check_is_held(api, sessions) -> None:
    await seed(sessions)
    held_at = T0 + timedelta(minutes=2)
    async with sessions.begin() as session:
        session.add(
            Poll(
                term="12027",
                started_at=held_at,
                finished_at=held_at,
                status="held",
                opened=0,
                closed=0,
            )
        )
        session.add(
            Poll(
                term="12027",
                started_at=held_at,
                finished_at=held_at + timedelta(minutes=1),
                status="error",
            )
        )
    response = await api.get("/api/v1/meta")
    assert response.headers["cache-control"] == routes.META
    assert response.json()["terms"][0]["lastPollAt"] == "2026-11-16T14:01:00Z"
    stats = (await api.get("/api/v1/terms/12027/stats")).json()
    assert stats["checks24h"] == 4  # held response still counts, error does not
    assert stats["lastPollAt"] == "2026-11-16T14:02:00Z"


async def test_open_sections(api, sessions) -> None:
    await seed(sessions)
    response = await api.get("/api/v1/terms/12027/open")
    assert response.headers["cache-control"] == routes.LIVE
    assert response.json() == {
        "term": "12027",
        "observedAt": "2026-11-16T14:01:00Z",
        "indexes": ["10001"],
    }


async def test_events_are_newest_first_with_section_details(api, sessions) -> None:
    await seed(sessions)
    events = (await api.get("/api/v1/terms/12027/events")).json()["events"]
    assert [(e["kind"], e["index"], e["at"]) for e in events] == [
        ("closed", "10002", "2026-11-16T14:01:00Z"),
        ("opened", "10002", "2026-11-16T14:00:30Z"),
    ]
    assert events[0]["courseTitle"] == "INTRO COMPUTER SCI"
    assert events[0]["sectionNumber"] == "02"
    assert events[0]["campus"] == "NB"
    assert all(e["precise"] for e in events)


async def test_events_limit_is_validated(api) -> None:
    assert (await api.get("/api/v1/terms/12027/events?limit=0")).status_code == 422
    assert (await api.get("/api/v1/terms/12027/events?limit=201")).status_code == 422


async def test_history_summary(api, sessions) -> None:
    await seed(sessions)
    body = (await api.get("/api/v1/terms/12027/history")).json()
    # 10001 is open now and has no observed openings, so the open set covers it.
    assert body["sections"] == {
        "10002": {"lastSeenOpen": "2026-11-16T14:00:30Z", "openings7d": 1},
    }


async def test_section_history_for_observed_openings(api, sessions) -> None:
    await seed(sessions)
    body = (await api.get("/api/v1/terms/12027/sections/10002")).json()
    assert body["courseCode"] == "01:198:111"
    assert body["instructors"] == "DOE, JANE"
    assert body["openNow"] is False
    assert body["openSince"] is None
    assert body["lastOpenedAt"] == "2026-11-16T14:00:30Z"
    assert body["lastSeenOpenAt"] == "2026-11-16T14:00:30Z"
    assert body["openings7d"] == 1 and body["openings30d"] == 1
    assert body["medianOpenSeconds"] == 30
    assert body["openingsByHour"][9] == 1 and sum(body["openingsByHour"]) == 1
    assert body["recent"] == [
        {
            "openedAt": "2026-11-16T14:00:30Z",
            "closedAt": "2026-11-16T14:01:00Z",
            "openedPrecise": True,
        }
    ]


async def test_section_open_since_tracking_began_has_no_known_start(api, sessions) -> None:
    await seed(sessions)
    body = (await api.get("/api/v1/terms/12027/sections/10001")).json()
    assert body["openNow"] is True
    assert body["openSince"] is None  # it was already open on the first poll
    assert body["lastOpenedAt"] is None
    assert body["openings7d"] == 0


async def test_section_never_seen_open(api, sessions) -> None:
    await seed(sessions)
    body = (await api.get("/api/v1/terms/12027/sections/10003")).json()
    assert body["openNow"] is False
    assert body["lastSeenOpenAt"] is None
    assert body["medianOpenSeconds"] is None
    assert body["recent"] == []


async def test_imprecise_openings_are_excluded_from_timing_stats(api, sessions) -> None:
    await store_catalog(sessions, SPRING, "NB", COURSES)
    async with sessions.begin() as session:
        await session.execute(
            insert(Opening),
            [
                {  # detected after a two-hour outage: when it opened is unknown
                    "term": "12027",
                    "index": "10003",
                    "opened_at": T0,
                    "open_detected_after": T0 - timedelta(hours=2),
                    "closed_at": T0 + timedelta(minutes=5),
                    "close_detected_after": T0 + timedelta(minutes=4, seconds=30),
                }
            ],
        )
    body = (await api.get("/api/v1/terms/12027/sections/10003")).json()
    assert body["openings7d"] == 1
    assert body["medianOpenSeconds"] is None
    assert sum(body["openingsByHour"]) == 0
    assert body["recent"][0]["openedPrecise"] is False


async def test_unknown_section_and_term(api, sessions) -> None:
    await seed(sessions)
    assert (await api.get("/api/v1/terms/12027/sections/99999")).status_code == 404
    assert (await api.get("/api/v1/terms/92026/open")).status_code == 404
    assert (await api.get("/api/v1/terms/abc/open")).status_code == 422
    assert (await api.get("/api/v1/terms/12027/sections/1234")).status_code == 422


async def test_catalog_is_served_gzipped_with_etag(api, sessions) -> None:
    await store_catalog(sessions, SPRING, "NB", COURSES)
    response = await api.get("/api/v1/terms/12027/catalogs/NB")
    assert response.status_code == 200
    assert response.headers["content-encoding"] == "gzip"
    assert response.headers["cache-control"] == routes.CATALOG
    assert response.json()["meta"]["counts"]["sections"] == 3  # httpx decompresses

    etag = response.headers["etag"]
    cached = await api.get("/api/v1/terms/12027/catalogs/NB", headers={"If-None-Match": etag})
    assert cached.status_code == 304 and cached.content == b""


async def test_catalog_without_gzip_support(api, sessions) -> None:
    await store_catalog(sessions, SPRING, "NB", COURSES)
    response = await api.get(
        "/api/v1/terms/12027/catalogs/NB", headers={"Accept-Encoding": "identity"}
    )
    assert "content-encoding" not in response.headers
    assert json.loads(response.content)["meta"]["campus"] == "NB"
    assert response.content.startswith(b"{")


async def test_missing_catalog_and_bad_campus(api) -> None:
    assert (await api.get("/api/v1/terms/12027/catalogs/NB")).status_code == 404
    assert (await api.get("/api/v1/terms/12027/catalogs/XX")).status_code == 422


async def test_stats(api, sessions) -> None:
    await seed(sessions)
    body = (await api.get("/api/v1/stats")).json()
    assert body["sectionsTracked"] == 3
    assert body["openNow"] == 1
    assert body["openings24h"] == 1
    assert body["openingsTotal"] == 1
    # 10002 was seen open by one check and closed by the next.
    assert body["medianOpenSeconds7d"] == 30
    assert body["medianOpenSamples7d"] == 1
    assert body["openObservedAt"] == "2026-11-16T14:01:00Z"
    assert body["checks24h"] == 3
    assert body["lastPollAt"] == "2026-11-16T14:01:00Z"
    assert body["trackingSince"] == "2026-11-16T14:00:00Z"
    # Polls covered 2 of the 11 minutes since tracking began (14:00 to 14:10).
    assert body["uptime24h"] == round(2 / 11, 4)


async def test_stats_with_no_data(api) -> None:
    body = (await api.get("/api/v1/stats")).json()
    assert body == {
        "sectionsTracked": 0,
        "openNow": 0,
        "openings24h": 0,
        "openingsTotal": 0,
        "medianOpenSeconds7d": None,
        "medianOpenSamples7d": 0,
        "openObservedAt": None,
        "checks24h": 0,
        "uptime24h": None,
        "lastPollAt": None,
        "trackingSince": None,
        "alertsSentTotal": 0,
        "alertsSent24h": 0,
        "medianAlertSeconds7d": None,
        "gotInTotal": 0,
    }


async def test_stats_count_alerts_and_their_speed(api, sessions) -> None:
    from rusnipez.db.models import Alert, User, Watch

    async with sessions.begin() as session:
        user = User()
        session.add(user)
        await session.flush()
        watch = Watch(user_id=user.id, term="12027", index="10001")
        session.add(watch)
        await session.flush()
        for n, (delay, action) in enumerate([(1.0, "got_in"), (3.0, None), (2.0, None)]):
            opened = T0 + timedelta(minutes=n)
            opening = Opening(term="12027", index="10001", opened_at=opened, closed_at=opened)
            session.add(opening)
            await session.flush()
            session.add(
                Alert(
                    watch_id=watch.id,
                    opening_id=opening.id,
                    status="sent",
                    sent_at=opened + timedelta(seconds=delay),
                    action=action,
                )
            )
        session.add(Alert(watch_id=None, opening_id=opening.id, status="failed"))
    body = (await api.get("/api/v1/stats")).json()
    assert body["alertsSentTotal"] == 3
    assert body["alertsSent24h"] == 3
    assert body["medianAlertSeconds7d"] == 2.0
    assert body["gotInTotal"] == 1


async def test_large_responses_are_compressed_once(api, sessions) -> None:
    await store_catalog(sessions, SPRING, "NB", COURSES)
    async with sessions.begin() as session:
        await session.execute(
            insert(Opening),
            [{"term": "12027", "index": f"{n:05d}", "opened_at": T0} for n in range(300)],
        )
    response = await api.get("/api/v1/terms/12027/open")
    assert response.headers["content-encoding"] == "gzip"
    assert len(response.json()["indexes"]) == 300
    catalog = await api.get("/api/v1/terms/12027/catalogs/NB")
    assert catalog.json()["meta"]["campus"] == "NB"  # pre-gzipped, not gzipped twice


async def test_openapi_docs_are_published(api) -> None:
    schema = (await api.get("/api/openapi.json")).json()
    assert "/api/v1/terms/{term}/sections/{index}" in schema["paths"]


async def test_prune_keeps_latest_successful_poll(sessions) -> None:
    from rusnipez.services.reports import prune_polls

    old = datetime(2026, 1, 1, tzinfo=UTC)
    async with sessions.begin() as session:
        await session.execute(
            insert(Poll),
            [
                {"term": "12027", "started_at": old, "finished_at": old, "status": "ok"},
                {"term": "12027", "started_at": old, "finished_at": old, "status": "ok"},
                {"term": "12027", "started_at": old, "finished_at": old, "status": "error"},
            ],
        )
        removed = await prune_polls(session, datetime(2026, 2, 1, tzinfo=UTC))
    assert removed == 2


async def test_a_section_dropped_from_the_catalog_keeps_its_history(api, sessions) -> None:
    # 10002 opened and closed, then Rutgers stopped listing it (a cancellation).
    await seed(sessions)
    remaining = [
        course("01:198:111", "INTRO COMPUTER SCI", ("10001", "01")),
        course("01:355:101", "COLLEGE WRITING", ("10003", "01")),
    ]
    await store_catalog(sessions, SPRING, "NB", remaining)

    events = (await api.get("/api/v1/terms/12027/events")).json()["events"]
    dropped = [e for e in events if e["index"] == "10002"]
    assert dropped and all(e["courseTitle"] for e in dropped)

    section = (await api.get("/api/v1/terms/12027/sections/10002")).json()
    assert section["courseCode"] is not None and section["removedAt"] is not None
    assert (await api.get("/api/v1/terms/12027/sections/10001")).json()["removedAt"] is None

    assert (await api.get("/api/v1/terms/12027/stats")).json()["sectionsTracked"] == 2

    async with sessions() as session:
        assert "10002" not in [m.index for m in await watches.find_sections(session, TERMS, "1000")]
        assert not await watches.section_known(session, "12027", "10002")
        assert await watches.resolve_section(session, TERMS, "10002") is None
        # /lastopen and /remove still find it.
        assert await watches.resolve_section(session, TERMS, "10002", include_removed=True) == (
            "12027",
            "10002",
        )
        _, sections = await watches.course_sections(session, "12027", "01:198:111")
        assert [s.index for s in sections] == ["10001"]
        assert await watches.find_courses(session, TERMS, "computer") == [
            ("12027", "01:198:111", "INTRO COMPUTER SCI")
        ]
