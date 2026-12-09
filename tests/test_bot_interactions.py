"""The bot's commands and buttons, run against the test database with a fake
interaction that records how each one answers Discord."""

from __future__ import annotations

from types import SimpleNamespace

import discord
import pytest

from rusnipez.bot.alerts import AlertButton
from rusnipez.bot.client import SnipeBot
from rusnipez.bot.commands import ClearConfirm
from rusnipez.settings import Settings
from tests.conftest import TERMS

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
