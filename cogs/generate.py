"""The /generate command."""

import discord
from discord.ext import commands

import asyncio

from choices import (
    CATEGORY_CHOICES,
)
from constants import (
    CATEGORIES,
    EMPERIUM_CATEGORY,
    LINKED,
    REQUIRED_REWARDS,
    REWARD_NAMES,
    REWARD_TYPES,
    SPREAD_REWARDS,
)
from database import (
    get_party_plan,
    set_day_closed,
    set_used_queue_start,
)
from generator import (
    check_categories,
    generate_all,
)
from parties import (
    assign_emperium,
    assign_spread,
    emperium_summary_lines,
    spread_summary_lines,
)


class GenerateCommands(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @discord.app_commands.command(name="generate", description="Generate auction queue")
    @discord.app_commands.choices(category=CATEGORY_CHOICES)
    async def generate(self, interaction: discord.Interaction, category: discord.app_commands.Choice[str] | None = None):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server", ephemeral=True)
            return
        guild_id = str(interaction.guild.id)
        category_value = category.value if category is not None else "All"
        if category_value == "All": to_generate = list(CATEGORIES)
        elif category_value in LINKED: to_generate = list(LINKED)
        else: to_generate = [category_value]
        plan = get_party_plan(guild_id)
        eplan = get_party_plan(guild_id, "emperium")
        # With a party plan, Card and Astrocore are spread by party and stay
        # out of the queue count (Guild League / League Prize, Emperium Overrun).
        exclude = SPREAD_REWARDS if (plan is not None or eplan is not None) else ()
        exclude_for = (*(LINKED if plan is not None else ()), *((EMPERIUM_CATEGORY,) if eplan is not None else ()))
        category_rewards, skipped_categories = check_categories(guild_id, to_generate, exclude, exclude_for)
        if not category_rewards:
            lines = ["❌ No categories are ready to generate."]
            if skipped_categories:
                lines.extend(["", "Skipped:"])
                for cat, reason in skipped_categories: lines.append(f"- {cat}: {reason}")
            await interaction.response.send_message("\n".join(lines), ephemeral=True)
            return
        await interaction.response.defer(thinking=True)
        try:
            summary = await asyncio.to_thread(generate_all, guild_id, category_rewards, exclude, exclude_for)
            results = summary["results"]
            extra_count = summary["extra_count"]
            remaining_extra = summary["remaining_extra"]
            spread = None
            linked_done = [cat for cat in LINKED if cat in results]
            if linked_done and plan is not None:
                set_day_closed(guild_id, False)
                set_used_queue_start(guild_id, plan["queue_start"])
                plan = get_party_plan(guild_id)
                spread = await asyncio.to_thread(assign_spread, guild_id, plan, linked_done)
                if remaining_extra is not None:
                    remaining_extra = dict(remaining_extra)
                    for reward, item in spread["rewards"].items():
                        remaining_extra[reward] = item["left"]
            emperium_outcome = None
            if EMPERIUM_CATEGORY in results and eplan is not None:
                set_day_closed(guild_id, False, "emperium")
                set_used_queue_start(guild_id, eplan["queue_start"], "emperium")
                eplan = get_party_plan(guild_id, "emperium")
                emperium_outcome = await asyncio.to_thread(assign_emperium, guild_id, eplan)
            lines = ["✅ Queue Generated", ""]
            if any(cat in results for cat in LINKED):
                lines.append("🏆 Guild League / League Prize")
                for cat in LINKED:
                    if cat not in results: continue
                    data = results[cat]
                    if data["count"] > 0:
                        lines.append(f"- {cat}: {data['count']} (Queue {data['start']}-{data['end']})")
                if extra_count > 0:
                    lines.append(f"- GL/LP Extra: {extra_count} (Queue {summary['extra_start']}-{summary['extra_end']})")
                if summary["linked_limits_differ"]:
                    lines.append(
                        f"⚠️ Guild League and League Prize limits differ. Extra used the "
                        f"{summary['extra_limits_from']} limits. Run /setalllimit to sync them."
                    )
                if spread is not None:
                    spread_lines = spread_summary_lines(spread, plan["party_count"])
                    if spread_lines:
                        lines.extend(["", "🎁 Card / Astrocore (by party)"])
                        lines.extend(spread_lines)
            for cat in ("Emperium Overrun", "Designed Auction"):
                if cat not in results: continue
                data = results[cat]; lines.extend(["", f"📂 {cat}"])
                lines.append(f"- {data['count']} (Queue {data['start']}-{data['end']})" if data["count"] > 0 else "- 0")
                if cat == EMPERIUM_CATEGORY and emperium_outcome is not None:
                    lines.extend(emperium_summary_lines(emperium_outcome, eplan["party_count"]))
            if skipped_categories:
                lines.extend(["", "Skipped:"])
                for cat, reason in skipped_categories: lines.append(f"- {cat}: {reason}")
            if remaining_extra is not None:
                lines.extend(["", "Remaining GL/LP Extra:"])
                lines.extend(
                    f"- {REWARD_NAMES[reward]}: {remaining_extra[reward]}"
                    for reward in REWARD_TYPES
                    if remaining_extra[reward] > 0 or reward in REQUIRED_REWARDS
                )
            total_generated = sum(data["count"] for data in results.values()) + extra_count
            lines.extend(["", f"Total generated queues: {total_generated}", "", "Use: /queuelist"])
            await interaction.followup.send("\n".join(lines))
        except Exception as e:
            print("Error generating queues:", e)
            await interaction.followup.send(f"❌ Failed to generate queue: {e}", ephemeral=True)


async def setup(bot):
    await bot.add_cog(GenerateCommands(bot))
