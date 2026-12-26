"""Read-side queries: open sets, live events, section history, service stats
and insights.

Every query takes ``now`` explicitly so results are deterministic under test.
An opening counts as *observed* only when a previous poll saw the section
closed (``open_detected_after IS NOT NULL``); sections already open when
tracking began never count as openings.
"""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import bindparam, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from rusnipez.db.models import Catalog, Opening, Poll, Section, TermRow

OBSERVED = "open_detected_after IS NOT NULL"


def _window(seconds: float) -> str:
    return f"make_interval(secs => {float(seconds)})"


@dataclass(frozen=True, slots=True)
class OpenSet:
    observed_at: datetime | None
    indexes: list[str]


async def open_set(session: AsyncSession, term: str) -> OpenSet:
    indexes = await session.scalars(
        select(Opening.index)
        .where(Opening.term == term, Opening.closed_at.is_(None))
        .order_by(Opening.index)
    )
    observed_at = await session.scalar(
        select(func.max(Poll.finished_at)).where(Poll.term == term, Poll.status == "ok")
    )
    return OpenSet(observed_at, list(indexes))


async def recent_events(
    session: AsyncSession, term: str, *, limit: int, precise_window: float
) -> list[dict]:
    window = _window(precise_window)
    rows = await session.execute(
        text(f"""
            WITH events AS (
                (SELECT 'opened' AS kind, index, opened_at AS at,
                        opened_at - open_detected_after <= {window} AS precise
                   FROM openings
                  WHERE term = :term AND {OBSERVED}
                  ORDER BY opened_at DESC, index LIMIT :limit)
                UNION ALL
                (SELECT 'closed' AS kind, index, closed_at AS at,
                        closed_at - close_detected_after <= {window} AS precise
                   FROM openings
                  WHERE term = :term AND closed_at IS NOT NULL
                        AND close_detected_after IS NOT NULL
                  ORDER BY closed_at DESC, index LIMIT :limit)
            )
            SELECT e.kind, e.index, e.at, e.precise, s.campus, s.course_code,
                   s.course_title, s.section_number
              FROM events e
              LEFT JOIN sections s ON s.term = :term AND s.index = e.index
             ORDER BY e.at DESC, e.kind DESC, e.index
             LIMIT :limit
        """),
        {"term": term, "limit": limit},
    )
    return [dict(row._mapping) for row in rows]


async def history_summary(session: AsyncSession, term: str, now: datetime) -> dict[str, dict]:
    """Last time each section was seen open, and observed openings in 7 days.

    Sections open right now with no recent openings are omitted: the open set
    already says everything about them, and there are thousands.
    """
    rows = await session.execute(
        text(f"""
            SELECT index,
                   max(CASE WHEN closed_at IS NULL THEN CAST(:now AS timestamptz)
                            ELSE coalesce(close_detected_after, opened_at) END) AS last_seen_open,
                   count(*) FILTER (WHERE {OBSERVED} AND opened_at >= :week_ago) AS openings_7d
              FROM openings
             WHERE term = :term
             GROUP BY index
            HAVING NOT bool_or(closed_at IS NULL)
                   OR count(*) FILTER (WHERE {OBSERVED} AND opened_at >= :week_ago) > 0
        """),
        {"term": term, "now": now, "week_ago": now - timedelta(days=7)},
    )
    return {
        row.index: {"last_seen_open": row.last_seen_open, "openings_7d": row.openings_7d}
        for row in rows
    }


def _timed_closure(precise_window: float) -> str:
    """An opening whose start and end were both seen closely enough to time."""
    window = _window(precise_window)
    return (
        f"{OBSERVED} AND opened_at - open_detected_after <= {window} "
        f"AND closed_at IS NOT NULL AND close_detected_after IS NOT NULL "
        f"AND closed_at - close_detected_after <= {window}"
    )


async def usual_open_seconds(
    session: AsyncSession,
    sections: list[tuple[str, str]],
    now: datetime,
    *,
    precise_window: float,
) -> dict[tuple[str, str], int]:
    """The /lastopen median for several ``(term, index)`` at once. Sections with
    fewer than three timed closures are left out: too few to say "usually"."""
    rows = await session.execute(
        text(f"""
            SELECT term, index,
                   percentile_cont(0.5) WITHIN GROUP (
                       ORDER BY extract(epoch FROM closed_at - opened_at)
                   ) AS median
              FROM openings
             WHERE (term, index) IN (
                       SELECT * FROM unnest(CAST(:terms AS text[]), CAST(:indexes AS text[]))
                   )
               AND {_timed_closure(precise_window)} AND opened_at >= :month_ago
             GROUP BY term, index
            HAVING count(*) >= 3
        """),
        {
            "terms": [term for term, _ in sections],
            "indexes": [index for _, index in sections],
            "month_ago": now - timedelta(days=30),
        },
    )
    return {(row.term, row.index): round(row.median) for row in rows}


async def section_history(
    session: AsyncSession, term: str, index: str, now: datetime, *, precise_window: float
) -> dict:
    window = _window(precise_window)
    params = {
        "term": term,
        "index": index,
        "now": now,
        "week_ago": now - timedelta(days=7),
        "month_ago": now - timedelta(days=30),
    }
    summary = (
        await session.execute(
            text(f"""
                SELECT max(opened_at) FILTER (WHERE closed_at IS NULL) AS open_since,
                       bool_or(closed_at IS NULL AND {OBSERVED}) AS open_since_known,
                       max(opened_at) FILTER (WHERE {OBSERVED}) AS last_opened_at,
                       max(CASE WHEN closed_at IS NULL THEN CAST(:now AS timestamptz)
                                ELSE coalesce(close_detected_after, opened_at) END)
                           AS last_seen_open_at,
                       count(*) FILTER (WHERE {OBSERVED} AND opened_at >= :week_ago)
                           AS openings_7d,
                       count(*) FILTER (WHERE {OBSERVED} AND opened_at >= :month_ago)
                           AS openings_30d,
                       percentile_cont(0.5) WITHIN GROUP (
                           ORDER BY extract(epoch FROM closed_at - opened_at)
                       ) FILTER (WHERE {_timed_closure(precise_window)} AND opened_at >= :month_ago)
                           AS median_open_seconds
                  FROM openings
                 WHERE term = :term AND index = :index
            """),
            params,
        )
    ).one()

    hours = [0] * 24
    for row in await session.execute(
        text(f"""
            SELECT extract(hour FROM opened_at AT TIME ZONE 'America/New_York')::int AS hour,
                   count(*) AS openings
              FROM openings
             WHERE term = :term AND index = :index AND {OBSERVED}
                   AND opened_at - open_detected_after <= {window}
                   AND opened_at >= :month_ago
             GROUP BY hour
        """),
        params,
    ):
        hours[row.hour] = row.openings

    recent = await session.execute(
        text(f"""
            SELECT opened_at, closed_at,
                   coalesce({OBSERVED} AND opened_at - open_detected_after <= {window}, false)
                       AS opened_precise
              FROM openings
             WHERE term = :term AND index = :index
             ORDER BY opened_at DESC
             LIMIT 10
        """),
        params,
    )
    median = summary.median_open_seconds
    return {
        "open_now": summary.open_since is not None,
        "open_since": summary.open_since if summary.open_since_known else None,
        "last_opened_at": summary.last_opened_at,
        "last_seen_open_at": summary.last_seen_open_at,
        "openings_7d": summary.openings_7d,
        "openings_30d": summary.openings_30d,
        "median_open_seconds": round(median) if median is not None else None,
        "openings_by_hour": hours,
        "recent": [dict(row._mapping) for row in recent],
    }


async def section_info(session: AsyncSession, term: str, index: str) -> Section | None:
    return await session.get(Section, (term, index))


async def term_overview(session: AsyncSession, terms: list[str]) -> list[dict]:
    names = dict((await session.execute(select(TermRow.code, TermRow.name))).all())
    catalogs = await session.scalars(
        select(Catalog).where(Catalog.term.in_(terms)).order_by(Catalog.term, Catalog.campus)
    )
    by_term: dict[str, list[dict]] = {term: [] for term in terms}
    for catalog in catalogs:
        by_term[catalog.term].append(
            {
                "campus": catalog.campus,
                "courses": catalog.course_count,
                "sections": catalog.section_count,
                "generated_at": catalog.generated_at,
            }
        )
    last_polls = dict(
        (
            await session.execute(
                # The header describes seat-data freshness. A held response
                # counts as a check but does not update trusted availability.
                select(Poll.term, func.max(Poll.finished_at))
                .where(Poll.term.in_(terms), Poll.status == "ok")
                .group_by(Poll.term)
            )
        ).all()
    )
    open_counts = dict(
        (
            await session.execute(
                select(Opening.term, func.count())
                .where(Opening.term.in_(terms), Opening.closed_at.is_(None))
                .group_by(Opening.term)
            )
        ).all()
    )
    return [
        {
            "code": term,
            "name": names.get(term),
            "catalogs": by_term[term],
            "last_poll_at": last_polls.get(term),
            "open_count": open_counts.get(term, 0),
        }
        for term in terms
    ]


async def past_terms(session: AsyncSession, active: list[str]) -> list[dict]:
    """Terms tracked before but no longer checked, newest first."""
    rows = await session.execute(
        select(TermRow.code, TermRow.name, TermRow.tracking_started_at)
        .where(TermRow.code.not_in(active), TermRow.tracking_started_at.is_not(None))
        .order_by(TermRow.tracking_started_at.desc())
    )
    return [
        {"code": row.code, "name": row.name, "tracking_since": row.tracking_started_at}
        for row in rows
    ]


async def service_stats(
    session: AsyncSession, terms: list[str], now: datetime, *, precise_window: float
) -> dict:
    day_ago = now - timedelta(days=1)
    window = _window(precise_window)
    # Completed section-open intervals only, with both boundaries observed
    # within the precision window. Still-open intervals are right-censored;
    # they cannot be treated as completed lifetimes.
    completed = (
        f"{OBSERVED} AND opened_at - open_detected_after BETWEEN interval '0' AND {window} "
        f"AND close_detected_after IS NOT NULL AND closed_at IS NOT NULL "
        f"AND closed_at - close_detected_after BETWEEN interval '0' AND {window} "
        "AND closed_at >= opened_at AND closed_at > :week_ago AND closed_at <= :now"
    )
    in_terms = bindparam("terms", expanding=True)
    sections_tracked = await session.scalar(
        select(func.count())
        .select_from(Section)
        .where(Section.term.in_(terms), Section.removed_at.is_(None))
    )
    openings = (
        await session.execute(
            text(f"""
                SELECT count(*) FILTER (WHERE closed_at IS NULL) AS open_now,
                       count(*) FILTER (
                           WHERE {OBSERVED} AND opened_at > :day_ago AND opened_at <= :now
                       )
                           AS openings_24h,
                       count(*) FILTER (WHERE {OBSERVED}) AS openings_total,
                       percentile_cont(0.5) WITHIN GROUP (
                           ORDER BY extract(epoch FROM closed_at - opened_at)
                       ) FILTER (WHERE {completed}) AS median_open_seconds,
                       count(*) FILTER (WHERE {completed}) AS median_open_samples
                  FROM openings
                 WHERE term IN :terms
            """).bindparams(in_terms),
            {"terms": terms, "day_ago": day_ago, "week_ago": now - timedelta(days=7), "now": now},
        )
    ).one()
    # Uptime is the share of minutes in the last day (or since tracking began)
    # with at least one successful poll, averaged over terms. Checks count every
    # poll that got an answer from Rutgers, held ones included: only their
    # changes were held back. Each term is polled on its own, so checks are
    # counted per term and summed when several terms are asked for.
    coverage = await session.execute(
        text("""
            SELECT term,
                   count(DISTINCT date_trunc('minute', finished_at))
                       FILTER (WHERE status <> 'error' AND finished_at > :day_ago) AS covered,
                   count(*) FILTER (WHERE status <> 'error' AND finished_at > :day_ago)
                       AS checks,
                   min(finished_at) AS first_poll
              FROM polls
             WHERE term IN :terms AND finished_at <= :now
             GROUP BY term
        """).bindparams(in_terms),
        {"terms": terms, "day_ago": day_ago, "now": now},
    )
    ratios = []
    checks = 0
    for row in coverage:
        checks += row.checks
        start = max(row.first_poll, day_ago)
        minutes = max(1, int((now - start).total_seconds() // 60) + 1)
        ratios.append(min(1.0, row.covered / minutes))
    last_poll_at = await session.scalar(
        select(func.max(Poll.finished_at)).where(Poll.term.in_(terms), Poll.status != "error")
    )
    open_observed_at = await session.scalar(
        select(func.max(Poll.finished_at)).where(Poll.term.in_(terms), Poll.status == "ok")
    )
    # Lets clients say "since 6:08 PM" instead of "24 hours" while tracking is young.
    tracking_since = await session.scalar(
        select(func.min(TermRow.tracking_started_at)).where(TermRow.code.in_(terms))
    )
    alerts = await alert_stats(session, terms, now)
    return {
        "sections_tracked": sections_tracked or 0,
        "open_now": openings.open_now,
        "openings_24h": openings.openings_24h,
        "openings_total": openings.openings_total,
        "median_open_seconds_7d": (
            round(openings.median_open_seconds)
            if openings.median_open_seconds is not None
            else None
        ),
        "median_open_samples_7d": openings.median_open_samples,
        "open_observed_at": open_observed_at,
        "checks_24h": checks,
        "uptime_24h": round(sum(ratios) / len(ratios), 4) if ratios else None,
        "last_poll_at": last_poll_at,
        "tracking_since": tracking_since,
        **alerts,
    }


async def alert_stats(session: AsyncSession, terms: list[str], now: datetime) -> dict:
    """Alerts delivered, how fast, and how many people said they got in.

    Speed is measured from the check that saw the seat open to the alert
    arriving, so it is the bot's own delay; the seat itself opened up to one
    poll interval before that check."""
    row = (
        await session.execute(
            text("""
                SELECT count(*) FILTER (WHERE a.status = 'sent') AS sent_total,
                       count(*) FILTER (WHERE a.status = 'sent' AND a.sent_at >= :day_ago)
                           AS sent_24h,
                       percentile_cont(0.5) WITHIN GROUP (
                           ORDER BY extract(epoch FROM a.sent_at - o.opened_at)
                       ) FILTER (WHERE a.status = 'sent' AND a.sent_at >= :week_ago)
                           AS median_seconds,
                       count(*) FILTER (WHERE a.action = 'got_in') AS got_in_total
                  FROM alerts a
                  JOIN openings o ON o.id = a.opening_id
                 WHERE o.term IN :terms
            """).bindparams(bindparam("terms", expanding=True)),
            {
                "terms": terms,
                "day_ago": now - timedelta(days=1),
                "week_ago": now - timedelta(days=7),
            },
        )
    ).one()
    return {
        "alerts_sent_total": row.sent_total,
        "alerts_sent_24h": row.sent_24h,
        "median_alert_seconds_7d": (
            round(row.median_seconds, 1) if row.median_seconds is not None else None
        ),
        "got_in_total": row.got_in_total,
    }


LOCAL_TZ = "America/New_York"
EASTERN = ZoneInfo(LOCAL_TZ)
# Thresholds for "share of seats gone within", in seconds.
GONE_WITHIN = (60, 300, 1800)
# Timed closures a section needs before it can rank among the fastest.
MIN_TIMED = 3


def period_start(local: datetime, period: str) -> datetime:
    """Start of the Eastern day, week (Monday) or month holding a naive local time."""
    day = local.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "week":
        return day - timedelta(days=day.weekday())
    if period == "month":
        return day.replace(day=1)
    return day


def next_period(start: datetime, period: str) -> datetime:
    """Wall-clock arithmetic, so a day is a day across daylight-saving changes."""
    if period == "week":
        return start + timedelta(days=7)
    if period == "month":
        return start.replace(year=start.year + start.month // 12, month=start.month % 12 + 1)
    return start + timedelta(days=1)


def previous_period(start: datetime, period: str) -> datetime:
    if period == "week":
        return start - timedelta(days=7)
    if period == "month":
        return (start - timedelta(days=1)).replace(day=1)
    return start - timedelta(days=1)


def eastern(moment: datetime) -> datetime:
    """A UTC moment as naive Eastern wall-clock time."""
    return moment.astimezone(EASTERN).replace(tzinfo=None)


def from_eastern(local: datetime) -> datetime:
    return local.replace(tzinfo=EASTERN).astimezone(UTC)


def _precise_open(precise_window: float) -> str:
    return (
        f"{OBSERVED} AND opened_at - open_detected_after "
        f"BETWEEN interval '0' AND {_window(precise_window)}"
    )


def _completed(precise_window: float) -> str:
    """Closed by ``:as_of`` with both boundaries timed precisely, as on the Live page."""
    window = _window(precise_window)
    return (
        f"{_precise_open(precise_window)} AND closed_at IS NOT NULL "
        "AND close_detected_after IS NOT NULL "
        f"AND closed_at - close_detected_after BETWEEN interval '0' AND {window} "
        "AND closed_at >= opened_at AND closed_at <= :as_of"
    )


def _seconds(value: float | None) -> int | None:
    return round(value) if value is not None else None


async def insights(
    session: AsyncSession,
    term: str,
    period: str,
    now: datetime,
    *,
    precise_window: float,
) -> dict:
    """Openings and how long seats stay open, by Eastern day, week or month.

    Everything is anchored at ``as_of``: the term's last successful check (or
    ``now`` before the first one). For a term that is no longer checked that is
    when tracking stopped, so its current period is its last one.

    An opening belongs to the period in which it was detected. Duration figures
    use only openings detected within ``precise_window`` of the previous check.
    """
    tracking_since = await session.scalar(
        select(TermRow.tracking_started_at).where(TermRow.code == term)
    )
    as_of = await _as_of(session, term, now)

    current_start = period_start(eastern(as_of), period)
    current = await _period_summary(
        session, term, as_of, precise_window, current_start, next_period(current_start, period)
    )
    previous = None
    if tracking_since is not None and from_eastern(current_start) > tracking_since:
        previous_start = previous_period(current_start, period)
        previous = await _period_summary(
            session, term, as_of, precise_window, previous_start, current_start
        )
    overall = await _period_summary(session, term, as_of, precise_window, None, None)

    buckets = []
    if tracking_since is not None:
        counted = {
            row.local_start: row
            for row in await session.execute(
                text(f"""
                    SELECT date_trunc(:unit, opened_at AT TIME ZONE '{LOCAL_TZ}') AS local_start,
                           count(*) AS openings,
                           percentile_cont(0.5) WITHIN GROUP (
                               ORDER BY extract(epoch FROM closed_at - opened_at)
                           ) FILTER (WHERE {_completed(precise_window)}) AS median_seconds,
                           count(*) FILTER (WHERE {_completed(precise_window)}) AS timed
                      FROM openings
                     WHERE term = :term AND {OBSERVED} AND opened_at <= :as_of
                     GROUP BY 1
                """),
                {"unit": period, "term": term, "as_of": as_of},
            )
        }
        start = period_start(eastern(tracking_since), period)
        while start <= current_start:
            row = counted.get(start)
            buckets.append(
                {
                    "start": from_eastern(start),
                    "openings": row.openings if row else 0,
                    "median_open_seconds": _seconds(row.median_seconds) if row else None,
                    "timed_closures": row.timed if row else 0,
                }
            )
            start = next_period(start, period)

    # Monday first, hours 0-23 Eastern, whole term. Precisely timed openings
    # only, so the backlog after an outage does not pile onto one hour.
    week = [[0] * 24 for _ in range(7)]
    for row in await session.execute(
        text(f"""
            SELECT extract(isodow FROM opened_at AT TIME ZONE '{LOCAL_TZ}')::int - 1 AS day,
                   extract(hour FROM opened_at AT TIME ZONE '{LOCAL_TZ}')::int AS hour,
                   count(*) AS openings
              FROM openings
             WHERE term = :term AND {_precise_open(precise_window)} AND opened_at <= :as_of
             GROUP BY 1, 2
        """),
        {"term": term, "as_of": as_of},
    ):
        week[row.day][row.hour] = row.openings

    return {
        "term": term,
        "period": period,
        "timezone": LOCAL_TZ,
        "as_of": as_of,
        "tracking_since": tracking_since,
        "current": current,
        "previous": previous,
        "overall": overall,
        "buckets": buckets,
        "openings_by_weekday_hour": week,
    }


async def _as_of(session: AsyncSession, term: str, now: datetime) -> datetime:
    """The term's last successful check, or now before the first one."""
    last_check = await session.scalar(
        select(func.max(Poll.finished_at)).where(Poll.term == term, Poll.status != "error")
    )
    return min(now, last_check) if last_check is not None else now


# Subject code -> name per term, keyed by the catalogs' ETags so a catalog
# sync refreshes it. Names live only in the catalog payloads.
_subject_cache: dict[str, tuple[tuple[str, ...], dict[str, str]]] = {}


async def subject_names(session: AsyncSession, term: str) -> dict[str, str]:
    catalogs = (
        await session.execute(
            select(Catalog.campus, Catalog.etag)
            .where(Catalog.term == term)
            .order_by(Catalog.campus)
        )
    ).all()
    etags = tuple(etag for _, etag in catalogs)
    cached = _subject_cache.get(term)
    if cached and cached[0] == etags:
        return cached[1]
    names: dict[str, str] = {}
    for payload in await session.scalars(select(Catalog.payload_gzip).where(Catalog.term == term)):
        for course in json.loads(gzip.decompress(payload))["courses"]:
            if course.get("subjectName"):
                names.setdefault(course["subject"], course["subjectName"])
    _subject_cache[term] = (etags, names)
    return names


async def contested(
    session: AsyncSession,
    term: str,
    period: str,
    span: str,
    now: datetime,
    *,
    precise_window: float,
    campus: str | None = None,
    subject: str | None = None,
    limit: int = 15,
) -> dict:
    """Sections and courses that open most often, and sections whose seats go fastest.

    ``span`` is ``period`` (the current Eastern day, week or month, as on the
    rest of Insights) or ``term`` (everything since tracking began). Only
    openings of cataloged sections count, since the rest have no names.
    "Fastest" needs at least ``MIN_TIMED`` precisely timed closures, so one
    lucky 30-second closure does not top the list.
    """
    as_of = await _as_of(session, term, now)
    params: dict = {"term": term, "as_of": as_of, "limit": limit, "min_timed": MIN_TIMED}
    window = "true"
    start = end = None
    if span == "period":
        start = period_start(eastern(as_of), period)
        end = next_period(start, period)
        params.update(start=start, end=end)
        window = (
            f"opened_at AT TIME ZONE '{LOCAL_TZ}' >= CAST(:start AS timestamp) "
            f"AND opened_at AT TIME ZONE '{LOCAL_TZ}' < CAST(:end AS timestamp)"
        )
    campus_filter = "true"
    if campus:
        params["campus"] = campus
        campus_filter = "s.campus = :campus"
    subject_filter = "true"
    if subject:
        params["subject"] = subject
        subject_filter = "split_part(s.course_code, ':', 2) = :subject"

    base = f"""
        WITH o AS (
            SELECT index,
                   CASE WHEN {_completed(precise_window)}
                        THEN extract(epoch FROM closed_at - opened_at) END AS open_seconds
              FROM openings
             WHERE term = :term AND {OBSERVED} AND opened_at <= :as_of AND {window}
        ),
        base AS (
            SELECT o.index, o.open_seconds, s.campus, s.course_code, s.course_title,
                   s.section_number, split_part(s.course_code, ':', 2) AS subject
              FROM o
              JOIN sections s ON s.term = :term AND s.index = o.index
             WHERE {{filters}}
        )
    """
    filtered = base.replace("{filters}", f"{campus_filter} AND {subject_filter}")

    section_columns = """
        index, min(course_code) AS course_code, min(course_title) AS course_title,
        min(section_number) AS section_number, min(campus) AS campus,
        count(*) AS openings,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY open_seconds) AS median_seconds,
        count(open_seconds) AS timed
    """
    most = await session.execute(
        text(f"""{filtered}
            SELECT {section_columns} FROM base GROUP BY index
             ORDER BY openings DESC, index LIMIT :limit"""),
        params,
    )
    fastest = await session.execute(
        text(f"""{filtered}
            SELECT {section_columns} FROM base GROUP BY index
            HAVING count(open_seconds) >= :min_timed
             ORDER BY median_seconds, openings DESC, index LIMIT :limit"""),
        params,
    )
    courses = await session.execute(
        text(f"""{filtered}
            SELECT course_code, min(course_title) AS course_title, count(*) AS openings,
                   count(DISTINCT index) AS sections,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY open_seconds) AS median_seconds,
                   count(open_seconds) AS timed
              FROM base GROUP BY course_code
             ORDER BY openings DESC, course_code LIMIT :limit"""),
        params,
    )
    # Filter choices: each list honors the other filter, not its own.
    names = await subject_names(session, term)
    subjects = await session.execute(
        text(f"""{base.replace("{filters}", campus_filter)}
            SELECT subject, count(*) AS openings FROM base
             GROUP BY subject ORDER BY openings DESC, subject"""),
        params,
    )
    campuses = await session.execute(
        text(f"""{base.replace("{filters}", subject_filter)}
            SELECT campus, count(*) AS openings FROM base
             GROUP BY campus ORDER BY openings DESC, campus"""),
        params,
    )

    def section_row(row) -> dict:
        return {
            "index": row.index,
            "course_code": row.course_code,
            "course_title": row.course_title,
            "section_number": row.section_number,
            "campus": row.campus,
            "openings": row.openings,
            "median_open_seconds": _seconds(row.median_seconds),
            "timed_closures": row.timed,
        }

    return {
        "term": term,
        "period": period,
        "span": span,
        "as_of": as_of,
        "start": from_eastern(start) if start is not None else None,
        "end": from_eastern(end) if end is not None else None,
        "campus": campus,
        "subject": subject,
        "most_openings": [section_row(row) for row in most],
        "fastest": [section_row(row) for row in fastest],
        "courses": [
            {
                "course_code": row.course_code,
                "course_title": row.course_title,
                "openings": row.openings,
                "sections": row.sections,
                "median_open_seconds": _seconds(row.median_seconds),
                "timed_closures": row.timed,
            }
            for row in courses
        ],
        "subjects": [
            {"code": row.subject, "name": names.get(row.subject), "openings": row.openings}
            for row in subjects
        ],
        "campuses": [{"code": row.campus, "openings": row.openings} for row in campuses],
    }


async def _period_summary(
    session: AsyncSession,
    term: str,
    as_of: datetime,
    precise_window: float,
    start: datetime | None,
    end: datetime | None,
) -> dict:
    """Openings detected in [start, end), naive Eastern times; None means unbounded.

    "Gone within X" is a share of precisely detected openings whose fate at X
    is known by ``as_of``: closed within X, or seen open for at least X (still
    open, or the check before the closing one came X or more after opening).
    An opening whose closing straddles X, or that is younger than X, is left out.
    """
    params: dict = {"term": term, "as_of": as_of}
    period = []
    if start is not None:
        params["start"] = start
        period.append(f"opened_at AT TIME ZONE '{LOCAL_TZ}' >= CAST(:start AS timestamp)")
    if end is not None:
        params["end"] = end
        period.append(f"opened_at AT TIME ZONE '{LOCAL_TZ}' < CAST(:end AS timestamp)")
    in_period = " AND ".join(period) or "true"
    precise = _precise_open(precise_window)
    completed = _completed(precise_window)
    seen_open_until = (
        "CASE WHEN closed_at IS NULL OR closed_at > :as_of THEN CAST(:as_of AS timestamptz) "
        "ELSE close_detected_after END"
    )
    gone_columns = []
    for s in GONE_WITHIN:
        gone = f"closed_at <= :as_of AND closed_at - opened_at <= interval '{s} seconds'"
        stayed = f"{seen_open_until} - opened_at >= interval '{s} seconds'"
        gone_columns.append(
            f"count(*) FILTER (WHERE {precise} AND {gone}) AS gone_{s}, "
            f"count(*) FILTER (WHERE {precise} AND (({gone}) OR {stayed})) AS known_{s}"
        )
    row = (
        await session.execute(
            text(f"""
                SELECT count(*) FILTER (WHERE {OBSERVED}) AS openings,
                       percentile_cont(ARRAY[0.25, 0.5, 0.75]) WITHIN GROUP (
                           ORDER BY extract(epoch FROM closed_at - opened_at)
                       ) FILTER (WHERE {completed}) AS quartiles,
                       count(*) FILTER (WHERE {completed}) AS timed,
                       {", ".join(gone_columns)}
                  FROM openings
                 WHERE term = :term AND opened_at <= :as_of AND {in_period}
            """),
            params,
        )
    ).one()
    quartiles = row.quartiles or [None, None, None]
    gone_within = []
    for s in GONE_WITHIN:
        known = getattr(row, f"known_{s}")
        share = round(getattr(row, f"gone_{s}") / known, 4) if known else None
        gone_within.append({"seconds": s, "share": share, "samples": known})
    return {
        "start": from_eastern(start) if start is not None else None,
        "end": from_eastern(end) if end is not None else None,
        "openings": row.openings,
        "median_open_seconds": _seconds(quartiles[1]),
        "open_seconds_p25": _seconds(quartiles[0]),
        "open_seconds_p75": _seconds(quartiles[2]),
        "timed_closures": row.timed,
        "gone_within": gone_within,
    }


def hour_floor(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


async def roll_up_polls(session: AsyncSession, *, final_from: datetime, until: datetime) -> int:
    """Write ``poll_hours`` for every complete hour before ``until``.

    Hours from ``final_from`` on still have all their polls, so they are
    recomputed. Older hours have been pruned, leaving at most each term's last
    successful poll, so they are only filled in when missing and never
    overwritten with that partial count. Both bounds must fall on the hour."""
    result = await session.execute(
        text("""
            INSERT INTO poll_hours AS h
                   (term, hour, checks, held, errors, covered_minutes, opened, closed)
            SELECT term,
                   date_trunc('hour', finished_at, 'UTC'),
                   count(*) FILTER (WHERE status <> 'error'),
                   count(*) FILTER (WHERE status = 'held'),
                   count(*) FILTER (WHERE status = 'error'),
                   count(DISTINCT date_trunc('minute', finished_at, 'UTC'))
                       FILTER (WHERE status <> 'error'),
                   coalesce(sum(opened) FILTER (WHERE status = 'ok'), 0),
                   coalesce(sum(closed) FILTER (WHERE status = 'ok'), 0)
              FROM polls
             WHERE finished_at < :until
             GROUP BY term, date_trunc('hour', finished_at, 'UTC')
            ON CONFLICT (term, hour) DO UPDATE
               SET checks = excluded.checks,
                   held = excluded.held,
                   errors = excluded.errors,
                   covered_minutes = excluded.covered_minutes,
                   opened = excluded.opened,
                   closed = excluded.closed
             WHERE h.hour >= :final_from
        """),
        {"final_from": final_from, "until": until},
    )
    return result.rowcount


async def roll_up_and_prune(session: AsyncSession, now: datetime, retention_days: int) -> int:
    """Record hourly totals, then delete polls older than the retention period.

    One transaction, and the cutoff falls on the hour, so a poll is only ever
    deleted together with the rest of its hour, after that hour was recorded."""
    cutoff = hour_floor(now - timedelta(days=retention_days))
    await roll_up_polls(session, final_from=cutoff, until=hour_floor(now))
    return await prune_polls(session, cutoff)


async def prune_polls(session: AsyncSession, before: datetime) -> int:
    """Delete old poll rows, keeping each term's latest successful poll."""
    result = await session.execute(
        text("""
            DELETE FROM polls p
             WHERE p.finished_at < :before
               AND p.id <> coalesce((SELECT max(id) FROM polls
                                      WHERE term = p.term AND status = 'ok'), -1)
        """),
        {"before": before},
    )
    return result.rowcount
