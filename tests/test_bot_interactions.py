"""The bot's commands and buttons, run against the test database with a fake
interaction that records how each one answers Discord."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import discord
import pytest
from sqlalchemy import func, select

from rusnipez.bot.alerts import (
    AlertButton,
    CheckView,
    ClosedAlerts,
    DiscordNotifier,
    ProbeResult,
)
from rusnipez.bot.client import SnipeBot
from rusnipez.bot.commands import ClearConfirm, ForgetConfirm
from rusnipez.db.models import Identity
from rusnipez.services.alerts import AlertJob, ClosedAlert, Delivery, Receipt
from rusnipez.settings import Settings
from tests.conftest import TERMS
from tests.test_watches import new_user, seed_sections

GUILD = 1563611067886600282
OWNER = 42  # An old snowflake, so the account-age check passes.


class FakeResponse:
    def __init__(self, log: list) -> None:
        self.log = log
        self.done = False

    def is_done(self) -> bool:
        return self.done

    async def defer(self, **kwargs) -> None:
        self.log.append(("defer", kwargs))
        self.done = True

    async def send_message(self, *args, **kwargs) -> None:
        self.log.append(("send_message", kwargs))
        self.done = True

    async def edit_message(self, **kwargs) -> None:
        self.log.append(("edit_message", kwargs))
        self.done = True


class FakeFollowup:
    def __init__(self, log: list) -> None:
        self.log = log

    async def send(self, content: str | None = None, **kwargs) -> None:
        self.log.append(("followup", {"content": content, **kwargs}))


class FakeInteraction:
    def __init__(self, bot: SnipeBot) -> None:
        self.log: list = []
        self.client = bot
        self.guild_id = GUILD
        self.user = SimpleNamespace(id=OWNER, mention=f"<@{OWNER}>")
        self.message = None
        self.response = FakeResponse(self.log)
        self.followup = FakeFollowup(self.log)

    async def edit_original_response(self, **kwargs) -> None:
        self.log.append(("edit_original", kwargs))

    @property
    def steps(self) -> list[str]:
        return [step for step, _ in self.log]


@pytest.fixture
def bot(sessions, database_url: str) -> SnipeBot:
    settings = Settings(
        database_url=database_url,
        active_terms=TERMS,
        discord_token="test",
        discord_guild_id=GUILD,
        discord_owner_ids=[OWNER],
    )
    return SnipeBot(sessions, settings)


def command(bot: SnipeBot, name: str):
    found = bot.tree.get_command(name, guild=bot.guild)
    assert found is not None, name
    return found


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("snipe", ("10001",)),
        ("check", ()),
        ("remove", ("10001",)),
        ("clear", ()),
        ("lastopen", ("10001",)),
        ("course", ("01:198:111",)),
        ("status", ()),
    ],
)
async def test_commands_that_read_the_database_defer_first(bot, name, args) -> None:
    interaction = FakeInteraction(bot)
    await command(bot, name).callback(interaction, *args)
    assert interaction.steps == ["defer", "followup"]
    assert interaction.log[0][1] == {"ephemeral": True, "thinking": True}
    assert interaction.log[1][1]["ephemeral"] is True


@pytest.mark.parametrize("name", ["stats", "ban", "unban"])
async def test_admin_commands_defer_first(bot, name) -> None:
    group = command(bot, "admin")
    sub = group.get_command(name)
    interaction = FakeInteraction(bot)
    member = SimpleNamespace(id=7, mention="<@7>")
    args = () if name == "stats" else (member,)
    await sub.callback(interaction, *args)
    assert interaction.steps == ["defer", "followup"]


async def test_help_answers_at_once(bot) -> None:
    interaction = FakeInteraction(bot)
    await command(bot, "help").callback(interaction)
    assert interaction.steps == ["send_message"]


async def test_clear_confirm_defers_then_edits(bot) -> None:
    view = ClearConfirm(bot, user_id=1)
    interaction = FakeInteraction(bot)
    await view.confirm.callback(interaction)
    assert interaction.steps == ["defer", "edit_original"]


async def test_forgetme_deletes_only_after_confirming_and_only_once(bot, sessions) -> None:
    await new_user(sessions, str(OWNER))

    async def stored() -> int:
        async with sessions() as session:
            return await session.scalar(select(func.count()).select_from(Identity))

    prompt = FakeInteraction(bot)
    await command(bot, "forgetme").callback(prompt)
    assert prompt.steps == ["send_message"]
    assert prompt.log[0][1]["ephemeral"] is True

    cancelled = FakeInteraction(bot)
    await ForgetConfirm(bot).cancel.callback(cancelled)
    assert cancelled.steps == ["edit_message"]
    assert await stored() == 1

    for title in ("Your data is deleted.", "Nothing is stored about you."):
        confirmed = FakeInteraction(bot)
        await ForgetConfirm(bot).confirm.callback(confirmed)
        assert confirmed.steps == ["defer", "edit_original"]
        assert confirmed.log[1][1]["embed"].title == title
        assert await stored() == 0


async def test_alert_buttons_defer_then_edit(bot, monkeypatch) -> None:
    monkeypatch.setattr(discord.ui.View, "from_message", lambda *_, **__: discord.ui.View())
    interaction = FakeInteraction(bot)
    await AlertButton("snoozed", 1, 1).callback(interaction)
    assert interaction.steps == ["defer", "edit_original"]
    assert interaction.log[1][1]["content"].startswith("This section is no longer")


# DiscordNotifier against a fake Discord.


def http_error(kind: type[discord.HTTPException], status: int) -> discord.HTTPException:
    return kind(SimpleNamespace(status=status, reason="test"), "test")


class FakeThread(discord.Thread):
    def __init__(self, thread_id: int, add_error: discord.HTTPException | None = None) -> None:
        self.id = thread_id
        self.archived = False
        self.add_error = add_error
        self.posts: list = []

    async def add_user(self, user) -> None:
        if self.add_error is not None:
            raise self.add_error

    async def send(self, *args, **kwargs):
        self.posts.append(kwargs)
        return SimpleNamespace(id=len(self.posts), channel=self)


class FakeGuild:
    def __init__(self, member: bool, thread: FakeThread) -> None:
        self.id = GUILD
        self.member = member
        self.thread = thread
        self.created = 0
        self.text_channels = [SimpleNamespace(name="bot-commands", create_thread=self._create)]

    async def fetch_member(self, user_id: int):
        if not self.member:
            raise http_error(discord.NotFound, 404)
        return SimpleNamespace(id=user_id)

    async def _create(self, **kwargs) -> FakeThread:
        self.created += 1
        return self.thread


class FakeDiscord:
    """Just enough of SnipeBot for DiscordNotifier, with DMs closed."""

    def __init__(self, sessions, guild: FakeGuild) -> None:
        self.sessions = sessions
        self.guild = guild
        self.user = SimpleNamespace(id=1002, name="student", mention="<@1002>", send=self._dm)

    async def _dm(self, **kwargs) -> None:
        raise http_error(discord.Forbidden, 403)

    def get_guild(self, guild_id: int):
        return self.guild

    def get_user(self, user_id: int):
        return self.user

    def get_channel(self, channel_id: int):
        return self.guild.thread if channel_id == self.guild.thread.id else None

    async def fetch_channel(self, channel_id: int):
        raise http_error(discord.NotFound, 404)


def job() -> AlertJob:
    return AlertJob(
        id=1, watch_id=1, user_id=1, attempts=0, term="12027", index="10001",
        opened_at=datetime.now(UTC), course_code="01:198:111", course_title="Intro",
        section_number="01", instructors="X", spn=False, identities=(("discord", "1002"),),
    )  # fmt: skip


async def identity(sessions) -> Identity:
    async with sessions() as session:
        return await session.scalar(select(Identity).where(Identity.subject == "1002"))


async def test_someone_who_left_is_refused_without_a_thread(sessions) -> None:
    await new_user(sessions, "1002")
    guild = FakeGuild(member=False, thread=FakeThread(900))
    notifier = DiscordNotifier(FakeDiscord(sessions, guild))
    assert await notifier.send(job(), "1002") is Delivery.REFUSED
    assert guild.created == 0
    assert (await identity(sessions)).left_server_at is not None


async def test_a_failed_add_reuses_the_saved_thread(sessions) -> None:
    await new_user(sessions, "1002")
    thread = FakeThread(900, add_error=http_error(discord.HTTPException, 500))
    guild = FakeGuild(member=True, thread=thread)
    notifier = DiscordNotifier(FakeDiscord(sessions, guild))
    assert await notifier.send(job(), "1002") is Delivery.RETRY
    assert (await identity(sessions)).fallback_channel_id == 900

    thread.add_error = None
    assert await notifier.send(job(), "1002") == Receipt("900:1")
    assert guild.created == 1
    assert thread.posts and "embed" in thread.posts[-1]


async def test_a_member_rejected_by_the_thread_is_refused(sessions) -> None:
    await new_user(sessions, "1002")
    thread = FakeThread(900, add_error=http_error(discord.NotFound, 404))
    notifier = DiscordNotifier(FakeDiscord(sessions, FakeGuild(member=True, thread=thread)))
    assert await notifier.send(job(), "1002") is Delivery.REFUSED


# Marking alerts whose seat closed again.


class FakeMessage:
    def __init__(self, content: str = "") -> None:
        self.content = content
        self.embeds = [discord.Embed(title="Intro to CS is open", colour=0x2ECC71)]
        self.edits: list = []

    async def edit(self, **kwargs) -> None:
        self.edits.append(kwargs)


class FakeChannels:
    """``bot`` for ClosedAlerts: one DM channel holding messages by ID."""

    def __init__(self, sessions, messages: dict, error: discord.HTTPException | None = None):
        self.sessions = sessions
        self.messages = messages
        self.error = error

    def get_partial_messageable(self, channel_id: int):
        return SimpleNamespace(fetch_message=self._fetch)

    async def _fetch(self, message_id: int):
        if self.error is not None:
            raise self.error
        return self.messages[message_id]


def alert_view_with_register() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="Register", url="https://example.com"))
    view.add_item(AlertButton("stopped", 1, 1).item)
    return view


def closed(watch_id: int | None = 1, minutes: int = 2) -> ClosedAlert:
    opened = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
    return ClosedAlert(1, "discord", "500:7", opened, opened + timedelta(minutes=minutes), watch_id)


async def test_a_closed_alert_loses_register_and_says_how_long_it_lasted(monkeypatch) -> None:
    monkeypatch.setattr(
        discord.ui.View, "from_message", lambda *_, **__: alert_view_with_register()
    )
    message = FakeMessage(content="<@1002>")
    marker = ClosedAlerts(FakeChannels(None, {7: message}))
    assert await marker.edit(closed()) is True
    [edit] = message.edits
    assert edit["content"].startswith("🔴 Closed again after 2 min. You're still watching")
    assert edit["content"].endswith("\n<@1002>")
    assert edit["embeds"][0].title == "Intro to CS closed again"
    assert [item.label for item in edit["view"].children] == ["Stop watching"]


async def test_a_removed_watch_gets_no_promise_of_more_alerts(monkeypatch) -> None:
    monkeypatch.setattr(discord.ui.View, "from_message", lambda *_, **__: discord.ui.View())
    message = FakeMessage()
    await ClosedAlerts(FakeChannels(None, {7: message})).edit(closed(watch_id=None))
    assert message.edits[0]["content"] == "🔴 Closed again after 2 min."


async def test_deleted_messages_settle_and_outages_wait() -> None:
    gone = ClosedAlerts(FakeChannels(None, {}, error=http_error(discord.NotFound, 404)))
    assert await gone.edit(closed()) is True
    down = ClosedAlerts(FakeChannels(None, {}, error=http_error(discord.HTTPException, 503)))
    assert await down.edit(closed()) is False


async def test_closed_alerts_that_cannot_be_edited_are_dropped_after_six_hours(
    sessions,
) -> None:
    from rusnipez.services.alerts import Dispatcher, closed_alerts
    from tests.conftest import Clock
    from tests.test_alerts import ReceiptNotifier, close_all, queued

    clock = Clock()
    await queued(sessions, clock)
    await Dispatcher(sessions, [ReceiptNotifier()], clock=clock).run_once()
    await close_all(sessions, clock)
    outage = FakeChannels(sessions, {}, error=http_error(discord.HTTPException, 503))
    assert await ClosedAlerts(outage, clock=lambda: clock.now).mark_once() == 0
    later = clock.now + timedelta(hours=7)
    assert await ClosedAlerts(outage, clock=lambda: later).mark_once() == 1
    async with sessions() as session:
        assert await closed_alerts(session) == []


# Reachability: the first /snipe and the test alert button.


def dm_user(open_dms: bool) -> SimpleNamespace:
    sent: list = []

    async def send(**kwargs):
        if not open_dms:
            raise http_error(discord.Forbidden, 403)
        sent.append(kwargs)
        return SimpleNamespace(id=1, channel=SimpleNamespace(id=2))

    return SimpleNamespace(id=OWNER, name="student", mention=f"<@{OWNER}>", send=send, sent=sent)


async def snipe(bot: SnipeBot, user, index: str) -> discord.Embed:
    interaction = FakeInteraction(bot)
    interaction.user = user
    await command(bot, "snipe").callback(interaction, index)
    return interaction.log[-1][1]["embed"]


async def test_the_first_snipe_warns_when_dms_are_closed(bot, sessions) -> None:
    await seed_sections(sessions, "10001", "10002")
    user = dm_user(open_dms=False)
    first = await snipe(bot, user, "10001")
    assert [field.name for field in first.fields][-1] == "Before you go"
    # Only the first watch checks; a second one doesn't repeat the warning.
    second = await snipe(bot, user, "10002")
    assert "Before you go" not in [field.name for field in second.fields]


async def test_the_first_snipe_says_hello_when_dms_are_open(bot, sessions) -> None:
    await seed_sections(sessions, "10001")
    user = dm_user(open_dms=True)
    embed = await snipe(bot, user, "10001")
    assert "Before you go" not in [field.name for field in embed.fields]
    [hello] = user.sent
    assert hello["embed"].title == "You'll get your alerts here"


async def test_a_test_alert_reports_where_it_landed(sessions) -> None:
    await new_user(sessions, "1002")
    open_user = dm_user(open_dms=True)
    guild = FakeGuild(member=True, thread=FakeThread(900))
    notifier = DiscordNotifier(FakeDiscord(sessions, guild))
    assert (await notifier.send_test(open_user)).where == "dm"

    closed_dms = FakeDiscord(sessions, guild).user  # DMs closed, still a member
    assert await notifier.send_test(closed_dms) == ProbeResult("thread", 900)

    gone = DiscordNotifier(FakeDiscord(sessions, FakeGuild(member=False, thread=FakeThread(900))))
    assert (await gone.send_test(closed_dms)).where == "unreachable"


async def test_the_test_alert_button_allows_one_a_minute(bot, monkeypatch) -> None:
    sent: list = []

    async def fake_send_test(user):
        sent.append(user.id)
        return ProbeResult("dm")

    monkeypatch.setattr(bot.notifier, "send_test", fake_send_test)
    view = CheckView(bot.notifier, bot.test_alerts_sent)
    first, second = FakeInteraction(bot), FakeInteraction(bot)
    await view.test.callback(first)
    await view.test.callback(second)
    assert sent == [OWNER]
    assert first.log[-1][1]["content"].startswith("Sent. Check your DMs")
    assert second.log[-1][1]["content"] == "You just sent one. Try again in a minute."
