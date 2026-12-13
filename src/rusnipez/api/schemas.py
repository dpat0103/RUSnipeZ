"""Response models. Fields are snake_case in Python and camelCase in JSON."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


def camel(name: str) -> str:
    """``openings_7d`` becomes ``openings7d``, not pydantic's ``openings7D``."""
    return re.sub(r"(\d)([A-Z])", lambda m: m[1] + m[2].lower(), to_camel(name))


class Model(BaseModel):
    model_config = ConfigDict(alias_generator=camel, populate_by_name=True)


class CatalogInfo(Model):
    campus: str
    courses: int
    sections: int
    generated_at: datetime


class TermInfo(Model):
    code: str
    name: str | None
    catalogs: list[CatalogInfo]
    last_poll_at: datetime | None
    open_count: int


class PastTerm(Model):
    code: str
    name: str | None
    tracking_since: datetime


class Rules(Model):
    """Settings the website quotes, so its explanations follow the running service."""

    change_guard_seconds: float
    change_guard_minimum: int
    change_guard_ratio: float
    watch_limit: int
    min_account_age_days: int
    catalog_refresh_hours: float
    poll_log_retention_days: int


class Meta(Model):
    default_term: str
    poll_seconds: float
    rules: Rules
    terms: list[TermInfo]
    # Terms no longer checked, newest first. Only Insights serves them.
    past_terms: list[PastTerm]


class OpenSections(Model):
    term: str
    observed_at: datetime | None
    indexes: list[str]


class Event(Model):
    kind: Literal["opened", "closed"]
    index: str
    at: datetime
    precise: bool
    campus: str | None
    course_code: str | None
    course_title: str | None
    section_number: str | None


class Events(Model):
    term: str
    events: list[Event]


class SectionSeen(Model):
    last_seen_open: datetime
    openings_7d: int


class HistorySummary(Model):
    term: str
    generated_at: datetime
    sections: dict[str, SectionSeen]


class PastOpening(Model):
    opened_at: datetime
    closed_at: datetime | None
    opened_precise: bool


class SectionHistory(Model):
    term: str
    index: str
    course_code: str | None
    course_title: str | None
    section_number: str | None
    instructors: str | None
    campus: str | None
    # When Rutgers stopped listing the section; null while it is listed.
    removed_at: datetime | None
    open_now: bool
    open_since: datetime | None
    last_opened_at: datetime | None
    last_seen_open_at: datetime | None
    openings_7d: int
    openings_30d: int
    median_open_seconds: int | None
    openings_by_hour: list[int] = Field(min_length=24, max_length=24)
    recent: list[PastOpening]


class Stats(Model):
    sections_tracked: int
    open_now: int
    openings_24h: int
    openings_total: int
    median_open_seconds_7d: int | None
    median_open_samples_7d: int
    open_observed_at: datetime | None
    # Successful checks (ok or held) in the last 24 hours. Each term is checked
    # once per poll interval, so this is per term on /terms/{term}/stats and the
    # sum over active terms on /stats.
    checks_24h: int
    uptime_24h: float | None
    last_poll_at: datetime | None
    tracking_since: datetime | None
    alerts_sent_total: int
    alerts_sent_24h: int
    # From the check that saw the seat open to the alert being delivered.
    median_alert_seconds_7d: float | None
    got_in_total: int


class GoneWithin(Model):
    seconds: int
    # Share of precisely detected openings that closed within ``seconds``, out
    # of the ``samples`` whose outcome at that point is known.
    share: float | None
    samples: int


class PeriodSummary(Model):
    # Bounds of the Eastern day, week or month; both null for the whole term.
    start: datetime | None
    end: datetime | None
    openings: int
    median_open_seconds: int | None
    open_seconds_p25: int | None
    open_seconds_p75: int | None
    timed_closures: int
    gone_within: list[GoneWithin]


class InsightBucket(Model):
    start: datetime
    openings: int
    median_open_seconds: int | None
    timed_closures: int


class Insights(Model):
    term: str
    period: Literal["day", "week", "month"]
    timezone: str
    # The term's last successful check: when a finished term stopped being tracked.
    as_of: datetime
    tracking_since: datetime | None
    # True once the term is no longer checked; its numbers stop changing.
    finished: bool
    current: PeriodSummary
    previous: PeriodSummary | None
    overall: PeriodSummary
    # One per period from tracking start to the current one, empty ones included.
    buckets: list[InsightBucket]
    # Seven rows (Monday first) of 24 Eastern hours, over the whole term.
    openings_by_weekday_hour: list[list[int]] = Field(min_length=7, max_length=7)


class ContestedSection(Model):
    index: str
    course_code: str
    course_title: str
    section_number: str
    campus: str
    openings: int
    median_open_seconds: int | None
    timed_closures: int


class ContestedCourse(Model):
    course_code: str
    course_title: str
    openings: int
    # Distinct sections of the course that opened.
    sections: int
    median_open_seconds: int | None
    timed_closures: int


class SubjectOption(Model):
    code: str
    name: str | None
    openings: int


class CampusOption(Model):
    code: str
    openings: int


class Contested(Model):
    term: str
    period: Literal["day", "week", "month"]
    # period: the current day, week or month; term: since tracking began.
    span: Literal["period", "term"]
    as_of: datetime
    start: datetime | None
    end: datetime | None
    campus: str | None
    subject: str | None
    most_openings: list[ContestedSection]
    # Lowest median open time, among sections with at least three timed closures.
    fastest: list[ContestedSection]
    courses: list[ContestedCourse]
    # Filter choices with openings in the span; each honors the other filter.
    subjects: list[SubjectOption]
    campuses: list[CampusOption]


class AlertBacklog(Model):
    due: int
    oldest_due_seconds: int | None


class Health(Model):
    status: Literal["ok"]
    alerts: AlertBacklog
