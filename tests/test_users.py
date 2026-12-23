from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from rusnipez.db.models import Alert, AlertDelivery, Identity, User, Watch
from rusnipez.services import users, watches
from tests.conftest import T0, Clock
from tests.test_alerts import alerts, open_after_baseline
from tests.test_watches import add, new_user, seed_sections


async def count(sessions, model) -> int:
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(model))


async def lifetime(sessions) -> int:
    async with sessions() as session:
        return await users.lifetime_users(session)


async def test_deleting_keeps_the_row_and_removes_what_identifies_them(sessions) -> None:
    await seed_sections(sessions, "10001")
    user = await new_user(sessions, "1001")
    await add(sessions, user, "10001")
    async with sessions.begin() as session:
        assert await users.delete_user(session, user.id, T0)
    async with sessions() as session:
        kept = await session.get_one(User, user.id)
        assert kept.deleted_at == T0
        assert not kept.active
    assert await count(sessions, Identity) == 0
    assert await count(sessions, Watch) == 0


async def test_deleting_twice_or_an_unknown_user_does_nothing(sessions) -> None:
    user = await new_user(sessions)
    async with sessions.begin() as session:
        assert await users.delete_user(session, user.id, T0)
    async with sessions.begin() as session:
        assert not await users.delete_user(session, user.id, T0 + timedelta(days=1))
        assert not await users.delete_user(session, 999, T0)
    async with sessions() as session:
        assert (await session.get_one(User, user.id)).deleted_at == T0


async def test_alerts_outlive_a_deleted_account(sessions) -> None:
    await seed_sections(sessions, "10001")
    user = await new_user(sessions)
    await add(sessions, user, "10001")
    await open_after_baseline(sessions, Clock(), "10001")
    async with sessions.begin() as session:
        await users.delete_user(session, user.id, T0)
    [alert] = await alerts(sessions)
    assert alert.watch_id is None


async def test_the_lifetime_count_survives_deletes_and_drops_on_merges(sessions) -> None:
    first, second, third = [await new_user(sessions, str(n)) for n in (1001, 1002, 1003)]
    assert await lifetime(sessions) == 3
    async with sessions.begin() as session:
        await users.delete_user(session, first.id, T0)
    assert await lifetime(sessions) == 3
    async with sessions.begin() as session:
        (await session.get_one(User, third.id)).merged_into_id = second.id
    assert await lifetime(sessions) == 2


async def test_deleted_and_merged_users_cannot_add_watches(sessions) -> None:
    await seed_sections(sessions, "10001")
    deleted, merged, survivor = [await new_user(sessions, str(n)) for n in (1001, 1002, 1003)]
    async with sessions.begin() as session:
        (await session.get_one(User, deleted.id)).deleted_at = T0
        (await session.get_one(User, merged.id)).merged_into_id = survivor.id
    assert await add(sessions, deleted, "10001") == "banned"
    assert await add(sessions, merged, "10001") == "banned"
    assert await add(sessions, survivor, "10001") == "added"


async def test_merged_users_get_no_alerts(sessions) -> None:
    # Merging moves watches to the survivor; a leftover watch must stay silent.
    await seed_sections(sessions, "10001")
    merged, survivor = await new_user(sessions, "1001"), await new_user(sessions, "1002")
    await add(sessions, merged, "10001")
    async with sessions.begin() as session:
        (await session.get_one(User, merged.id)).merged_into_id = survivor.id
    await open_after_baseline(sessions, Clock(), "10001")
    assert await alerts(sessions) == []


async def test_deleting_forgets_where_their_alerts_were_posted(sessions) -> None:
    await seed_sections(sessions, "10001")
    leaving, staying = await new_user(sessions, "1001"), await new_user(sessions, "1002")
    for user in (leaving, staying):
        await add(sessions, user, "10001")
    await open_after_baseline(sessions, Clock(), "10001")
    async with sessions.begin() as session:
        rows = await session.execute(
            select(Alert.id, Identity.id, Identity.subject)
            .join(Watch, Watch.id == Alert.watch_id)
            .join(Identity, Identity.user_id == Watch.user_id)
        )
        for alert_id, identity_id, subject in rows.all():
            session.add(
                AlertDelivery(
                    alert_id=alert_id,
                    identity_id=identity_id,
                    provider="discord",
                    status="sent",
                    attempted_at=T0,
                    message_ref=f"dm-{subject}:1",
                )
            )
    async with sessions.begin() as session:
        assert await users.forget(session, "discord", "1001", T0) == "deleted"
    async with sessions() as session:
        refs = set(await session.scalars(select(AlertDelivery.message_ref)))
    # Both deliveries still count, but only the other person's says where it went.
    assert refs == {None, "dm-1002:1"}
    assert await count(sessions, AlertDelivery) == 2


async def test_a_banned_person_cannot_delete_their_way_out_of_the_ban(sessions) -> None:
    user = await new_user(sessions, "1001")
    async with sessions.begin() as session:
        (await session.get_one(User, user.id)).banned_at = T0
    async with sessions.begin() as session:
        assert await users.forget(session, "discord", "1001", T0) == "banned"
    assert await count(sessions, Identity) == 1


async def test_forgetting_someone_unknown_stores_nothing(sessions) -> None:
    async with sessions.begin() as session:
        assert await users.forget(session, "discord", "1001", T0) == "unknown"
    assert await count(sessions, User) == 0


async def test_signing_in_again_after_deleting_starts_a_new_user(sessions) -> None:
    user = await new_user(sessions, "1001")
    async with sessions.begin() as session:
        await users.delete_user(session, user.id, T0)
    again = await new_user(sessions, "1001")
    # Nothing links the old row to the person any more, so they count twice.
    assert again.id != user.id
    assert again.active
    assert await lifetime(sessions) == 2


async def last_active(sessions, user: User):
    async with sessions() as session:
        return (await session.get_one(User, user.id)).last_active_at


async def act(sessions, subject: str, at) -> User:
    async with sessions.begin() as session:
        return await watches.user_for(session, "discord", subject, active_at=at)


async def test_activity_is_recorded_at_most_once_an_hour(sessions) -> None:
    user = await act(sessions, "1001", T0)
    assert await last_active(sessions, user) == T0
    await act(sessions, "1001", T0 + timedelta(minutes=59))
    assert await last_active(sessions, user) == T0
    await act(sessions, "1001", T0 + timedelta(hours=1))
    assert await last_active(sessions, user) == T0 + timedelta(hours=1)


async def test_looking_someone_up_without_a_time_is_not_activity(sessions) -> None:
    # A ban looks up the target; that isn't the target doing anything.
    user = await new_user(sessions, "1001")
    assert await last_active(sessions, user) is None
    await act(sessions, "1001", T0)
    await new_user(sessions, "1001")
    assert await last_active(sessions, user) == T0


async def test_active_users_counts_people_active_since(sessions) -> None:
    await act(sessions, "1001", T0)
    await act(sessions, "1002", T0 + timedelta(days=6))
    await new_user(sessions, "1003")
    async with sessions() as session:
        assert await users.active_users(session, T0 + timedelta(days=1)) == 1
        assert await users.active_users(session, T0) == 2
