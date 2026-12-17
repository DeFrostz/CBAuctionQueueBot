import discord

from discord.ext import commands

from choices import CATEGORY_CHOICES
from constants import (
    CATEGORIES,
    LINKED,
    REWARD_NAMES,
    REWARD_TYPES,
    list_offset,
    position,
)
from parties import (
    RANK_AREAS,
    effective_queue_start,
    emperium_extras,
    extra_overview_lines,
    find_rank,
    party_extra_groups,
    party_label,
    party_of,
    queue_status_text,
    rank_detail_lines,
    rank_names,
    rank_table_lines,
    saved_queueless_blocks,
)
from database import (
    get_max_queue_no,
    get_party_plan,
    get_all_queue,
    get_queue,
    get_rewards,
    get_assigned_count,
)


class Queue(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def group_slots(self, rows):
        pages = {}
        for row in rows:
            pages.setdefault(row["page"], []).append(row["slot"])

        result = []
        for page in sorted(pages):
            slots = sorted(pages[page])
            slot_text = str(slots[0]) if len(slots) == 1 else f"{slots[0]}-{slots[-1]}"
            result.append(f"Page {page} : Slot {slot_text}")
        return "\n".join(result)

    def group_position_range(self, start_index, amount):
        if amount <= 0:
            return "None"

        pages = {}
        for index in range(start_index, start_index + amount):
            page, slot = position(index)
            pages.setdefault(page, []).append(slot)

        result = []
        for page in sorted(pages):
            slots = sorted(pages[page])
            slot_text = str(slots[0]) if len(slots) == 1 else f"{slots[0]}-{slots[-1]}"
            result.append(f"Page {page} : Slot {slot_text}")
        return "\n".join(result)

    def get_selected_categories(self, category):
        if category is None or category.value == "All":
            return None
        if category.value in LINKED:
            return LINKED
        return (category.value,)

    def build_queue_value(self, reward_groups):
        value_lines = []
        for reward in REWARD_TYPES:
            rows = reward_groups.get(reward)
            if not rows:
                continue
            value_lines.append(REWARD_NAMES.get(reward, reward))
            value_lines.extend(self.group_slots(rows).splitlines())
            value_lines.append("")
        return "\n".join(value_lines).strip()

    def build_linked_value(self, category_groups):
        """Rewards of Guild League / League Prize under a heading per category."""
        value_lines = []
        for category in LINKED:
            reward_groups = category_groups.get(category)
            if not reward_groups:
                continue
            value_lines.append(f"**{category}**")
            queue_value = self.build_queue_value(reward_groups)
            if queue_value:
                value_lines.append(queue_value)
            value_lines.append("")
        return "\n".join(value_lines).strip()

    @discord.app_commands.command(
        name="extra",
        description="View remaining rewards that are not assigned to a queue",
    )
    @discord.app_commands.choices(category=CATEGORY_CHOICES)
    @discord.app_commands.describe(category="Optional category (All by default)")
    async def extra(
        self,
        interaction: discord.Interaction,
        category: discord.app_commands.Choice[str] | None = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                "❌ This command can only be used in a server",
                ephemeral=True,
            )
            return

        guild_id = str(interaction.guild.id)

        if category is None or category.value == "All":
            selected_categories = list(CATEGORIES)
        elif category.value in LINKED:
            selected_categories = list(LINKED)
        else:
            selected_categories = [category.value]

        embed = discord.Embed(
            title="📦 Remaining Rewards",
            description="Rewards not assigned to queues",
        )

        has_remaining = False

        for category_name in selected_categories:
            reward_rows = get_rewards(guild_id, category_name)
            rewards = {row["reward_type"]: row for row in reward_rows}

            if not rewards:
                continue

            category_lines = []
            stocks = {name: int(row["stock"]) for name, row in rewards.items()}

            for reward in REWARD_TYPES:
                row = rewards.get(reward)
                if row is None:
                    continue

                stock = int(row["stock"])
                assigned = get_assigned_count(
                    guild_id,
                    category_name,
                    reward,
                )
                remaining = max(stock - assigned, 0)

                if remaining <= 0:
                    continue

                # Rewards that share a tab start after the stock of the ones
                # listed before them (e.g. Time-Space after Light-Dark).
                start_index = list_offset(reward, stocks) + assigned

                positions = self.group_position_range(
                    start_index,
                    remaining,
                )

                category_lines.append(
                    f"{REWARD_NAMES[reward]}\n"
                    f"Remaining: **{remaining}**\n"
                    f"Positions:\n{positions}"
                )

            if not category_lines:
                continue

            has_remaining = True

            # A Discord field holds at most 1024 characters, so split the
            # reward blocks over several fields when a category has many.
            chunks = []
            current = ""
            for block in category_lines:
                block = block[:1000]
                candidate = f"{current}\n\n{block}" if current else block
                if len(candidate) > 1000 and current:
                    chunks.append(current)
                    current = block
                else:
                    current = candidate
            if current:
                chunks.append(current)

            for index, chunk in enumerate(chunks):
                embed.add_field(
                    name=(
                        f"📂 {category_name}"
                        if index == 0
                        else f"↳ {category_name} (continued)"
                    ),
                    value=chunk,
                    inline=False,
                )

        if not has_remaining:
            await interaction.response.send_message(
                "✅ No remaining rewards.",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(embed=embed)

    @discord.app_commands.command(
        name="queuelist",
        description="View queues by number, party and/or category",
    )
    @discord.app_commands.choices(category=CATEGORY_CHOICES)
    @discord.app_commands.describe(
        number="Optional queue number",
        category="Optional category (All by default)",
        party="Optional party number: everything that party gets (example: 12 for P12)",
    )
    async def queuelist(
        self,
        interaction: discord.Interaction,
        number: int | None = None,
        category: discord.app_commands.Choice[str] | None = None,
        party: int | None = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                "❌ This command can only be used in a server"
            )
            return

        guild_id = str(interaction.guild.id)
        selected_categories = self.get_selected_categories(category)

        if party is not None:
            error = None
            plans = [
                get_party_plan(guild_id, scope) for scope in ("linked", "emperium")
            ]
            counts = [plan["party_count"] for plan in plans if plan is not None]
            if number is not None:
                error = "❌ Use either a queue number or a party, not both."
            elif not counts:
                error = "❌ No party plan is set yet."
            elif not 1 <= party <= max(counts):
                error = f"❌ Party must be between 1 and {max(counts)}."
            if error:
                await interaction.response.send_message(error, ephemeral=True)
                return

        if number is not None:
            if selected_categories is None:
                data = get_queue(guild_id, number)
            else:
                data = []
                for category_name in selected_categories:
                    data.extend(get_queue(guild_id, number, category_name))
        else:
            if selected_categories is None:
                data = get_all_queue(guild_id)
            else:
                data = []
                for category_name in selected_categories:
                    data.extend(get_all_queue(guild_id, category_name))

        if not data:
            if category is not None and category.value in LINKED:
                category_name = "Guild League / League Prize"
            else:
                category_name = category.value if category is not None else None

            if number is not None and category_name is not None:
                message = f"❌ Queue #{number} not found in **{category_name}**"
            elif number is not None:
                message = f"❌ Queue #{number} not found"
            elif category_name is not None and category_name != "All":
                message = f"❌ No queues found for **{category_name}**"
            else:
                message = "❌ No queues generated yet. Use `/generate` first."

            await interaction.response.send_message(
                message,
                ephemeral=number is not None,
            )
            return

        queues = {}
        for row in data:
            queue_no = row["queue_no"]
            row_category = row["category"]
            reward_type = row["reward_type"]
            group_key = ("LINKED", queue_no) if row_category in LINKED else (row_category, queue_no)
            (
                queues.setdefault(group_key, {})
                .setdefault(row_category, {})
                .setdefault(reward_type, [])
                .append(row)
            )

        party_plan = get_party_plan(guild_id)
        emperium_plan = get_party_plan(guild_id, "emperium")

        def belongs(key):
            """Whether a queue is shown: always, unless one party was asked for."""
            if party is None:
                return True
            plan = {"LINKED": party_plan, "Emperium Overrun": emperium_plan}.get(key[0])
            return plan is not None and party_of(
                key[1], effective_queue_start(plan), plan["party_count"]
            ) == party

        embeds = []
        MAX_FIELDS = 20
        MAX_EMBED_CHARS = 5500
        MAX_FIELD_VALUE = 1024

        def create_embed(title, continued=False):
            if continued:
                title = f"{title} • Continued"
            return discord.Embed(title=title, description="Auction Queue List")

        def embed_size(embed):
            size = len(embed.title or "") + len(embed.description or "")
            for field in embed.fields:
                size += len(field.name) + len(field.value)
            return size

        def split_value(value, max_length=MAX_FIELD_VALUE):
            if len(value) <= max_length:
                return [value]
            parts = []
            current = ""
            for line in value.splitlines():
                candidate = f"{current}\n{line}" if current else line
                if len(candidate) > max_length:
                    if current:
                        parts.append(current)
                    current = line
                else:
                    current = candidate
            if current:
                parts.append(current)
            return parts

        def add_queue_to_embeds(
            embed_list,
            current_embed,
            embed_title,
            queue_no,
            value,
            label=None,
            heading=None,
            icon="📋",
        ):
            separator = "────────────────────"
            queue_value = f"{value}\n\n{separator}" if value else separator
            values = split_value(queue_value)

            for index, field_value in enumerate(values):
                title = heading or (
                    f"Queue #{queue_no}" + (f" · {label}" if label else "")
                )
                field_name = (
                    f"{icon} {title}"
                    if index == 0
                    else f"↳ {title} (continued)"
                )
                estimated_size = embed_size(current_embed) + len(field_name) + len(field_value)

                if len(current_embed.fields) >= MAX_FIELDS or estimated_size >= MAX_EMBED_CHARS:
                    if current_embed.fields:
                        embed_list.append(current_embed)
                    current_embed = create_embed(embed_title, continued=True)

                current_embed.add_field(
                    name=field_name,
                    value=field_value,
                    inline=False,
                )

            return current_embed

        linked_keys = [key for key in queues if key[0] == "LINKED"]
        if linked_keys:
            embed_title = "🏆 Guild League / League Prize"
            embed = create_embed(embed_title)

            for _, queue_no in sorted(filter(belongs, linked_keys), key=lambda x: x[1]):
                value = self.build_linked_value(queues[("LINKED", queue_no)])
                embed = add_queue_to_embeds(
                    embeds,
                    embed,
                    embed_title,
                    queue_no,
                    value,
                    party_label(queue_no, party_plan),
                )

            # Separate +1 items: not tied to a queue number. Parties without a
            # queue get only these; parties with a queue get them on top.
            if number is None:
                with_queue = set()
                if party_plan is not None:
                    with_queue = {
                        party_of(
                            queue_no,
                            effective_queue_start(party_plan),
                            party_plan["party_count"],
                        )
                        for queue_no in range(1, get_max_queue_no(guild_id, LINKED) + 1)
                    }
                for owner, category_groups in saved_queueless_blocks(guild_id):
                    if party is not None and owner != party:
                        continue
                    if owner in with_queue:
                        heading = f"P{owner} · +1 แยกนอกคิว (Card / Astrocore)"
                    else:
                        heading = f"P{owner} (ไม่มีคิวหลัก) · ได้เฉพาะคิวการ์ด / Astrocore"
                    embed = add_queue_to_embeds(
                        embeds,
                        embed,
                        embed_title,
                        0,
                        self.build_linked_value(category_groups),
                        heading=heading,
                        icon="🎁",
                    )

            if embed.fields:
                embeds.append(embed)

        for independent_category in (
            "Emperium Overrun",
            "Designed Auction",
        ):
            category_keys = [key for key in queues if key[0] == independent_category]
            if not category_keys:
                continue

            embed_title = f"📂 {independent_category}"
            embed = create_embed(embed_title)

            # Emperium: Extra Card / Astrocore are not in the queues but go to
            # parties, so they are shown under the queue of the party that gets
            # them and, in the full list, once more by party.
            extras = (
                emperium_extras(guild_id, emperium_plan)
                if independent_category == "Emperium Overrun"
                else {}
            )

            shown_keys = sorted(filter(belongs, category_keys), key=lambda x: x[1])
            for _, queue_no in shown_keys:
                category_groups = queues[(independent_category, queue_no)]
                reward_groups = category_groups.get(independent_category)
                if not reward_groups:
                    continue

                value = self.build_queue_value(reward_groups)
                if extras:
                    owner = party_of(
                        queue_no,
                        effective_queue_start(emperium_plan),
                        emperium_plan["party_count"],
                    )
                    own = party_extra_groups(extras, owner)
                    if own:
                        value = (
                            (value + "\n\n" if value else "")
                            + f"🎁 Extra ของ P{owner}\n"
                            + self.build_queue_value(own)
                        )
                embed = add_queue_to_embeds(
                    embeds,
                    embed,
                    embed_title,
                    queue_no,
                    value,
                    party_label(queue_no, emperium_plan)
                    if independent_category == "Emperium Overrun"
                    else None,
                )

            # One party asked for, without an Emperium queue: only its extras.
            if party is not None and not shown_keys:
                own = party_extra_groups(extras, party)
                if own:
                    embed = add_queue_to_embeds(
                        embeds,
                        embed,
                        embed_title,
                        0,
                        self.build_queue_value(own),
                        heading=f"P{party} (ไม่มีคิวหลัก) · ได้เฉพาะคิวการ์ด / Astrocore",
                        icon="🎁",
                    )

            if extras and number is None and party is None:
                embed = add_queue_to_embeds(
                    embeds,
                    embed,
                    embed_title,
                    0,
                    "\n".join(extra_overview_lines(extras)),
                    heading="Extra After Calculate (ตามปาร์ตี้)",
                    icon="🎁",
                )

            if embed.fields:
                embeds.append(embed)

        if not embeds:
            if party is not None:
                await interaction.response.send_message(
                    f"❌ P{party} has no queue and no separated items in these queues.",
                    ephemeral=True,
                )
                return
            await interaction.response.send_message("❌ No queue data found.")
            return

        # Tell the reader whether these queues belong to the ongoing war.
        for title, scope in (
            ("🏆 Guild League / League Prize", "linked"),
            ("📂 Emperium Overrun", "emperium"),
        ):
            matching = [e for e in embeds if e.title.startswith(title)]
            if matching:
                note = queue_status_text(guild_id, scope)
                for e in matching:
                    e.description = f"Auction Queue List\n{note}"

        is_ephemeral = number is not None or party is not None

        await interaction.response.send_message(
            embed=embeds[0],
            ephemeral=is_ephemeral,
        )

        for embed in embeds[1:]:
            await interaction.followup.send(
                embed=embed,
                ephemeral=is_ephemeral,
            )

    async def rank_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ):
        area = getattr(interaction.namespace, "area", None)
        area = getattr(area, "value", area) or "gl"
        if area not in RANK_AREAS:
            return []
        return [
            discord.app_commands.Choice(name=name, value=name)
            for name in rank_names(area)
            if current.lower() in name.lower()
        ][:25]

    @discord.app_commands.command(
        name="rankinfo",
        description="See the reward pool, limits and expected result of each rank",
    )
    @discord.app_commands.choices(
        area=[
            discord.app_commands.Choice(name="Guild League / League Prize", value="gl"),
            discord.app_commands.Choice(name="Emperium Overrun - Advance", value="Advance"),
            discord.app_commands.Choice(name="Emperium Overrun - Normal", value="Normal"),
        ]
    )
    @discord.app_commands.describe(
        area="Which auction",
        rank="Rank name (GL/LP) or 1-8 (Emperium). Leave empty for the whole table",
    )
    @discord.app_commands.autocomplete(rank=rank_autocomplete)
    async def rankinfo(
        self,
        interaction: discord.Interaction,
        area: discord.app_commands.Choice[str],
        rank: str | None = None,
    ):
        if rank is None or not rank.strip():
            lines = rank_table_lines(area.value)
        else:
            name = find_rank(area.value, rank)
            lines = rank_detail_lines(area.value, name) if name is not None else None
            if lines is None:
                await interaction.response.send_message(
                    "❌ Unknown rank. Choose one of: " + ", ".join(rank_names(area.value)),
                    ephemeral=True,
                )
                return
        await interaction.response.send_message("```\n" + "\n".join(lines) + "\n```")


async def setup(bot):
    await bot.add_cog(Queue(bot))
