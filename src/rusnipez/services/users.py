"""Users: deleting accounts and counting people.

``users`` rows are never removed, so the lifetime count only ever grows (see
``User``). Callers own the transaction.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rusnipez.db.models import Identity, User, Watch


async def delete_user(session: AsyncSession, user_id: int, now: datetime) -> bool:
    """Remove everything that identifies a user and keep the bare row.

    Identities and watches are deleted; their alerts stay, unlinked, so
    delivery stats are unchanged. Returns False when the user does not exist or
    was already deleted or merged."""
    user = await session.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None or not user.active:
        return False
    await session.execute(delete(Identity).where(Identity.user_id == user_id))
    await session.execute(delete(Watch).where(Watch.user_id == user_id))
    user.deleted_at = now
    await session.flush()
    return True


async def lifetime_users(session: AsyncSession) -> int:
    """Everyone who has ever used RU SnipeZ, each person once. Deleted accounts
    still count; a user merged into another is the same person and does not."""
    return await session.scalar(
        select(func.count()).select_from(User).where(User.merged_into_id.is_(None))
    )
