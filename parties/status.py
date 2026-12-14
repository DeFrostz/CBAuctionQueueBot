"""Queue status text used by /checkconfig and /queuelist."""

from database import (
    get_max_queue_no,
    get_party_plan,
)
from .rotation import (
    SCOPE_CATEGORIES,
)


# -------------------------
# Queue status (/checkconfig and /queuelist)
# -------------------------


def queue_status_text(guild_id, scope):
    """
    Whether the saved queues of a scope ("linked" / "emperium") are usable:
    none, generated for the ongoing war, left from an ended war, or made
    before the party plan was changed.
    """
    last_queue = get_max_queue_no(guild_id, SCOPE_CATEGORIES[scope])
    if last_queue == 0:
        return "No queues yet (run /generate)"

    queues = f"{last_queue} queue(s)"
    plan = get_party_plan(guild_id, scope)
    if plan is None:
        return f"{queues} generated"
    if plan["day_closed"]:
        return f"{queues} from an ended war (run /generate for the next war)"
    if plan["used_queue_start"] is None:
        return f"{queues}, party plan changed after /generate (run /generate again)"
    return f"{queues} generated, war ongoing"
