"""Alert delivery over Discord, and the buttons on each alert.

Alerts go by DM. When someone's DMs are closed, they go to a private thread in
#bot-commands that only that person and the bot can see, created once and
reused. When a DM is refused because they left the server, their alerts are
paused until they use the bot again.

The buttons are ``DynamicItem``s: their custom IDs carry the watch and alert,
so they keep working after the bot restarts.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import discord
from sqlalchemy import select, update

from rusnipez.bot import embeds
from rusnipez.db.models import Identity
from rusnipez.services import watches
from rusnipez.services.alerts import (
    AlertJob,
    ClosedAlert,
    Delivery,
    Receipt,
    closed_alerts,
    mark_closed_shown,
)

log = logging.getLogger(__name__)

SNOOZE = timedelta(hours=1)
FALLBACK_CHANNEL = "bot-commands"
# A closed alert that still can't be edited after this is left as it is.
CLOSED_EDIT_WINDOW = timedelta(hours=6)

NOTES = {
    "snoozed": "Snoozed. No alerts for this section for 1 hour.",
    "stopped": "Stopped watching this section.",
    "got_in": "Nice! Removed it from your list.",
    "gone": "This section is no longer on your list.",
}


class AlertButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"alert:(?P<action>snoozed|stopped|got_in):(?P<watch>\d+):(?P<alert>\d+)",
):
    LABELS = {"snoozed": "Snooze 1h", "stopped": "Stop watching", "got_in": "I got in"}

    def __init__(self, action: str, watch_id: int, alert_id: int) -> None:
        super().__init__(
            discord.ui.Button(
                label=self.LABELS[action],
                style=discord.ButtonStyle.success
                if action == "got_in"
                else discord.ButtonStyle.secondary,
                custom_id=f"alert:{action}:{watch_id}:{alert_id}",
            )
        )
        self.action = action
        self.watch_id = watch_id
        self.alert_id = alert_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str]
    ) -> AlertButton:
        return cls(match["action"], int(match["watch"]), int(match["alert"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        bot = interaction.client
        now = datetime.now(UTC)
        async with bot.sessions.begin() as session:
            user = await watches.user_for(
                session, "discord", str(interaction.user.id), active_at=datetime.now(UTC)
            )
            if self.action == "snoozed":
                done = await watches.snooze_watch(session, user.id, self.watch_id, now + SNOOZE)
            else:
                done = await watches.remove_watch_by_id(session, user.id, self.watch_id)
            if done:
                await watches.record_action(session, self.alert_id, self.action, now)
        note = NOTES[self.action] if done else NOTES["gone"]
        # Keep Register; the answered actions go away.
        view = discord.ui.View.from_message(interaction.message, timeout=None)
        for item in list(view.children):
            if not (isinstance(item, discord.ui.Button) and item.url):
                view.remove_item(item)
        await interaction.edit_original_response(content=note, view=view)


@dataclass(frozen=True, slots=True)
class ProbeResult:
    """Where a test alert landed: dm, thread (with its ID), unreachable or
    error (Discord failed; try again)."""

    where: str
    thread_id: int | None = None


TEST_REPLIES = {
    "dm": "Sent. Check your DMs: that's where your alerts arrive.",
    "thread": (
        "Your DMs from this server are closed, so it went to your private thread: <#{thread}>. "
        "Turn on Direct Messages for this server to get alerts as notifications "
        "(right-click the server › Privacy Settings)."
    ),
    "unreachable": (
        "I couldn't reach you. Turn on Direct Messages for this server "
        "(right-click the server › Privacy Settings), then try again."
    ),
    "error": "Discord didn't answer. Try again in a minute.",
    "wait": "You just sent one. Try again in a minute.",
}

TEST_COOLDOWN = timedelta(minutes=1)


class CheckView(discord.ui.View):
    """The button under /check."""

    def __init__(self, notifier: DiscordNotifier, last_sent: dict[int, datetime]) -> None:
        super().__init__(timeout=600)
        self.notifier = notifier
        self.last_sent = last_sent

    @discord.ui.button(label="Send me a test alert", emoji="🔔")
    async def test(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        now = datetime.now(UTC)
        last = self.last_sent.get(interaction.user.id)
        if last is not None and now - last < TEST_COOLDOWN:
            await interaction.followup.send(TEST_REPLIES["wait"], ephemeral=True)
            return
        self.last_sent[interaction.user.id] = now
        result = await self.notifier.send_test(interaction.user)
        reply = TEST_REPLIES[result.where].format(thread=result.thread_id)
        await interaction.followup.send(reply, ephemeral=True)


def receipt(message: discord.Message) -> Receipt:
    return Receipt(f"{message.channel.id}:{message.id}")


def alert_view(job: AlertJob) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(embeds.register_button(job.term, job.index))
    for action in ("snoozed", "stopped", "got_in"):
        view.add_item(AlertButton(action, job.watch_id, job.id))
    return view


class DiscordNotifier:
    provider = "discord"

    def __init__(self, bot: discord.Client) -> None:
        self.bot = bot

    async def send(self, job: AlertJob, subject: str) -> Delivery | Receipt:
        try:
            user = self.bot.get_user(int(subject)) or await self.bot.fetch_user(int(subject))
        except discord.NotFound:
            return Delivery.REFUSED
        except discord.HTTPException:
            return Delivery.RETRY
        embed, view = embeds.alert_embed(job), alert_view(job)
        try:
            return receipt(await user.send(embed=embed, view=view))
        except discord.Forbidden:
            pass  # DMs closed, or they left the server: find out which.
        except discord.HTTPException:
            return Delivery.RETRY
        guild = self.bot.get_guild(self.bot.guild.id)
        if guild is None:
            return Delivery.RETRY  # Not connected yet.
        try:
            if not await self._is_member(guild, user):
                await self._mark_left(user)
                return Delivery.REFUSED
            thread = await self._fallback_thread(user)
            if thread is None:
                return Delivery.REFUSED
            return receipt(await thread.send(content=user.mention, embed=embed, view=view))
        except (discord.Forbidden, discord.NotFound):
            return Delivery.REFUSED
        except discord.HTTPException:
            return Delivery.RETRY

    async def say_hello(self, user: discord.abc.User) -> bool:
        """A first DM, so a closed inbox is found when someone snipes rather
        than when their first seat opens. False when DMs are closed."""
        try:
            await user.send(embed=embeds.hello_embed())
        except discord.Forbidden:
            return False
        except discord.HTTPException:
            return True  # Not a closed inbox; don't warn about it.
        return True

    async def send_test(self, user: discord.abc.User) -> ProbeResult:
        """A test alert along the same path a real one takes: DM, else the
        private thread."""
        embed = embeds.test_alert_embed()
        try:
            await user.send(embed=embed)
            return ProbeResult("dm")
        except discord.Forbidden:
            pass
        except discord.HTTPException:
            return ProbeResult("error")
        guild = self.bot.get_guild(self.bot.guild.id)
        if guild is None:
            return ProbeResult("error")
        try:
            if not await self._is_member(guild, user):
                return ProbeResult("unreachable")
            thread = await self._fallback_thread(user)
            if thread is None:
                return ProbeResult("unreachable")
            await thread.send(content=user.mention, embed=embed)
            return ProbeResult("thread", thread.id)
        except (discord.Forbidden, discord.NotFound):
            return ProbeResult("unreachable")
        except discord.HTTPException:
            return ProbeResult("error")

    async def _is_member(self, guild: discord.Guild, user: discord.User) -> bool:
        """Whether they are still in the server. A private thread can't reach
        someone who left, and posting to one would count as sent. A REST
        lookup, so it needs no privileged members intent."""
        try:
            await guild.fetch_member(user.id)
        except discord.NotFound:
            return False
        return True

    async def _mark_left(self, user: discord.User) -> None:
        log.info("discord user %d has left the server; pausing their alerts", user.id)
        async with self.bot.sessions.begin() as session:
            await session.execute(
                update(Identity)
                .where(Identity.provider == "discord", Identity.subject == str(user.id))
                .values(left_server_at=datetime.now(UTC))
            )

    async def _save_thread(self, user: discord.User, thread_id: int) -> None:
        async with self.bot.sessions.begin() as session:
            await session.execute(
                update(Identity)
                .where(Identity.provider == "discord", Identity.subject == str(user.id))
                .values(fallback_channel_id=thread_id)
            )

    async def _fallback_thread(self, user: discord.User) -> discord.Thread | None:
        async with self.bot.sessions() as session:
            channel_id = await session.scalar(
                select(Identity.fallback_channel_id).where(
                    Identity.provider == "discord", Identity.subject == str(user.id)
                )
            )
        if channel_id is not None:
            try:
                thread = self.bot.get_channel(channel_id) or await self.bot.fetch_channel(
                    channel_id
                )
                if isinstance(thread, discord.Thread):
                    if thread.archived:
                        await thread.edit(archived=False)
                    # Adding is a no-op for a current member, and brings back
                    # someone who left the thread or rejoined the server.
                    await thread.add_user(user)
                    return thread
            except discord.NotFound:
                pass
        guild = self.bot.get_guild(self.bot.guild.id)
        parent = guild and discord.utils.get(guild.text_channels, name=FALLBACK_CHANNEL)
        if parent is None:
            log.warning("no #%s channel for alert threads", FALLBACK_CHANNEL)
            return None
        thread = await parent.create_thread(
            name=f"alerts · {user.name}",
            type=discord.ChannelType.private_thread,
            invitable=False,
            auto_archive_duration=10080,
        )
        # Saved before adding them, so a failed add is retried on this thread
        # instead of creating another one.
        await self._save_thread(user, thread.id)
        await thread.add_user(user)
        await thread.send(
            "Your DMs from this server are closed, so your alerts come here instead. "
            "Only you, the bot and the server's admins can see this thread."
        )
        return thread


def closed_note(alert: ClosedAlert) -> str:
    seconds = max(0, int((alert.closed_at - alert.opened_at).total_seconds()))
    note = f"🔴 Closed again after {embeds.duration(seconds)}."
    if alert.watch_id is not None:
        note += " You're still watching it, so you'll get the next opening."
    return note


class ClosedAlerts:
    """Marks sent alerts when their seat closes again, so an old DM never
    reads as an open seat. The Register button goes; the rest stay."""

    def __init__(self, bot: discord.Client, clock=lambda: datetime.now(UTC)) -> None:
        self.bot = bot
        self.clock = clock

    async def run(self, seconds: float) -> None:
        while True:
            try:
                await self.mark_once()
            except Exception:
                log.exception("marking closed alerts failed")
            await asyncio.sleep(seconds)

    async def mark_once(self) -> int:
        """Edit one batch. Returns how many were settled."""
        async with self.bot.sessions() as session:
            found = await closed_alerts(session)
        now = self.clock()
        settled = [
            alert.delivery_id
            for alert in found
            if alert.provider != "discord"
            or await self.edit(alert)
            or now - alert.closed_at > CLOSED_EDIT_WINDOW
        ]
        async with self.bot.sessions.begin() as session:
            await mark_closed_shown(session, settled, now)
        return len(settled)

    async def edit(self, alert: ClosedAlert) -> bool:
        """True once there is nothing left to do: edited, or the message is gone."""
        channel_id, message_id = (int(part) for part in alert.message_ref.split(":"))
        try:
            message = await self.bot.get_partial_messageable(channel_id).fetch_message(message_id)
            view = discord.ui.View.from_message(message, timeout=None)
            for item in list(view.children):
                if isinstance(item, discord.ui.Button) and item.url:
                    view.remove_item(item)
            note = closed_note(alert)
            await message.edit(
                content=f"{note}\n{message.content}" if message.content else note,
                embeds=[embeds.closed_alert_embed(embed) for embed in message.embeds],
                view=view,
            )
        except (discord.NotFound, discord.Forbidden):
            return True
        except discord.HTTPException:
            return False
        return True
