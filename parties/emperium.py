"""Emperium Overrun: its own party plan, extras and the /emperiumplan text."""

from constants import (
    EMPERIUM_CATEGORY,
    EMPERIUM_TABLE,
    REWARD_NAMES,
    SPREAD_GROUPS,
    SPREAD_REWARDS,
    emperium_rank_values,
    list_offset,
    position,
)
from database import (
    get_assigned_count,
    get_rewards,
    save_queue_positions_bulk,
    set_last_spread_parties,
)
from generator import (
    get_queue_count_from_rewards,
    reward_values,
)
from .render import (
    _chunk_blocks,
)
from .rotation import (
    GROUP_TITLES,
    compress_parties,
    effective_queue_start,
    group_start,
    kind_name,
    party_of,
)


# -------------------------
# Emperium Overrun
# -------------------------
#
# Same party rotation as Guild League, but with its own plan. Feathers decide
# the queues. Card and Astrocore: every queue gets pool // queues (never above
# the limit); what is left ("Extra After Calculate") is not tied to a queue:
# one item per party along the party rotation, from the group's own pointer.


def _emperium_rows(values):
    """Reward rows (dicts) built from a rank's {reward: (stock, limit)}."""
    return [
        {
            "category": EMPERIUM_CATEGORY,
            "reward_type": reward,
            "stock": stock,
            "limit_per_queue": limit,
        }
        for reward, (stock, limit) in values.items()
    ]


def emperium_outcome(rows, queue_start, count, starts):
    """
    Work out one Emperium day (pure: nothing is read or saved).

    rows: reward rows of Emperium Overrun. starts: {"card": party, "astro": party}
    where each Extra rotation starts. Returns None when no queue can be made.
    """
    queues = get_queue_count_from_rewards(rows, SPREAD_REWARDS)
    if queues == 0:
        return None

    stocks, limits = reward_values(rows)

    feather_left = {
        reward: stocks[reward] - queues * limits[reward]
        for reward in ("FEATHER_S", "FEATHER_A")
    }

    rewards_out = {}
    groups_out = {}

    for group, rewards in SPREAD_GROUPS.items():
        start_party = starts[group]
        max_extra = 0

        for reward in rewards:
            total = stocks[reward]
            cap = limits[reward]  # 0 = no limit per queue
            base = total // queues
            if cap > 0:
                base = min(base, cap)
            extra = total - base * queues

            offset = list_offset(reward, stocks)
            pool = [position(offset + index) for index in range(total)]

            assignments = {}
            if base:
                for queue_no in range(1, queues + 1):
                    start = (queue_no - 1) * base
                    assignments[queue_no] = [
                        (EMPERIUM_CATEGORY, page, slot)
                        for page, slot in pool[start : start + base]
                    ]

            extra_items = []
            for index, (page, slot) in enumerate(pool[queues * base :]):
                party = (start_party - 1 + index) % count + 1
                extra_items.append((page, slot, party))

            rewards_out[reward] = {
                "total": total,
                "cap": cap,
                "per_queue": base,
                "extra": extra,
                "assignments": assignments,
                "extra_items": extra_items,
            }
            max_extra = max(max_extra, extra)

        groups_out[group] = {
            "start_party": start_party,
            "extra": max_extra,
            "last_party": (
                (start_party - 1 + max_extra - 1) % count + 1 if max_extra else None
            ),
        }

    return {
        "queues": queues,
        "limits": limits,
        "feather_left": feather_left,
        "rewards": rewards_out,
        "groups": groups_out,
    }


def assign_emperium(guild_id, plan):
    """Save the base Card / Astrocore rows of the generated Emperium queues."""
    rows = get_rewards(guild_id, EMPERIUM_CATEGORY)
    outcome = emperium_outcome(
        rows,
        effective_queue_start(plan),
        plan["party_count"],
        {"card": group_start(plan, "card"), "astro": group_start(plan, "astro")},
    )
    if outcome is None:
        set_last_spread_parties(guild_id, None, None, "emperium")
        return None

    save_queue_positions_bulk(
        [
            (guild_id, category, queue_no, reward, page, slot)
            for reward, item in outcome["rewards"].items()
            for queue_no, entries in item["assignments"].items()
            for category, page, slot in entries
        ]
    )

    set_last_spread_parties(
        guild_id,
        outcome["groups"]["card"]["last_party"],
        outcome["groups"]["astro"]["last_party"],
        "emperium",
    )
    return outcome


def emperium_summary_lines(outcome, count):
    """Text lines describing an emperium_outcome for the /generate message."""
    lines = []

    for group, rewards in SPREAD_GROUPS.items():
        info = outcome["groups"][group]
        shown = [outcome["rewards"][r] for r in rewards]
        if all(item["total"] == 0 for item in shown):
            continue

        signature = {(i["per_queue"], i["extra"], i["total"]) for i in shown}
        if len(signature) == 1:
            entries = [(GROUP_TITLES[group], shown[0])]
        else:
            entries = [
                (kind_name(r) if group == "astro" else GROUP_TITLES[group], outcome["rewards"][r])
                for r in rewards
            ]

        for title, item in entries:
            parts = [f"{item['per_queue']} per queue"]
            if item["extra"] > 0:
                parties = [party for _page, _slot, party in item["extra_items"]]
                parts.append(
                    f"{item['extra']} extra to parties {compress_parties(parties, count)}"
                )
            lines.append(f"- {title}: " + ", ".join(parts))

    left = outcome["feather_left"]
    for reward, amount in left.items():
        if amount > 0:
            lines.append(f"- {REWARD_NAMES[reward]} left over: {amount}")

    return lines


def _astro_extra_lines(items, legend=True):
    """
    Compact Astrocore extras: one line per party with the four kinds
    ("p9 : GC 3-3 | DC 7-3 | GS 11-3 | DS 15-3", page-slot each).

    items: {reward: [(page, slot, party)]}
    """
    kinds = list(SPREAD_GROUPS["astro"])
    abbreviations = {reward: reward.split("_")[1] for reward in kinds}
    lines = []
    if legend:
        lines.append(" / ".join(f"{abbreviations[r]} {kind_name(r)}" for r in kinds))

    rows = max((len(items.get(r, [])) for r in kinds), default=0)
    if rows == 0:
        return lines

    width = max(
        len(f"p{party}")
        for r in kinds
        for _page, _slot, party in items.get(r, [])
    )
    for index in range(rows):
        party = next(
            items[r][index][2] for r in kinds if index < len(items.get(r, []))
        )
        cells = [
            f"{abbreviations[r]} {items[r][index][0]}-{items[r][index][1]}"
            if index < len(items.get(r, []))
            else f"{abbreviations[r]} -"
            for r in kinds
        ]
        lines.append(f"{f'p{party}'.ljust(width)} : " + " | ".join(cells))
    return lines


def emperium_extras(guild_id, plan):
    """
    Extra Card / Astrocore of the generated Emperium queues, with parties.

    Rebuilt from what was saved: the items no queue holds are the extras, and
    the party of the last extra (kept until the next /generate) tells where
    the rotation started. Returns {reward: [(page, slot, party)]}, empty when
    there are no extras.
    """
    if plan is None:
        return {}
    rows = get_rewards(guild_id, EMPERIUM_CATEGORY)
    if not rows:
        return {}

    stocks, _limits = reward_values(rows)
    count = plan["party_count"]
    result = {}

    for group, rewards in SPREAD_GROUPS.items():
        last = plan["last_card_party"] if group == "card" else plan["last_astro_party"]
        assigned = {
            r: get_assigned_count(guild_id, EMPERIUM_CATEGORY, r) for r in rewards
        }
        extra = {r: max(stocks[r] - assigned[r], 0) for r in rewards}
        biggest = max(extra.values())
        if last is None or biggest == 0:
            continue

        start = (last - 1 - (biggest - 1)) % count + 1
        for reward in rewards:
            offset = list_offset(reward, stocks)
            items = []
            for k in range(extra[reward]):
                page, slot = position(offset + assigned[reward] + k)
                items.append((page, slot, (start - 1 + k) % count + 1))
            if items:
                result[reward] = items

    return result


def party_extra_groups(extras, party):
    """{reward: rows} of the extras one party gets (empty when it gets none)."""
    groups = {}
    for reward, items in extras.items():
        rows = [
            {"page": page, "slot": slot}
            for page, slot, owner in items
            if owner == party
        ]
        if rows:
            groups[reward] = rows
    return groups


def extra_overview_lines(extras):
    """Every extra by party, in the same format as the /emperiumplan note."""
    lines = []

    card = extras.get("CARD", [])
    if card:
        width = max(len(f"p{party}") for _page, _slot, party in card)
        lines.append(f"Card {len(card)}")
        for page, slot, party in card:
            lines.append(f"{f'p{party}'.ljust(width)} : Page {page} Slot {slot}")

    astro = {r: extras.get(r, []) for r in SPREAD_GROUPS["astro"]}
    sets = max((len(v) for v in astro.values()), default=0)
    if sets:
        if lines:
            lines.append("")
        lines.append(
            f"Astrocore {sets} {'set' if sets == 1 else 'sets'} (4 ประเภท)"
        )
        lines.extend(_astro_extra_lines(astro))

    return lines


def _emperium_signature(outcome, include_card, include_astro):
    """What makes two ranks look the same in the posted note."""
    parts = [outcome["queues"], tuple(outcome["feather_left"].values())]
    if include_card:
        parts.append(
            tuple(
                (page, slot)
                for page, slot, _party in outcome["rewards"]["CARD"]["extra_items"]
            )
        )
    if include_astro:
        parts.append(
            tuple(
                tuple(
                    (page, slot)
                    for page, slot, _party in outcome["rewards"][reward]["extra_items"]
                )
                for reward in SPREAD_GROUPS["astro"]
            )
        )
    return tuple(parts)


def build_emperium_plan_messages(league, queue_start, count, starts, view, date):
    """
    The Emperium note for every rank of a league, ranks that look the same
    grouped together ("Condition Rank 4 5 6").

    view: "all" (Card and Astrocore), "card" or "astro".
    Nothing is read from or written to the database.
    """
    include_card = view in ("all", "card")
    include_astro = view in ("all", "astro")

    outcomes = {}
    for rank in range(1, len(EMPERIUM_TABLE[league]) + 1):
        values = emperium_rank_values(league, rank)
        outcome = emperium_outcome(_emperium_rows(values), queue_start, count, starts)
        if outcome is not None:
            outcomes[rank] = outcome

    groups = []  # [signature, [ranks]]
    for rank, outcome in outcomes.items():
        signature = _emperium_signature(outcome, include_card, include_astro)
        if groups and groups[-1][0] == signature:
            groups[-1][1].append(rank)
        else:
            groups.append([signature, [rank]])

    messages = []

    for _signature, ranks in groups:
        first = outcomes[ranks[0]]
        lines = []

        # Limits per queue: shown when every rank of the group agrees.
        def limit_key(outcome):
            key = []
            if include_card:
                key.extend(
                    [
                        outcome["rewards"]["CARD"]["per_queue"],
                        outcome["limits"]["FEATHER_S"],
                        outcome["limits"]["FEATHER_A"],
                    ]
                )
            if include_astro:
                key.append(outcome["rewards"]["ASTRO_GC"]["per_queue"])
            return tuple(key)

        keys = {limit_key(outcomes[r]) for r in ranks}
        if len(keys) == 1:
            key = list(next(iter(keys)))
            text = []
            if include_card:
                text.append(f"การ์ด {key[0]} ขนนกขาว {key[1]} ขนนกดำแดง {key[2]}")
            if include_astro:
                text.append(
                    f"astrocore {key[-1]} {'set' if key[-1] == 1 else 'sets'} (4 ประเภท)"
                )
            lines.append(" ".join(text))
        else:
            lines.append("limit follow rank")

        if include_card:
            lines.append("queue - party")
            width = max(2, len(str(first["queues"])))
            for queue_no in range(1, first["queues"] + 1):
                lines.append(
                    f"{queue_no:0{width}d} - p{party_of(queue_no, queue_start, count)}"
                )

            card_extra = first["rewards"]["CARD"]["extra"]
            if card_extra:
                lines.append("")
                lines.append(f"Extra After Calculate : Card {card_extra}")
                for page, slot, party in first["rewards"]["CARD"]["extra_items"]:
                    lines.append(f"Card Page {page} : Slot {slot} - p{party}")

        if include_astro:
            astro_extra = first["rewards"]["ASTRO_GC"]["extra"]
            if astro_extra:
                lines.append("")
                lines.append(
                    f"Extra After Calculate : Astrocore {astro_extra} "
                    f"{'set' if astro_extra == 1 else 'sets'} (4 ประเภท)"
                )
                lines.extend(
                    _astro_extra_lines(
                        {r: first["rewards"][r]["extra_items"] for r in SPREAD_GROUPS["astro"]}
                    )
                )

        if include_card:
            left = first["feather_left"]
            if left["FEATHER_S"] or left["FEATHER_A"]:
                lines.append("")
                lines.append(
                    f"Extra After Calculate : ขนนกขาว {left['FEATHER_S']} "
                    f"ขนนกดำแดง {left['FEATHER_A']}"
                )

        title = "Condition Rank " + " ".join(str(r) for r in ranks)
        body = "```\n" + "\n".join(lines) + "\n```"
        if len(body) > 1900:
            blocks = _chunk_blocks(lines[0], lines[1:])
            messages.append(title + "\n" + blocks[0])
            messages.extend(blocks[1:])
        else:
            messages.append(title + "\n" + body)

    if date and messages:
        messages[0] = date + "\n" + messages[0]

    return messages
