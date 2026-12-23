"""Users: deleting accounts and counting people.

``users`` rows are never removed, so the lifetime count only ever grows (see
``User``). Callers own the transaction.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from rusnipez.db.models import AlertDelivery, Identity, User, Watch

# Activity is recorded at most this often per user, so busy users don't cause
# a write on every command.
ACTIVITY_RESOLUTION = timedelta(hours=1)


async def mark_active(session: AsyncSession, user_id: int, now: datetime) -> None:
    """Record that a user did something, unless it was recorded within the hour."""
    await session.execute(
        update(User)
        .where(
            User.id == user_id,
            or_(User.last_active_at.is_(None), User.last_active_at <= now - ACTIVITY_RESOLUTION),
        )
        .values(last_active_at=now)
    )


async def active_users(session: AsyncSession, since: datetime) -> int:
    """People who did something since ``since``."""
    return await session.scalar(
        select(func.count()).select_from(User).where(User.last_active_at >= since)
    )


async def delete_user(session: AsyncSession, user_id: int, now: datetime) -> bool:
    """Remove everything that identifies a user and keep the bare row.

    Identities and watches are deleted, and so is where each alert was posted
    (a Discord DM channel belongs to one person). Their alerts stay, unlinked,
    so delivery stats are unchanged. Returns False when the user does not exist or
    was already deleted or merged."""
    user = await session.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None or not user.active:
        return False
    await session.execute(
        update(AlertDelivery)
        .where(
            AlertDelivery.identity_id.in_(select(Identity.id).where(Identity.user_id == user_id))
        )
        .values(message_ref=None)
    )
    await session.execute(delete(Identity).where(Identity.user_id == user_id))
    await session.execute(delete(Watch).where(Watch.user_id == user_id))
    user.deleted_at = now
    await session.flush()
    return True


async def forget(session: AsyncSession, provider: str, subject: str, now: datetime) -> str:
    """Delete the person behind an identity at their own request.

    Returns ``deleted``, ``unknown`` when nothing is stored about them, or
    ``banned``: deleting a banned person would let them start over unbanned."""
    user = await session.scalar(
        select(User)
        .join(Identity, Identity.user_id == User.id)
        .where(Identity.provider == provider, Identity.subject == subject)
        .with_for_update(of=User)
    )
    if user is None:
        return "unknown"
    if user.banned_at is not None:
        return "banned"
    return "deleted" if await delete_user(session, user.id, now) else "unknown"


async def lifetime_users(session: AsyncSession) -> int:
    """Everyone who has ever used RU SnipeZ, each person once. Deleted accounts
    still count; a user merged into another is the same person and does not."""
    return await session.scalar(
        select(func.count()).select_from(User).where(User.merged_into_id.is_(None))
    )
