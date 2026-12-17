"""Party rotation: which party a queue belongs to and how Card / Astrocore are spread (no database access)."""

from constants import (
    EMPERIUM_CATEGORY,
    LINKED,
    REWARD_NAMES,
    SPREAD_GROUPS,
    list_offset,
    position,
)
from generator import (
    reward_values,
)


SHORT_NAMES = {"Guild League": "GL", "League Prize": "LP"}
SCOPE_CATEGORIES = {"linked": LINKED, "emperium": (EMPERIUM_CATEGORY,)}
GROUP_TITLES = {"card": "Card", "astro": "Astrocore"}


def party_of(queue_no, queue_start, party_count):
    """Party (1..party_count) that owns the given queue number."""
    return (queue_start - 1 + queue_no - 1) % party_count + 1


def next_party(party, party_count):
    return party % party_count + 1


def effective_queue_start(plan):
    """
    Party of queue 1 for the queues that exist right now.

    It is the value used at /generate time, so labels stay correct after
    /endday has already moved the plan on to tomorrow.
    """
    used = plan["used_queue_start"]
    return used if used is not None else plan["queue_start"]


def group_start(plan, group):
    """Party where the rotation of a spread group starts today."""
    if group == "astro" and plan["astro_start"] is not None:
        return plan["astro_start"]
    return plan["card_start"]


def party_label(queue_no, plan):
    """'P5' style label for a linked queue, or None when no plan is set."""
    if plan is None:
        return None
    return f"P{party_of(queue_no, effective_queue_start(plan), plan['party_count'])}"


def kind_name(reward):
    """Display name without the emoji, e.g. 'Guardian Starcore'."""
    return REWARD_NAMES[reward].split(" ", 1)[1]


def compress_parties(parties, count):
    """[11, 12, 13, 14] -> 'P11-P14'; follows the rotation (16 -> 1)."""
    if not parties:
        return ""
    runs = []
    start = previous = parties[0]
    for party in parties[1:]:
        if party == next_party(previous, count):
            previous = party
            continue
        runs.append((start, previous))
        start = previous = party
    runs.append((start, previous))
    return ", ".join(
        f"P{a}" if a == b else f"P{a}-P{b}" for a, b in runs
    )


# -------------------------
# Spread calculation (pure: no database access)
# -------------------------


def rotation_order(n, last_queue, queue_start, count, start_party):
    """
    Up to `n` turns of the party rotation, as (party, queue_no) pairs.

    The first turn belongs to `start_party`, every next one to the next
    party. A party with queues takes its first free queue after the previous
    one (wrapping to the top of the list) and is passed over once all of its
    queues had a turn. A party without any queue keeps its turn, with
    queue_no None.
    """
    parties = {
        q: party_of(q, queue_start, count) for q in range(1, last_queue + 1)
    }
    with_queues = set(parties.values())
    used = set()
    order = []
    previous = 0
    party = start_party
    misses = 0

    while len(order) < n and misses < count:
        if party not in with_queues:
            order.append((party, None))
            party = next_party(party, count)
            misses = 0
            continue

        candidates = list(range(previous + 1, last_queue + 1)) + list(
            range(1, previous + 1)
        )
        queue_no = next(
            (q for q in candidates if q not in used and parties[q] == party),
            None,
        )
        if queue_no is None:
            party = next_party(party, count)
            misses += 1
            continue

        used.add(queue_no)
        order.append((party, queue_no))
        previous = queue_no
        party = next_party(party, count)
        misses = 0

    return order


def compute_spread(ready, last_queue, queue_start, count, starts):
    """
    Work out where every Card / Astrocore goes.

    ready: {category: reward rows}, linked categories in order.
    starts: {"card": party, "astro": party} rotation start of each group.

    Returns {"rewards": {reward: {...}}, "groups": {group: {...}}}.
    Each reward has total, cap, per_queue (base), bonus (number of +1), left,
    assignments {queue_no: [(category, page, slot)]} and party_items
    [(category, page, slot, party)] for +1 of parties without a queue.
    """
    rewards_out = {}
    groups_out = {}

    for group, rewards in SPREAD_GROUPS.items():
        start_party = starts[group]
        # A +1 pool is smaller than the number of queues, so this many turns
        # are enough for every +1. What does not fit in the queues (they are at
        # their limit) is handed out as separate items, see below.
        order = rotation_order(last_queue, last_queue, queue_start, count, start_party)
        bonus_allowed = bool(order)

        max_bonus = 0

        for reward in rewards:
            pool = []
            cap = None
            for category, rows in ready.items():
                stocks, limits = reward_values(rows)
                if cap is None:
                    cap = limits[reward]
                offset = list_offset(reward, stocks)
                for index in range(stocks[reward]):
                    page, slot = position(offset + index)
                    pool.append((category, page, slot))

            total = len(pool)
            cap = cap or 0  # 0 = no limit per queue

            base = total // last_queue if last_queue else 0
            if cap > 0:
                base = min(base, cap)
            remainder = total - base * last_queue

            bonus = 0
            if remainder > 0 and bonus_allowed and (cap == 0 or base + 1 <= cap):
                bonus = min(remainder, len(order))
            left = remainder - bonus

            assignments = {}
            party_items = []
            taken = 0
            for party, queue_no in order[:bonus]:
                if queue_no is None:
                    category, page, slot = pool[taken]
                    party_items.append((category, page, slot, party))
                    taken += 1
                else:
                    assignments[queue_no] = pool[taken : taken + base + 1]
                    taken += base + 1

            # Every other queue gets the base: first those later in the
            # rotation, then any the rotation did not list.
            rest = [q for _party, q in order[bonus:] if q is not None]
            listed = {q for _party, q in order}
            rest += [q for q in range(1, last_queue + 1) if q not in listed]
            for queue_no in rest:
                if base:
                    assignments[queue_no] = pool[taken : taken + base]
                    taken += base

            # What the queues cannot take (they are at their limit) is handed
            # out as separate items, one per turn of the same rotation:
            # every party counts, with or without a queue. It goes on after
            # the last +1, or starts at the group's start party.
            separate_parties = []
            if left > 0 and count > 0:
                if bonus > 0:
                    separate_start = next_party(order[bonus - 1][0], count)
                else:
                    separate_start = start_party
                for k, (category, page, slot) in enumerate(pool[taken:]):
                    party = (separate_start - 1 + k) % count + 1
                    party_items.append((category, page, slot, party))
                    separate_parties.append(party)
                left = 0

            rewards_out[reward] = {
                "total": total,
                "cap": cap,
                "per_queue": base,
                "bonus": bonus,
                "left": left,
                "separate": len(separate_parties),
                "separate_parties": separate_parties,
                "assignments": assignments,
                "party_items": party_items,
            }
            max_bonus = max(max_bonus, bonus)

        bonus_parties = [party for party, _queue in order[:max_bonus]]
        longest_separate = max(
            (rewards_out[r]["separate_parties"] for r in rewards), key=len
        )
        last_party = None
        if longest_separate:
            last_party = longest_separate[-1]
        elif bonus_parties:
            last_party = bonus_parties[-1]
        groups_out[group] = {
            "start_party": start_party,
            "queueless_parties": [
                party for party, queue_no in order[:max_bonus] if queue_no is None
            ],
            "bonus_parties": bonus_parties,
            "last_party": last_party,
        }

    return {"rewards": rewards_out, "groups": groups_out}


def spread_summary_lines(spread, count):
    """Text lines describing a compute_spread result."""
    lines = []

    for group, rewards in SPREAD_GROUPS.items():
        info = spread["groups"][group]
        shown = [spread["rewards"][r] for r in rewards]
        if all(item["total"] == 0 for item in shown):
            continue

        signature = {
            (i["per_queue"], i["bonus"], i["left"], i["separate"], i["total"])
            for i in shown
        }
        if len(signature) == 1:
            entries = [(GROUP_TITLES[group], shown[0])]
        else:
            entries = [
                (kind_name(r) if group == "astro" else GROUP_TITLES[group], spread["rewards"][r])
                for r in rewards
            ]

        for title, item in entries:
            parts = [f"{item['per_queue']} per queue"]
            if item["bonus"] > 0:
                parts.append(
                    f"+1 x{item['bonus']} "
                    f"({compress_parties(info['bonus_parties'][: item['bonus']], count)})"
                )
            if item["separate"] > 0:
                parts.append(
                    f"separate +1 x{item['separate']} "
                    f"({compress_parties(item['separate_parties'], count)})"
                )
            if item["left"] > 0:
                parts.append(f"{item['left']} left over")
            lines.append(f"- {title}: " + ", ".join(parts))

        if info["queueless_parties"]:
            lines.append(
                f"↳ {GROUP_TITLES[group]}: "
                f"{compress_parties(info['queueless_parties'], count)} has no queue "
                "this war and gets only the +1 (no feathers)."
            )

    return lines
