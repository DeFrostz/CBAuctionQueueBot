"""Admin commands of the party plan (Guild League / League Prize and Emperium Overrun)."""

import discord
from discord.ext import commands

from choices import (
    EMPERIUM_LEAGUE_CHOICES,
)
from database import (
    get_max_queue_no,
    get_party_plan,
    set_party_plan,
)
from parties import (
    SCOPE_CATEGORIES,
    build_emperium_plan_messages,
    build_party_note,
    end_day,
    group_start,
    linked_condition,
    preview_party_plan,
)


# One Discord message holds at most 10 embeds and 6000 characters of embed text.
# Packing the plan into the first reply means it still shows in full when the
# follow-up requests of the host are being rate limited.
EMBED_MAX_COUNT = 10
EMBED_MAX_CHARS = 5900


async def send_plan_messages(interaction, messages):
    """Reply with as much of the plan as fits in one message; the rest as follow-ups."""
    packed, size = [], 0
    for message in messages:
        if len(packed) >= EMBED_MAX_COUNT or size + len(message) > EMBED_MAX_CHARS:
            break
        packed.append(message)
        size += len(message)
    if not packed:
        packed = messages[:1]
    await interaction.response.send_message(
        embeds=[discord.Embed(description=message) for message in packed]
    )
    for message in messages[len(packed):]:
        await interaction.followup.send(message)


AREA_TITLES = {"linked": "Guild League / League Prize", "emperium": "Emperium Overrun"}
SET_PARTY_COMMANDS = {"linked": "/setparty", "emperium": "/emperiumsetparty"}


class PartyCommands(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _set_party(self, interaction, scope, queue_start, card_start, astro_start, party_count):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server", ephemeral=True)
            return
        guild_id = str(interaction.guild.id)
        current = get_party_plan(guild_id, scope)
        if party_count is None:
            party_count = current["party_count"] if current is not None else 16
        if not 1 <= party_count <= 100:
            await interaction.response.send_message("❌ Party count must be between 1 and 100", ephemeral=True)
            return
        if astro_start is None:
            astro_start = card_start
        for name, value in (
            ("Queue start", queue_start),
            ("Card start", card_start),
            ("Astrocore start", astro_start),
        ):
            if not 1 <= value <= party_count:
                await interaction.response.send_message(
                    f"❌ {name} must be a party between 1 and {party_count}", ephemeral=True
                )
                return
        set_party_plan(guild_id, party_count, queue_start, card_start, astro_start, scope)
        lines = [
            f"✅ Party plan updated ({AREA_TITLES[scope]})",
            f"Parties: {party_count}",
            f"Queue 1: P{queue_start}",
            f"Card rotation starts at: P{card_start}",
            f"Astrocore rotation starts at: P{astro_start}",
        ]
        if get_max_queue_no(guild_id, SCOPE_CATEGORIES[scope]) > 0:
            lines.extend(["", "ℹ️ Run /generate again so the queues and Cards follow the new plan."])
        await interaction.response.send_message("\n".join(lines))

    async def _end_war(self, interaction, scope):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server", ephemeral=True)
            return
        guild_id = str(interaction.guild.id)
        result = end_day(guild_id, scope)
        error = result.get("error")
        if error == "no_plan":
            await interaction.response.send_message(
                f"❌ No party plan yet. Use {SET_PARTY_COMMANDS[scope]} first.", ephemeral=True
            )
            return
        if error == "closed":
            await interaction.response.send_message(
                "❌ This war has already ended. Run /generate for the next war first.", ephemeral=True
            )
            return
        if error == "no_queues":
            await interaction.response.send_message(
                f"❌ No {AREA_TITLES[scope]} queues generated. Use /generate first.", ephemeral=True
            )
            return
        word = "extra" if scope == "emperium" else "+1"
        if result["last_card_party"] is not None:
            card_line = f"Last Card {word}: P{result['last_card_party']}"
        else:
            card_line = f"No Card {word} this war, so the Card rotation stays where it was"
        if result["last_astro_party"] is not None:
            astro_line = f"Last Astrocore {word}: P{result['last_astro_party']}"
        else:
            astro_line = f"No Astrocore {word} this war, so the Astrocore rotation stays where it was"
        await interaction.response.send_message(
            "\n".join([
                f"✅ War ended ({AREA_TITLES[scope]})",
                f"Last queue: #{result['last_queue']} (P{result['last_party']})",
                card_line,
                astro_line,
                "",
                "Next war:",
                f"- Queue 1 = P{result['new_queue_start']}",
                f"- Card rotation starts at P{result['new_card_start']}",
                f"- Astrocore rotation starts at P{result['new_astro_start']}",
                "",
                "Then run /generate for the next war.",
            ])
        )

    async def _party_note(self, interaction, scope, date):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server", ephemeral=True)
            return
        guild_id = str(interaction.guild.id)
        plan = get_party_plan(guild_id, scope)
        if plan is None:
            await interaction.response.send_message(
                f"❌ No party plan yet. Use {SET_PARTY_COMMANDS[scope]} first.", ephemeral=True
            )
            return
        note = build_party_note(guild_id, plan, date.strip(), scope)
        if note is None:
            await interaction.response.send_message(
                f"❌ No {AREA_TITLES[scope]} queues generated. Use /generate first.", ephemeral=True
            )
            return
        await interaction.response.send_message(note)

    @discord.app_commands.command(
        name="setparty",
        description="Set the party rotation for Guild League / League Prize",
    )
    @discord.app_commands.describe(
        queue_start="Party of queue 1 this war (example: 5 for P5)",
        card_start="Party where the Card +1 rotation starts this war (example: 11 for P11)",
        astro_start="Party where the Astrocore +1 rotation starts (same as card_start if empty)",
        party_count="Number of parties in the rotation (keeps the current value, 16 at first)",
    )
    async def setparty(
        self,
        interaction: discord.Interaction,
        queue_start: int,
        card_start: int,
        astro_start: int | None = None,
        party_count: int | None = None,
    ):
        await self._set_party(interaction, "linked", queue_start, card_start, astro_start, party_count)

    @discord.app_commands.command(
        name="endday",
        description="End this Guild League war and move the party pointers to the next war",
    )
    async def endday(self, interaction: discord.Interaction):
        await self._end_war(interaction, "linked")

    @discord.app_commands.command(
        name="partynote",
        description="Post where this Guild League war's Card, Astrocore and queues ended",
    )
    @discord.app_commands.describe(date="Heading date, example 19/11")
    async def partynote(self, interaction: discord.Interaction, date: str):
        await self._party_note(interaction, "linked", date)

    @discord.app_commands.command(
        name="emperiumsetparty",
        description="Set the party rotation for Emperium Overrun",
    )
    @discord.app_commands.describe(
        queue_start="Party of queue 1 this war (example: 13 for P13)",
        card_start="Party where the Card extras start this war (example: 9 for P9)",
        astro_start="Party where the Astrocore extras start (same as card_start if empty)",
        party_count="Number of parties in the rotation (keeps the current value, 16 at first)",
    )
    async def emperiumsetparty(
        self,
        interaction: discord.Interaction,
        queue_start: int,
        card_start: int,
        astro_start: int | None = None,
        party_count: int | None = None,
    ):
        await self._set_party(interaction, "emperium", queue_start, card_start, astro_start, party_count)

    @discord.app_commands.command(
        name="emperiumendday",
        description="End this Emperium war and move the party pointers to the next war",
    )
    async def emperiumendday(self, interaction: discord.Interaction):
        await self._end_war(interaction, "emperium")

    @discord.app_commands.command(
        name="emperiumnote",
        description="Post where this Emperium war's Card, Astrocore and queues ended",
    )
    @discord.app_commands.describe(date="Heading date, example 22/11")
    async def emperiumnote(self, interaction: discord.Interaction, date: str):
        await self._party_note(interaction, "emperium", date)

    @discord.app_commands.command(
        name="partyplan",
        description="Quick calculation of the queue - party table and Cards (saves nothing)",
    )
    @discord.app_commands.choices(
        view=[
            discord.app_commands.Choice(name="All", value="both"),
            discord.app_commands.Choice(name="Queue - party table", value="queue"),
            discord.app_commands.Choice(name="Queue - party only", value="queue_only"),
            discord.app_commands.Choice(name="Card per party", value="card"),
            discord.app_commands.Choice(name="Astrocore per party", value="astro"),
        ]
    )
    @discord.app_commands.describe(
        date="Heading date, example 19/11",
        view="What to show (All by default)",
    )
    async def partyplan(
        self,
        interaction: discord.Interaction,
        date: str,
        view: discord.app_commands.Choice[str] | None = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server", ephemeral=True)
            return
        guild_id = str(interaction.guild.id)
        plan = get_party_plan(guild_id)
        if plan is None:
            await interaction.response.send_message("❌ No party plan yet. Use /setparty first.", ephemeral=True)
            return
        date = date.strip()
        # Win when Guild League and League Prize pools are equal, Lose otherwise.
        condition = linked_condition(guild_id)
        header = f"{date} condition {condition}"
        result = preview_party_plan(
            guild_id, plan, view.value if view is not None else "both", header
        )
        if condition == "Lose" and "error" not in result:
            result["notes"].append(
                "Condition Lose: the Guild League and League Prize pools are not equal."
            )
        if "error" in result:
            lines = ["❌ Nothing to calculate yet. Set stock and limits for Guild League / League Prize first."]
            if result["notes"]:
                lines.extend(["", "Skipped:"])
                lines.extend(f"- {note}" for note in result["notes"])
            await interaction.response.send_message("\n".join(lines), ephemeral=True)
            return
        messages = result["messages"]
        if not messages:
            # e.g. only Astrocore was asked for but it has no stock
            await interaction.response.send_message(
                "\n".join(f"ℹ️ {note}" for note in result["notes"]), ephemeral=True
            )
            return
        await send_plan_messages(interaction, messages)
        # Remarks are only for the person who ran the command.
        await interaction.followup.send("\n".join(f"ℹ️ {note}" for note in result["notes"]), ephemeral=True)

    @discord.app_commands.command(
        name="emperiumplan",
        description="Quick calculation of the Emperium queue - party notes for every rank (saves nothing)",
    )
    @discord.app_commands.choices(
        league=EMPERIUM_LEAGUE_CHOICES,
        view=[
            discord.app_commands.Choice(name="Card and Astrocore", value="all"),
            discord.app_commands.Choice(name="Card and queue - party only", value="card"),
            discord.app_commands.Choice(name="Astrocore extras only", value="astro"),
        ],
    )
    @discord.app_commands.describe(
        date="Heading date, example 22/11",
        league="Advance or Normal",
        view="What to show (Card and Astrocore by default)",
    )
    async def emperiumplan(
        self,
        interaction: discord.Interaction,
        date: str,
        league: discord.app_commands.Choice[str],
        view: discord.app_commands.Choice[str] | None = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server", ephemeral=True)
            return
        guild_id = str(interaction.guild.id)
        plan = get_party_plan(guild_id, "emperium")
        if plan is None:
            await interaction.response.send_message(
                "❌ No Emperium party plan yet. Use /emperiumsetparty first.",
                ephemeral=True,
            )
            return
        starts = {"card": group_start(plan, "card"), "astro": group_start(plan, "astro")}
        messages = build_emperium_plan_messages(
            league.value,
            plan["queue_start"],
            plan["party_count"],
            starts,
            view.value if view is not None else "all",
            date.strip(),
        )
        await send_plan_messages(interaction, messages)
        await interaction.followup.send(
            f"ℹ️ Queue 1 = P{plan['queue_start']}, Card extras start at P{starts['card']}, "
            f"Astrocore extras start at P{starts['astro']}. Preview only, nothing was saved.",
            ephemeral=True,
        )


async def setup(bot):
    await bot.add_cog(PartyCommands(bot))
