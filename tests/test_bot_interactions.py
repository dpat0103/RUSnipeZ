"""The bot's commands and buttons, run against the test database with a fake
interaction that records how each one answers Discord."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import discord
import pytest
from sqlalchemy import select

from rusnipez.bot.alerts import AlertButton, DiscordNotifier
from rusnipez.bot.client import SnipeBot
from rusnipez.bot.commands import ClearConfirm
from rusnipez.db.models import Identity
from rusnipez.services.alerts import AlertJob, Delivery
from rusnipez.settings import Settings
from tests.conftest import TERMS
from tests.test_watches import new_user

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

    async def send(self, *args, **kwargs) -> None:
        self.log.append(("followup", kwargs))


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

    async def send(self, *args, **kwargs) -> None:
        self.posts.append(kwargs)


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
    assert await notifier.send(job(), "1002") is Delivery.SENT
    assert guild.created == 1
    assert thread.posts and "embed" in thread.posts[-1]


async def test_a_member_rejected_by_the_thread_is_refused(sessions) -> None:
    await new_user(sessions, "1002")
    thread = FakeThread(900, add_error=http_error(discord.NotFound, 404))
    notifier = DiscordNotifier(FakeDiscord(sessions, FakeGuild(member=True, thread=thread)))
    assert await notifier.send(job(), "1002") is Delivery.REFUSED
