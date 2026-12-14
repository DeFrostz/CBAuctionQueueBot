"""Admin commands that set, show and clear stock, limits and queues."""

import discord
from discord.ext import commands

from choices import (
    CATEGORY_CHOICES,
    EMPERIUM_LEAGUE_CHOICES,
)
from constants import (
    CATEGORIES,
    EMPERIUM_CATEGORY,
    LINKED,
    RANK_TABLE,
    REQUIRED_REWARDS,
    REWARD_NAMES,
    REWARD_TYPES,
    SPREAD_GROUPS,
    emperium_rank_values,
    rank_values,
)
from database import (
    clear_queue,
    clear_rewards,
    get_max_queue_no,
    get_party_plan,
    get_rewards,
    set_reward_limit,
    set_reward_stock,
)
from parties import (
    queue_status_text,
)


RANK_CHOICES = [
    discord.app_commands.Choice(name=name, value=name)
    for name, _pool, _limit in RANK_TABLE
]

# Stock can still be configured separately per category.
SET_CATEGORY_CHOICES = [
    discord.app_commands.Choice(name=cat, value=cat)
    for cat in (*CATEGORIES, "All")
]


class ConfigCommands(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @discord.app_commands.command(
        name="setallstock", description="Set stock for all rewards at once"
    )
    @discord.app_commands.choices(category=SET_CATEGORY_CHOICES)
    @discord.app_commands.describe(
        card="Total Card stock", light_dark="Total Light-Dark stock",
        time_space="Total Time-Space stock",
        astrocore="Total stock of each Astrocore kind, all 4 kinds get the same (leave empty to keep current)",
        category="Which category to apply (All by default)",
    )
    async def setallstock(
        self,
        interaction: discord.Interaction,
        card: int,
        light_dark: int,
        time_space: int,
        astrocore: int | None = None,
        category: discord.app_commands.Choice[str] | None = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server", ephemeral=True)
            return
        stock_values = {
            "CARD": card,
            "FEATHER_S": light_dark,
            "FEATHER_A": time_space,
        }
        if astrocore is not None:
            for reward in SPREAD_GROUPS["astro"]:
                stock_values[reward] = astrocore
        # Optional rewards that were left empty are not touched.
        stock_values = {r: v for r, v in stock_values.items() if v is not None}
        if any(stock < 0 for stock in stock_values.values()):
            await interaction.response.send_message("❌ Stock must be 0 or greater for all rewards", ephemeral=True)
            return
        guild_id = str(interaction.guild.id)
        category_value = category.value if category is not None else "All"
        targets = list(CATEGORIES) if category_value == "All" else [category_value]
        for target in targets:
            for reward, stock in stock_values.items():
                set_reward_stock(guild_id, reward, stock, target)
        lines = ["✅ Reward stock updated"]
        lines.extend(f"{REWARD_NAMES[reward]}: {stock_values[reward]}" for reward in REWARD_TYPES if reward in stock_values)
        lines.append(f"Applied to: {', '.join(targets)}")
        await interaction.response.send_message("\n".join(lines))

    @discord.app_commands.command(name="setalllimit", description="Set limits for all rewards at once")
    @discord.app_commands.choices(category=CATEGORY_CHOICES)
    @discord.app_commands.describe(
        card="Card amount per queue (0 = Extra only)",
        light_dark="Light-Dark amount per queue (0 = Extra only)",
        time_space="Time-Space amount per queue (0 = Extra only)",
        astrocore="Each Astrocore kind per queue, all 4 kinds get the same (0 = Extra only, empty = keep current)",
        category="Which category to apply. Guild League / League Prize are linked.",
    )
    async def setalllimit(
        self,
        interaction: discord.Interaction,
        card: int,
        light_dark: int,
        time_space: int,
        astrocore: int | None = None,
        category: discord.app_commands.Choice[str] | None = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server", ephemeral=True)
            return
        limit_values = {
            "CARD": card,
            "FEATHER_S": light_dark,
            "FEATHER_A": time_space,
        }
        if astrocore is not None:
            for reward in SPREAD_GROUPS["astro"]:
                limit_values[reward] = astrocore
        # Optional rewards that were left empty are not touched.
        limit_values = {r: v for r, v in limit_values.items() if v is not None}
        if any(limit < 0 for limit in limit_values.values()):
            await interaction.response.send_message("❌ Every limit must be 0 or greater", ephemeral=True)
            return
        guild_id = str(interaction.guild.id)
        category_value = category.value if category is not None else CATEGORIES[0]
        if category_value == "All":
            targets = list(CATEGORIES)
        elif category_value in LINKED:
            targets = list(LINKED)
        else:
            targets = [category_value]
        for target in targets:
            for reward, limit in limit_values.items():
                set_reward_limit(guild_id, reward, limit, target)
        lines = ["✅ Queue limits updated"]
        lines.extend(f"{REWARD_NAMES[reward]}: {limit_values[reward]}" for reward in REWARD_TYPES if reward in limit_values)
        lines.append(f"Applied to: {', '.join(targets)}")
        await interaction.response.send_message("\n".join(lines))

    @discord.app_commands.command(
        name="setrank",
        description="Set Guild League and League Prize pools and limits from a rank (win case)",
    )
    @discord.app_commands.choices(rank=RANK_CHOICES)
    @discord.app_commands.describe(rank="Guild League rank")
    async def setrank(self, interaction: discord.Interaction, rank: discord.app_commands.Choice[str]):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server", ephemeral=True)
            return
        guild_id = str(interaction.guild.id)
        if get_party_plan(guild_id) is None:
            await interaction.response.send_message(
                "❌ Set the party plan first with /setparty. Card and Astrocore are spread by party.",
                ephemeral=True,
            )
            return
        values = rank_values(rank.value)
        for target in LINKED:
            for reward, (stock, limit) in values.items():
                set_reward_stock(guild_id, reward, stock, target)
                set_reward_limit(guild_id, reward, limit, target)
        lines = [f"✅ {rank.value}: Guild League and League Prize set (win case)", ""]
        for reward in REWARD_TYPES:
            stock, limit = values[reward]
            lines.append(f"{REWARD_NAMES[reward]}: pool {stock}, limit {limit}")
        lines.extend(["", "Lost the war? Lower the League Prize pool with /setallstock, then run /generate."])
        await interaction.response.send_message("\n".join(lines))

    @discord.app_commands.command(
        name="setemperium",
        description="Set Emperium Overrun pools and limits from a league and rank",
    )
    @discord.app_commands.choices(league=EMPERIUM_LEAGUE_CHOICES)
    @discord.app_commands.describe(league="Advance or Normal", rank="Rank 1-8")
    async def setemperium(
        self,
        interaction: discord.Interaction,
        league: discord.app_commands.Choice[str],
        rank: int,
    ):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server", ephemeral=True)
            return
        guild_id = str(interaction.guild.id)
        if get_party_plan(guild_id, "emperium") is None:
            await interaction.response.send_message(
                "❌ Set the Emperium party plan first with /emperiumsetparty.",
                ephemeral=True,
            )
            return
        values = emperium_rank_values(league.value, rank)
        if values is None:
            await interaction.response.send_message("❌ Rank must be between 1 and 8", ephemeral=True)
            return
        for reward, (stock, limit) in values.items():
            set_reward_stock(guild_id, reward, stock, EMPERIUM_CATEGORY)
            set_reward_limit(guild_id, reward, limit, EMPERIUM_CATEGORY)
        lines = [f"✅ Emperium Overrun {league.value} rank {rank} set", ""]
        for reward in REWARD_TYPES:
            stock, limit = values[reward]
            lines.append(f"{REWARD_NAMES[reward]}: pool {stock}, limit {limit}")
        lines.extend(["", "Next: /generate category:Emperium Overrun"])
        await interaction.response.send_message("\n".join(lines))

    @discord.app_commands.command(name="checkconfig", description="View current reward stock and queue limits")
    @discord.app_commands.choices(category=CATEGORY_CHOICES)
    @discord.app_commands.describe(category="Which category to check (All by default)")
    async def checkconfig(self, interaction: discord.Interaction, category: discord.app_commands.Choice[str] | None = None):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server", ephemeral=True)
            return

        guild_id = str(interaction.guild.id)
        category_value = category.value if category is not None else "All"

        if category_value == "All":
            targets = list(CATEGORIES)
        elif category_value in LINKED:
            targets = list(LINKED)
        else:
            targets = [category_value]

        embed = discord.Embed(
            title="⚙️ Auction Configuration",
            description="Current reward stock and queue limits",
        )

        for target in targets:
            rewards = {
                row["reward_type"]: row
                for row in get_rewards(guild_id, target)
            }

            if not rewards:
                embed.add_field(
                    name=f"📂 {target}",
                    value="Not configured",
                    inline=False,
                )
                continue

            lines = []

            for reward in REWARD_TYPES:
                row = rewards.get(reward)

                if row is None:
                    if reward not in REQUIRED_REWARDS:
                        continue
                    lines.append(
                        f"{REWARD_NAMES[reward]}\n"
                        "Stock: Not configured\n"
                        "Limit / Queue: Not configured"
                    )
                    continue

                lines.append(
                    f"{REWARD_NAMES[reward]}\n"
                    f"Stock: **{row['stock']}**\n"
                    f"Limit / Queue: **{row['limit_per_queue']}**"
                )

            embed.add_field(
                name=f"📂 {target}",
                value="\n\n".join(lines),
                inline=False,
            )

        plan = get_party_plan(guild_id)
        if plan is not None and any(target in LINKED for target in targets):
            embed.add_field(
                name="🎉 Party plan (Guild League / League Prize)",
                value=(
                    f"Parties: **{plan['party_count']}**\n"
                    f"Queue 1: **P{plan['queue_start']}**\n"
                    f"Card rotation starts at: **P{plan['card_start']}**\n"
                    f"Astrocore rotation starts at: **P{plan['astro_start'] if plan['astro_start'] is not None else plan['card_start']}**\n"
                    f"War: **{'ended' if plan['day_closed'] else 'ongoing'}**"
                ),
                inline=False,
            )

        eplan = get_party_plan(guild_id, "emperium")
        if eplan is not None and EMPERIUM_CATEGORY in targets:
            embed.add_field(
                name="🎉 Party plan (Emperium Overrun)",
                value=(
                    f"Parties: **{eplan['party_count']}**\n"
                    f"Queue 1: **P{eplan['queue_start']}**\n"
                    f"Card extras start at: **P{eplan['card_start']}**\n"
                    f"Astrocore extras start at: **P{eplan['astro_start'] if eplan['astro_start'] is not None else eplan['card_start']}**\n"
                    f"War: **{'ended' if eplan['day_closed'] else 'ongoing'}**"
                ),
                inline=False,
            )

        status = []
        if any(target in LINKED for target in targets):
            status.append(f"Guild League / League Prize: **{queue_status_text(guild_id, 'linked')}**")
        if EMPERIUM_CATEGORY in targets:
            status.append(f"Emperium Overrun: **{queue_status_text(guild_id, 'emperium')}**")
        if "Designed Auction" in targets:
            designed = get_max_queue_no(guild_id, ["Designed Auction"])
            text = f"{designed} queue(s) generated" if designed else "No queues yet (run /generate)"
            status.append(f"Designed Auction: **{text}**")
        embed.add_field(name="📋 Queue status", value="\n".join(status), inline=False)

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True,
        )

    @discord.app_commands.command(name="clearqueues", description="Clear generated auction queues")
    @discord.app_commands.choices(category=CATEGORY_CHOICES)
    @discord.app_commands.describe(category="Which category to clear, or All")
    async def clearqueues(self, interaction: discord.Interaction, category: discord.app_commands.Choice[str] | None = None):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server", ephemeral=True)
            return
        guild_id = str(interaction.guild.id)
        category_value = category.value if category is not None else "All"
        if category_value == "All":
            clear_queue(guild_id); message = "all categories"
        elif category_value in LINKED:
            for target in LINKED:
                clear_queue(guild_id, target)
            message = "**Guild League / League Prize**"
        else:
            clear_queue(guild_id, category_value); message = f"**{category_value}**"
        await interaction.response.send_message(f"🗑️ Cleared queues for {message}.")

    @discord.app_commands.command(name="clearconfig", description="Clear stock, limits and generated queues")
    @discord.app_commands.choices(category=CATEGORY_CHOICES)
    async def clearconfig(self, interaction: discord.Interaction, category: discord.app_commands.Choice[str] | None = None):
        if interaction.guild is None:
            await interaction.response.send_message("❌ This command can only be used in a server.", ephemeral=True)
            return
        guild_id = str(interaction.guild.id)
        category_value = category.value if category is not None else "All"
        if category_value == "All": targets = list(CATEGORIES)
        elif category_value in LINKED: targets = list(LINKED)
        else: targets = [category_value]
        for target in targets:
            clear_rewards(guild_id, target)
            clear_queue(guild_id, target)
        await interaction.response.send_message("✅ Configuration cleared\n\n" f"Category: {', '.join(targets)}")


async def setup(bot):
    await bot.add_cog(ConfigCommands(bot))
