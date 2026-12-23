"""Slash commands: /snipe, /check, /remove and /clear for watches, /forgetme to
delete your data, then /lastopen and /course for lookups. Replies are ephemeral,
so a person's list is visible only to them.

Every command that reads the database defers first. Discord drops an
interaction that gets no response within 3 seconds, and a busy database during
a registration rush can take longer than that."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from rusnipez.bot import embeds
from rusnipez.bot.alerts import CheckView
from rusnipez.services import reports, users, watches

if TYPE_CHECKING:
    from rusnipez.bot.client import SnipeBot


def account_age(user_id: int, now: datetime) -> timedelta:
    """Discord IDs encode when the account was created."""
    return now - discord.utils.snowflake_time(user_id)


def choice_label(match: watches.SectionMatch, several_terms: bool) -> str:
    label = f"{match.index} · {match.course_code} {match.course_title} · Sec {match.section_number}"
    if several_terms:
        label += f" · {embeds.term_name(match.term)}"
    return label[:100]


class ClearConfirm(discord.ui.View):
    def __init__(self, bot: SnipeBot, user_id: int) -> None:
        super().__init__(timeout=60)
        self.bot = bot
        self.user_id = user_id

    @discord.ui.button(label="Clear all", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.defer()
        async with self.bot.sessions.begin() as session:
            cleared = await watches.clear_watches(session, self.user_id)
        title = f"Cleared {cleared} section{'' if cleared == 1 else 's'}."
        await interaction.edit_original_response(
            embed=discord.Embed(title=title, colour=embeds.MUTED), view=None
        )

    @discord.ui.button(label="Cancel")
    async def cancel(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=discord.Embed(title="Kept your list.", colour=embeds.MUTED), view=None
        )


class ForgetConfirm(discord.ui.View):
    """Shown only to the person who ran /forgetme, so the presser is that person."""

    def __init__(self, bot: SnipeBot) -> None:
        super().__init__(timeout=60)
        self.bot = bot

    @discord.ui.button(label="Delete my data", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.defer()
        async with self.bot.sessions.begin() as session:
            result = await users.forget(
                session, "discord", str(interaction.user.id), datetime.now(UTC)
            )
        await interaction.edit_original_response(embed=embeds.forgot_embed(result), view=None)

    @discord.ui.button(label="Cancel")
    async def cancel(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            embed=discord.Embed(title="Nothing was deleted.", colour=embeds.MUTED), view=None
        )


def register(bot: SnipeBot) -> None:
    tree, guild, settings = bot.tree, bot.guild, bot.settings
    terms = settings.active_terms

    async def section_choices(
        interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        async with bot.sessions() as session:
            matches = await watches.find_sections(session, terms, current)
        return [
            app_commands.Choice(name=choice_label(m, len(terms) > 1), value=f"{m.term}:{m.index}")
            for m in matches
        ]

    async def watched_choices(
        interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        async with bot.sessions.begin() as session:
            user = await watches.user_for(
                session, "discord", str(interaction.user.id), active_at=datetime.now(UTC)
            )
            rows = await watches.list_watches(session, user.id, terms)
        return [
            app_commands.Choice(
                name=f"{r.index} · {r.course_title or 'Unlisted section'}"[:100],
                value=f"{r.term}:{r.index}",
            )
            for r in rows
            if current.lower() in f"{r.index} {r.course_title or ''}".lower()
        ][:25]

    @tree.command(
        name="snipe", description="Watch a section and get a DM when it opens.", guild=guild
    )
    @app_commands.describe(section="A 5-digit index, or start typing a course")
    @app_commands.autocomplete(section=section_choices)
    async def snipe(interaction: discord.Interaction, section: str) -> None:
        now = datetime.now(UTC)
        minimum = timedelta(days=settings.discord_min_account_age_days)
        if account_age(interaction.user.id, now) < minimum:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="This Discord account is too new to add watches.",
                    description=f"Accounts need to be at least {minimum.days} days old.",
                    colour=embeds.ERROR,
                ),
                ephemeral=True,
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with bot.sessions.begin() as session:
            resolved = await watches.resolve_section(session, terms, section)
            if resolved is None:
                result, term, index = "unknown", terms[0], section.strip()[:20]
            else:
                term, index = resolved
                user = await watches.user_for(
                    session, "discord", str(interaction.user.id), active_at=datetime.now(UTC)
                )
                result = await watches.add_watch(
                    session, user, term, index, limit=settings.watch_limit
                )
            info = await bot.section_details(session, term, index)
            count = len(await watches.list_watches(session, user.id, [term])) if resolved else 0
            first = (
                result == "added" and len(await watches.list_watches(session, user.id, terms)) == 1
            )
        embed = embeds.snipe_embed(
            result, term=term, index=index, count=count, limit=settings.watch_limit, **info
        )
        # Their first watch: make sure an alert can reach them now, not when it opens.
        if first and not await bot.notifier.say_hello(interaction.user):
            embed.add_field(name="Before you go", value=embeds.DMS_CLOSED_NOTE, inline=False)
        if result == "added" and info["open_now"]:
            view = discord.ui.View()
            view.add_item(embeds.register_button(term, index))
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
        else:
            await interaction.followup.send(embed=embed, ephemeral=True)

    @tree.command(name="check", description="List what you are watching.", guild=guild)
    async def check(interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with bot.sessions.begin() as session:
            user = await watches.user_for(
                session, "discord", str(interaction.user.id), active_at=datetime.now(UTC)
            )
            rows = await watches.list_watches(session, user.id, terms)
        await interaction.followup.send(
            embed=embeds.check_embed(rows, settings.watch_limit),
            view=CheckView(bot.notifier, bot.test_alerts_sent),
            ephemeral=True,
        )

    @tree.command(name="remove", description="Stop watching a section.", guild=guild)
    @app_commands.describe(section="One of the sections you are watching")
    @app_commands.autocomplete(section=watched_choices)
    async def remove(interaction: discord.Interaction, section: str) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with bot.sessions.begin() as session:
            user = await watches.user_for(
                session, "discord", str(interaction.user.id), active_at=datetime.now(UTC)
            )
            resolved = await watches.resolve_section(session, terms, section, include_removed=True)
            index = resolved[1] if resolved else section.strip()[:20]
            removed = bool(resolved) and await watches.remove_watch(session, user.id, *resolved)
        await interaction.followup.send(embed=embeds.removed_embed(index, removed), ephemeral=True)

    @tree.command(name="clear", description="Stop watching everything.", guild=guild)
    async def clear(interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with bot.sessions.begin() as session:
            user = await watches.user_for(
                session, "discord", str(interaction.user.id), active_at=datetime.now(UTC)
            )
            count = len(await watches.list_watches(session, user.id, terms))
        embed = embeds.clear_prompt_embed(count)
        if count == 0:
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.followup.send(
                embed=embed, view=ClearConfirm(bot, user.id), ephemeral=True
            )

    @tree.command(
        name="forgetme", description="Delete what RU SnipeZ stores about you.", guild=guild
    )
    async def forgetme(interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            embed=embeds.forget_prompt_embed(), view=ForgetConfirm(bot), ephemeral=True
        )


def register_info(bot: SnipeBot) -> None:
    """/lastopen and /course: read-only lookups anyone can run."""
    tree, guild, settings = bot.tree, bot.guild, bot.settings
    terms = settings.active_terms

    async def section_choices(
        interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        async with bot.sessions() as session:
            matches = await watches.find_sections(session, terms, current)
        return [
            app_commands.Choice(name=choice_label(m, len(terms) > 1), value=f"{m.term}:{m.index}")
            for m in matches
        ]

    async def course_choices(
        interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        async with bot.sessions() as session:
            courses = await watches.find_courses(session, terms, current)
        several = len(terms) > 1
        return [
            app_commands.Choice(
                name=f"{code} {title}" + (f" · {embeds.term_name(term)}" if several else ""),
                value=f"{term}|{code}",
            )
            for term, code, title in courses
        ]

    @tree.command(
        name="lastopen", description="When a section was last open, and how often.", guild=guild
    )
    @app_commands.describe(section="A 5-digit index, or start typing a course")
    @app_commands.autocomplete(section=section_choices)
    async def lastopen(interaction: discord.Interaction, section: str) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with bot.sessions() as session:
            resolved = await watches.resolve_section(session, terms, section, include_removed=True)
            if resolved is None:
                embed = discord.Embed(
                    title=f"Could not find section {section.strip()[:20]}.", colour=embeds.ERROR
                )
            else:
                term, index = resolved
                info = await bot.section_details(session, term, index)
                history = await reports.section_history(
                    session,
                    term,
                    index,
                    datetime.now(UTC),
                    precise_window=settings.precise_window_seconds,
                )
                embed = embeds.lastopen_embed(index, info["title"], info["section_number"], history)
        await interaction.followup.send(embed=embed, ephemeral=True)

    @tree.command(
        name="course", description="Every section of a course, with live status.", guild=guild
    )
    @app_commands.describe(code="A course code like 01:198:111, or start typing a title")
    @app_commands.autocomplete(code=course_choices)
    async def course(interaction: discord.Interaction, code: str) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        term, _, course_code = code.rpartition("|")
        async with bot.sessions() as session:
            if term not in terms:
                # Typed by hand: the first active term that offers it.
                term, course_code = terms[0], code.strip()
                for candidate in terms:
                    if (await watches.course_sections(session, candidate, course_code))[1]:
                        term = candidate
                        break
            title, sections = await watches.course_sections(session, term, course_code)
        await interaction.followup.send(
            embed=embeds.course_embed(term, course_code[:40], title, sections), ephemeral=True
        )
