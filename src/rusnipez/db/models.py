"""Database schema.

An opening is one row in ``openings``: the first poll that saw a section open
and the first poll that saw it closed again. Rows with ``closed_at IS NULL``
are the current open set, so there is no separate state table to drift.

Timing is only as precise as polling. ``open_detected_after`` is the previous
successful poll, so the section opened somewhere in
``(open_detected_after, opened_at]``. It is NULL for sections that were already
open when tracking began, whose opening time is unknown.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TermRow(Base):
    __tablename__ = "terms"

    code: Mapped[str] = mapped_column(String(5), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Survives poll-log retention, including terms whose first open set was empty.
    tracking_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Catalog(Base):
    """The normalized catalog for one term and campus, stored gzipped for serving."""

    __tablename__ = "catalogs"

    term: Mapped[str] = mapped_column(ForeignKey("terms.code"), primary_key=True)
    campus: Mapped[str] = mapped_column(String(2), primary_key=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    etag: Mapped[str] = mapped_column(Text)
    course_count: Mapped[int] = mapped_column(Integer)
    section_count: Mapped[int] = mapped_column(Integer)
    payload_gzip: Mapped[bytes] = mapped_column(LargeBinary)


class Section(Base):
    """Index lookup for joins: what an index is, independent of the catalog blob.

    Rows are kept when Rutgers stops listing a section, so its past openings keep
    their names; removed_at says when the catalog dropped it. Anything meaning
    "currently listed" filters on removed_at IS NULL."""

    __tablename__ = "sections"

    term: Mapped[str] = mapped_column(ForeignKey("terms.code"), primary_key=True)
    index: Mapped[str] = mapped_column(String(5), primary_key=True)
    campus: Mapped[str] = mapped_column(String(2))
    course_code: Mapped[str] = mapped_column(Text)
    course_title: Mapped[str] = mapped_column(Text)
    section_number: Mapped[str] = mapped_column(Text)
    instructors: Mapped[str] = mapped_column(Text)
    spn: Mapped[bool] = mapped_column(Boolean)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Opening(Base):
    __tablename__ = "openings"
    __table_args__ = (
        # At most one open row per section: the current open set.
        Index(
            "uq_openings_current",
            "term",
            "index",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
        Index("ix_openings_section", "term", "index", "opened_at"),
        Index("ix_openings_opened", "term", "opened_at"),
        Index("ix_openings_closed", "term", "closed_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    term: Mapped[str] = mapped_column(ForeignKey("terms.code"))
    index: Mapped[str] = mapped_column(String(5))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    open_detected_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    close_detected_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Poll(Base):
    """One poll attempt. Feeds uptime metrics and the previous-poll timestamps."""

    __tablename__ = "polls"
    __table_args__ = (Index("ix_polls_term_finished", "term", "finished_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    term: Mapped[str] = mapped_column(ForeignKey("terms.code"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # ok: applied · held: mass change waiting for confirmation · error: request failed
    status: Mapped[str] = mapped_column(String(8))
    open_count: Mapped[int | None] = mapped_column(Integer)
    opened: Mapped[int] = mapped_column(Integer, default=0)
    closed: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    # fingerprint() of the open set for ok and held polls; lets a restarted
    # poller rebuild its change guard.
    snapshot: Mapped[str | None] = mapped_column(String(64))


class User(Base):
    """A person who watches sections. Limits and bans count per user, not per
    identity, so one person signing in two ways still gets one watch limit.

    Rows are never deleted, so the count of people who have ever used RU SnipeZ
    cannot drop. A deleted account loses its identities and watches and keeps
    only this row, which holds nothing that identifies the person. When two
    users turn out to be one person, the duplicate points at the survivor."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    banned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # When the person last did something, to the hour. For active-user counts.
    last_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def active(self) -> bool:
        """Neither deleted nor merged into another user."""
        return self.deleted_at is None and self.merged_into_id is None


class Identity(Base):
    """One way to reach a user: provider ``discord`` with the Discord user ID as
    subject. Alerts go to every identity the user has."""

    __tablename__ = "identities"
    __table_args__ = (
        Index("uq_identities_subject", "provider", "subject", unique=True),
        Index("ix_identities_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(16))
    subject: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Set when delivery is refused (closed DMs), cleared on the next success.
    delivery_failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Discord: the private thread alerts go to while DMs are closed.
    fallback_channel_id: Mapped[int | None] = mapped_column(BigInteger)
    # Discord: set when the person is found to have left the server. Alerts are
    # not queued for them until they use the bot again, which clears it.
    left_server_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Watch(Base):
    __tablename__ = "watches"
    __table_args__ = (
        Index("uq_watches_user_section", "user_id", "term", "index", unique=True),
        # Finding the watchers of a section that just opened.
        Index("ix_watches_section", "term", "index"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    term: Mapped[str] = mapped_column(ForeignKey("terms.code"))
    # No foreign key to sections: Rutgers opens some sections before listing them.
    index: Mapped[str] = mapped_column(String(5))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Alert(Base):
    """Outbox: one row per watcher per opening, written in the same transaction
    as the opening. The unique key makes every opening alert each watcher once,
    across restarts and retries.

    Alerts outlive their watch: removing a watch (or a user) unlinks its alerts
    instead of deleting them, so delivery counts and latency stay accurate
    without keeping anything that identifies a person."""

    __tablename__ = "alerts"
    __table_args__ = (
        Index("uq_alerts_watch_opening", "watch_id", "opening_id", unique=True),
        Index(
            "ix_alerts_pending",
            "next_attempt_at",
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_alerts_sent", "sent_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    watch_id: Mapped[int | None] = mapped_column(ForeignKey("watches.id", ondelete="SET NULL"))
    opening_id: Mapped[int] = mapped_column(ForeignKey("openings.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # pending: waiting to send · sent: delivered · failed: gave up after retries
    status: Mapped[str] = mapped_column(String(8), server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    # What the person did with it: snoozed · stopped · got_in
    action: Mapped[str | None] = mapped_column(String(8))
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AlertDelivery(Base):
    """One attempt to reach one identity with one alert. ``alerts.status`` is the
    overall result; these rows say which channel delivered it and how fast.

    Like alerts, they outlive the identity: ``provider`` stays for stats when the
    identity is deleted."""

    __tablename__ = "alert_deliveries"
    __table_args__ = (
        Index("ix_alert_deliveries_alert", "alert_id"),
        Index("ix_alert_deliveries_provider", "provider", "attempted_at"),
        Index(
            "ix_alert_deliveries_to_mark_closed",
            "id",
            postgresql_where=text("message_ref IS NOT NULL AND closed_shown_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(16))
    identity_id: Mapped[int | None] = mapped_column(
        ForeignKey("identities.id", ondelete="SET NULL")
    )
    # sent · retry · refused
    status: Mapped[str] = mapped_column(String(8))
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    # Where a sent alert landed (Discord: "<channel id>:<message id>"), so it
    # can be marked when the seat closes again; closed_shown_at once it is.
    message_ref: Mapped[str | None] = mapped_column(Text)
    closed_shown_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PollHour(Base):
    """Totals from ``polls`` for one term and one UTC hour, kept for good.

    The poll log is pruned after a couple of weeks; these rows are written in
    the same transaction before pruning, so long-range service metrics (checks,
    uptime, held and failed checks) survive it. Hours rather than days, so any
    local day can be summed from them later."""

    __tablename__ = "poll_hours"

    term: Mapped[str] = mapped_column(ForeignKey("terms.code"), primary_key=True)
    hour: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    # Successful checks: ok plus held, the same rule as checks_24h.
    checks: Mapped[int] = mapped_column(Integer)
    held: Mapped[int] = mapped_column(Integer)
    errors: Mapped[int] = mapped_column(Integer)
    # Minutes with at least one successful check, for uptime.
    covered_minutes: Mapped[int] = mapped_column(Integer)
    # Changes applied by ok polls; a held poll's changes are not applied.
    opened: Mapped[int] = mapped_column(Integer)
    closed: Mapped[int] = mapped_column(Integer)
