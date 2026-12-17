"""Party plan for Guild League / League Prize.

Each linked queue belongs to a party. Parties form a circle (P1..Pn):
queue 1 is `queue_start`, queue 2 the next party, and so on, wrapping after
the last party. The queue where the day ends decides where tomorrow starts.

Card and Astrocore are "spread" rewards. Feathers decide how many queues
there are; a spread reward is then handed out like this:

  * base      = pool / queues, rounded down (never above the limit per queue).
                Every queue gets the same base.
  * remainder = what is left. It is handed out as +1 to some queues, one per
                queue, following the party rotation from the group's start
                party (Card and Astrocore each have their own pointer).
                A party without any queue is not skipped: its +1 goes to
                the party itself ("party items").
                A pool smaller than the number of queues is just the case
                with base 0.
  * the party of the last +1 decides where tomorrow's rotation starts.

Guild League items come first, then League Prize. The four Astrocore kinds
move together (same queues), so a party gets a complete set.

The code is split by topic; this package re-exports every public name,
so `from parties import ...` keeps working.
"""

from .rotation import (
    GROUP_TITLES,
    SCOPE_CATEGORIES,
    SHORT_NAMES,
    compress_parties,
    compute_spread,
    effective_queue_start,
    group_start,
    kind_name,
    next_party,
    party_label,
    party_of,
    rotation_order,
    spread_summary_lines,
)
from .render import (
    QUEUELESS_TITLE,
    _chunk_blocks,
    queueless_lines,
    render_party_views,
)
from .guild_league import (
    assign_spread,
    build_party_note,
    end_day,
    linked_condition,
    preview_party_plan,
    saved_queueless_blocks,
)
from .emperium import (
    assign_emperium,
    build_emperium_plan_messages,
    emperium_extras,
    emperium_outcome,
    emperium_summary_lines,
    extra_overview_lines,
    party_extra_groups,
)
from .rankinfo import (
    RANK_AREAS,
    find_rank,
    gl_rank_outcome,
    rank_detail_lines,
    rank_names,
    rank_table_lines,
)
from .status import (
    queue_status_text,
)

__all__ = [
    "GROUP_TITLES",
    "SCOPE_CATEGORIES",
    "SHORT_NAMES",
    "compress_parties",
    "compute_spread",
    "effective_queue_start",
    "group_start",
    "kind_name",
    "next_party",
    "party_label",
    "party_of",
    "rotation_order",
    "spread_summary_lines",
    "QUEUELESS_TITLE",
    "_chunk_blocks",
    "queueless_lines",
    "render_party_views",
    "assign_spread",
    "build_party_note",
    "end_day",
    "linked_condition",
    "preview_party_plan",
    "saved_queueless_blocks",
    "assign_emperium",
    "build_emperium_plan_messages",
    "emperium_extras",
    "emperium_outcome",
    "emperium_summary_lines",
    "extra_overview_lines",
    "party_extra_groups",
    "RANK_AREAS",
    "find_rank",
    "gl_rank_outcome",
    "rank_detail_lines",
    "rank_names",
    "rank_table_lines",
    "queue_status_text",
]
