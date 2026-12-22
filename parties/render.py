"""Text of the party plan: tables and code blocks posted by /partyplan."""

from constants import (
    LINKED,
    SPREAD_GROUPS,
)
from .rotation import (
    SHORT_NAMES,
    compress_parties,
    kind_name,
    party_of,
)


# -------------------------
# Quick calculation for /partyplan (reads the config, writes nothing)
# -------------------------


def _chunk_blocks(title, lines, limit=1800):
    """Split lines into code blocks that fit a Discord message."""
    blocks = []
    current = [title]
    size = len(title)
    for line in lines:
        if size + len(line) + 1 > limit and len(current) > 1:
            blocks.append("```\n" + "\n".join(current) + "\n```")
            current = [title + " (continued)"]
            size = len(current[0])
        current.append(line)
        size += len(line) + 1
    blocks.append("```\n" + "\n".join(current) + "\n```")
    return blocks


def _items_by_category(item, queue_start, count):
    """{category: [(page, slot, party)]} of one reward, sorted by page and slot."""
    result = {category: [] for category in LINKED}
    for queue_no, entries in item["assignments"].items():
        party = party_of(queue_no, queue_start, count)
        for category, page, slot in entries:
            result.setdefault(category, []).append((page, slot, party))
    for category, page, slot, party in item["party_items"]:
        result.setdefault(category, []).append((page, slot, party))
    for items in result.values():
        items.sort()
    return result


def _astro_party_block(rewards, queue_start, count):
    """
    Compact Astrocore list of /partyplan: per category, one line per party
    with the four kinds ("P11 : GC 1-1 | DC 3-3 | ...", page-slot each).
    Empty when no queue gets Astrocore.
    """
    kinds = SPREAD_GROUPS["astro"]
    abbreviations = {reward: reward.split("_")[1] for reward in kinds}
    items = {r: _items_by_category(rewards[r], queue_start, count) for r in kinds}

    lines = []
    for category in LINKED:
        parties = {}  # party -> {reward: ["page-slot"]}, in position order
        for r in kinds:
            for page, slot, party in items[r][category]:
                parties.setdefault(party, {}).setdefault(r, []).append(
                    f"{page}-{slot}"
                )
        if not parties:
            continue

        lines.extend(["", category])
        width = max(len(f"P{party}") for party in parties)
        for party, cells in parties.items():
            text = " | ".join(
                f"{abbreviations[r]} {', '.join(cells.get(r, ['-']))}"
                for r in kinds
            )
            lines.append(f"{f'P{party}'.ljust(width)} : {text}")

    if not lines:
        return []
    legend = " / ".join(f"{abbreviations[r]} {kind_name(r)}" for r in kinds)
    return [legend, *lines]


QUEUELESS_TITLE = "+1 แยกนอกคิว (ปาร์ตี้ที่ไม่มีคิวหลักได้เฉพาะส่วนนี้ ไม่ได้ขนนก)"


def _spread_party_rows(rewards):
    """Party items of a compute_spread result as (category, party, reward, page, slot)."""
    return [
        (category, party, reward, page, slot)
        for reward, item in rewards.items()
        for category, page, slot, party in item["party_items"]
    ]


def _card_text(cards):
    """
    " + Card GL Page 1 - slot 1, Page 1 - slot 2 + Card LP Page 6 - slot 1"

    cards: [(category, page, slot)]. Cards of the same category that follow
    each other share one "+ Card XX" so the line stays short.
    """
    text = ""
    last_category = None
    for category, page, slot in cards:
        place = f"Page {page} - slot {slot}"
        if category == last_category:
            text += f", {place}"
        else:
            text += f" + Card {SHORT_NAMES.get(category, category)} {place}"
            last_category = category
    return text


def _astro_text(sets):
    return f" + Astrocore {sets} {'set' if sets == 1 else 'sets'}"


ASTRO_SET_NOTE = "Astrocore 1 set = ครบ 4 ประเภท"


def queueless_lines(rows):
    """
    One line per party without a queue, in the style of the queue table.

    rows: (category, party, reward, page, slot) in rotation order.
    """
    parties = {}
    for category, party, reward, page, slot in rows:
        parties.setdefault(party, []).append((category, reward, page, slot))

    lines = []
    for party, items in parties.items():
        text = f"P{party}"
        text += _card_text(
            [(category, page, slot) for category, reward, page, slot in items if reward == "CARD"]
        )
        astro = [i for i in items if i[1] in SPREAD_GROUPS["astro"]]
        if astro:
            sets = max(
                sum(1 for i in astro if i[1] == reward)
                for reward in SPREAD_GROUPS["astro"]
            )
            text += _astro_text(sets)
        lines.append(text)
    return lines


def render_party_views(last_queue, spread, queue_start, count, view, header):
    """
    Text messages for the party plan.

    view: "queue" (queue - party table), "queue_only" (just queue - party,
    without Card / Astrocore), "card", "astro" or "both" (all).
    """
    rewards = spread["rewards"]
    width = max(2, len(str(last_queue)))
    messages = []

    def add_section(blocks):
        # Every section starts with the heading, like the hand-made posts.
        if header:
            blocks[0] = header + "\n" + blocks[0]
        messages.extend(blocks)

    if view in ("card", "both"):
        lines = []
        items = _items_by_category(rewards["CARD"], queue_start, count)
        for category in LINKED:
            lines.append(category)
            if not items[category]:
                lines.append("(no Card)")
            for page, slot, party in items[category]:
                lines.append(f"Page {page} - slot {slot} : P{party}")
            lines.append("")
        add_section(_chunk_blocks("Card", lines[:-1]))

    if view in ("astro", "both"):
        lines = _astro_party_block(rewards, queue_start, count)
        if lines:
            add_section(_chunk_blocks("Astrocore", lines))

    if view == "queue_only":
        lines = [
            f"{q:0{width}d} - P{party_of(q, queue_start, count)}"
            for q in range(1, last_queue + 1)
        ]
        # Parties that get Card / Astrocore but have no queue are not in the
        # table above, so say so in one line.
        with_queue = {party_of(q, queue_start, count) for q in range(1, last_queue + 1)}
        receiving = {row[1] for row in _spread_party_rows(rewards)} - with_queue
        if receiving:
            ordered = sorted(receiving, key=lambda p: (p - queue_start) % count)
            lines.extend(
                [
                    "",
                    f"ไม่มีคิวหลัก: {compress_parties(ordered, count)} "
                    "(ได้เฉพาะ Card / Astrocore)",
                ]
            )
        # Items handed out one by one outside the queues ("รันแยก"): which
        # parties get them, for parties with or without a queue.
        separate_lines = []
        for label, unit, reward in (
            ("Card", "ใบ", "CARD"),
            ("Astrocore", "ชุด", SPREAD_GROUPS["astro"][0]),
        ):
            parties = rewards[reward]["separate_parties"]
            if parties:
                separate_lines.append(
                    f"รันแยกนอกคิว {label}: {compress_parties(parties, count)} "
                    f"({len(parties)} {unit})"
                )
        if separate_lines:
            lines.extend(["", *separate_lines])
        add_section(_chunk_blocks("queue - party", lines))

    if view in ("queue", "both"):
        lines = []
        has_astro = False
        card = rewards["CARD"]["assignments"]
        for q in range(1, last_queue + 1):
            text = f"{q:0{width}d} - P{party_of(q, queue_start, count)}"
            text += _card_text(card.get(q, []))
            sets = max(
                (len(rewards[r]["assignments"].get(q, [])) for r in SPREAD_GROUPS["astro"]),
                default=0,
            )
            if sets:
                text += _astro_text(sets)
                has_astro = True
            lines.append(text)
        queueless = queueless_lines(_spread_party_rows(rewards))
        if queueless:
            lines.extend(["", QUEUELESS_TITLE, *queueless])
            has_astro = has_astro or any("Astrocore" in line for line in queueless)
        if has_astro:
            # Said once here instead of "(4 ประเภท)" on every line.
            lines = [ASTRO_SET_NOTE, *lines]
        add_section(_chunk_blocks("queue - party", lines))

    return messages
