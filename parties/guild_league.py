"""Guild League / League Prize: save the spread, end the war, preview and note."""

from constants import (
    LINKED,
    REWARD_TYPES,
    SPREAD_GROUPS,
    SPREAD_REWARDS,
)
from database import (
    get_max_queue_no,
    get_party_extras,
    get_party_plan,
    get_rewards,
    save_party_extras,
    save_queue_positions_bulk,
    set_last_spread_parties,
    update_party_pointers,
)
from generator import (
    build_extra_pool,
    check_categories,
    count_extra_queues,
    get_queue_count_from_rewards,
    reward_values,
)
from .render import (
    render_party_views,
)
from .rotation import (
    SCOPE_CATEGORIES,
    compute_spread,
    effective_queue_start,
    group_start,
    next_party,
    party_of,
    spread_summary_lines,
)


# -------------------------
# Saved queues: place the spread rewards and move to the next day
# -------------------------


def assign_spread(guild_id, plan, categories):
    """
    Place Card / Astrocore of `categories` in the saved queues.

    The pointers' "last +1 party" are stored so /endday can move them.
    """
    count = plan["party_count"]
    queue_start = effective_queue_start(plan)
    last_queue = get_max_queue_no(guild_id, LINKED)

    ready = {category: get_rewards(guild_id, category) for category in categories}

    spread = compute_spread(
        ready,
        last_queue,
        queue_start,
        count,
        {"card": group_start(plan, "card"), "astro": group_start(plan, "astro")},
    )

    rows = []
    party_rows = []
    for reward, item in spread["rewards"].items():
        for queue_no, entries in item["assignments"].items():
            for category, page, slot in entries:
                rows.append((guild_id, category, queue_no, reward, page, slot))
        for category, page, slot, party in item["party_items"]:
            party_rows.append((guild_id, category, party, reward, page, slot))

    save_queue_positions_bulk(rows)
    save_party_extras(party_rows)

    set_last_spread_parties(
        guild_id,
        spread["groups"]["card"]["last_party"],
        spread["groups"]["astro"]["last_party"],
    )

    return spread


def end_day(guild_id, scope="linked"):
    """
    Move the pointers to where tomorrow starts.

    scope: "linked" (Guild League / League Prize) or "emperium".
    Returns a dict. On failure it has an "error" key:
    "no_plan", "closed" or "no_queues".
    """
    plan = get_party_plan(guild_id, scope)
    if plan is None:
        return {"error": "no_plan"}
    if plan["day_closed"]:
        return {"error": "closed"}

    last_queue = get_max_queue_no(guild_id, SCOPE_CATEGORIES[scope])
    if last_queue == 0:
        return {"error": "no_queues"}

    count = plan["party_count"]
    queue_start = effective_queue_start(plan)

    last_party = party_of(last_queue, queue_start, count)
    new_queue_start = next_party(last_party, count)

    def moved(last, current):
        return next_party(last, count) if last is not None else current

    new_card_start = moved(plan["last_card_party"], group_start(plan, "card"))
    new_astro_start = moved(plan["last_astro_party"], group_start(plan, "astro"))

    update_party_pointers(
        guild_id, new_queue_start, new_card_start, new_astro_start, 1, scope
    )

    return {
        "last_queue": last_queue,
        "last_party": last_party,
        "last_card_party": plan["last_card_party"],
        "last_astro_party": plan["last_astro_party"],
        "new_queue_start": new_queue_start,
        "new_card_start": new_card_start,
        "new_astro_start": new_astro_start,
    }


def saved_queueless_blocks(guild_id):
    """
    [(party, {category: {reward: rows}})] of every saved +1 that belongs to a
    party without a queue, for /queuelist.
    """
    parties = {}
    for row in get_party_extras(guild_id):
        (
            parties.setdefault(row["party"], {})
            .setdefault(row["category"], {})
            .setdefault(row["reward_type"], [])
            .append(row)
        )
    return list(parties.items())


def linked_condition(guild_id):
    """
    "Win" when Guild League and League Prize have the same pool for every
    reward, "Lose" when any pool differs (League Prize lowered after a loss).
    """
    pools = []
    for category in LINKED:
        stock = {
            row["reward_type"]: int(row["stock"])
            for row in get_rewards(guild_id, category)
        }
        pools.append({reward: stock.get(reward, 0) for reward in REWARD_TYPES})
    return "Win" if pools[0] == pools[1] else "Lose"


def preview_party_plan(guild_id, plan, view, header):
    """
    Work out what /generate would give right now, without saving anything.

    Uses the saved stock / limits and the party plan. Returns a dict with
    "messages" (text to post) and "notes" (private remarks), or an "error".
    """
    ready, skipped = check_categories(guild_id, LINKED, SPREAD_REWARDS)
    notes = [f"{category}: skipped ({reason})" for category, reason in skipped]

    if not ready:
        return {"error": "not_ready", "notes": notes}

    counts = {
        category: get_queue_count_from_rewards(rows, SPREAD_REWARDS)
        for category, rows in ready.items()
    }

    # Same rule as /generate: leftovers of both categories form Extra queues.
    extra_pool = build_extra_pool(ready, counts, SPREAD_REWARDS)
    _stocks, limits = reward_values(next(iter(ready.values())), SPREAD_REWARDS)
    extra_count = count_extra_queues(extra_pool, limits)

    last_queue = sum(counts.values()) + extra_count
    if last_queue == 0:
        return {"error": "no_queues", "notes": notes}

    count = plan["party_count"]
    queue_start = plan["queue_start"]

    spread = compute_spread(
        ready,
        last_queue,
        queue_start,
        count,
        {"card": group_start(plan, "card"), "astro": group_start(plan, "astro")},
    )

    notes.append(
        f"{last_queue} queues. Preview only, nothing was saved. "
        "Use /generate to create them."
    )
    notes.extend(spread_summary_lines(spread, count))

    if all(
        spread["rewards"][reward]["total"] == 0
        for reward in SPREAD_GROUPS["astro"]
    ):
        notes.append(
            "Astrocore: no stock is set for Guild League / League Prize, so it is "
            "not shown. Use /setrank, or the astrocore field of /setallstock."
        )

    return {
        "messages": render_party_views(
            last_queue, spread, queue_start, count, view, header
        ),
        "notes": notes,
    }


def build_party_note(guild_id, plan, date, scope="linked"):
    """
    Short note about where today's rotation ended, or None without queues.

    Reads the generated queues and the "last +1" parties saved by /generate,
    so it still describes the same day after /endday. When a reward had no
    +1 today, the latest separated party is still the one from the days
    before: the party right before today's rotation start.
    """
    categories = SCOPE_CATEGORIES[scope]
    last_queue = get_max_queue_no(guild_id, categories)
    if last_queue == 0:
        return None

    count = plan["party_count"]
    queue_start = effective_queue_start(plan)

    def has_stock(group):
        return any(
            int(row["stock"]) > 0
            for category in categories
            for row in get_rewards(guild_id, category)
            if row["reward_type"] in SPREAD_GROUPS[group]
        )

    def latest(group, last_party):
        if last_party is not None:
            return f"P{last_party}"
        if not has_stock(group):
            return "-"
        # The rotation starts right after the last +1 of the day before.
        start = group_start(plan, group)
        return f"P{(start - 2) % count + 1}"

    title = f"Note {date}" + (" Emperium" if scope == "emperium" else "")
    lines = [
        title,
        f"Lastest Seperated Queue Card  : {latest('card', plan['last_card_party'])}",
        f"Lastest Seperated Queue Astrocore : {latest('astro', plan['last_astro_party'])}",
        f"Lastest Normal Queue Count : P{party_of(last_queue, queue_start, count)}",
    ]
    return "```\n" + "\n".join(lines) + "\n```"
