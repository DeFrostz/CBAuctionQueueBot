"""
Summarise what is inside the bot's database. Read-only: nothing is changed.

Run from the repo root:
    python -m scripts.db_summary                  (reads data/auction.db)
    python -m scripts.db_summary path/to/auction.db

Stop the bot first if you want a copy that is not being written to.
"""
import sqlite3
import sys
from pathlib import Path

from constants import REWARD_NAMES, REWARD_TYPES

DEFAULT_PATH = Path("data/auction.db")

PLAN_TABLES = (
    ("party_plan", "Guild League / League Prize"),
    ("emperium_plan", "Emperium Overrun"),
)


def open_readonly(path):
    # mode=ro means even a bug here cannot write to the file.
    return sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)


def table_exists(conn, name):
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


def guilds_in(conn):
    ids = set()
    for table in ("rewards", "queue_plan", "party_extra", "party_plan", "emperium_plan"):
        if table_exists(conn, table):
            ids.update(r[0] for r in conn.execute(f"SELECT DISTINCT guild_id FROM {table}"))
    return sorted(ids, key=str)


def reward_order(reward):
    return REWARD_TYPES.index(reward) if reward in REWARD_TYPES else len(REWARD_TYPES)


def show_rewards(conn, guild):
    print("\n  Stock and limits (rewards)")
    if not table_exists(conn, "rewards"):
        print("    (no rewards table)")
        return
    rows = conn.execute(
        "SELECT category, reward_type, stock, limit_per_queue FROM rewards "
        "WHERE guild_id=?",
        (guild,),
    ).fetchall()
    if not rows:
        print("    (nothing set)")
        return
    categories = sorted({r[0] for r in rows})
    for category in categories:
        print(f"    {category}")
        items = sorted((r for r in rows if r[0] == category), key=lambda r: reward_order(r[1]))
        for _cat, reward, stock, limit in items:
            name = REWARD_NAMES.get(reward, reward)
            print(f"      {name}: stock {stock}, limit per queue {limit}")


def show_queues(conn, guild):
    print("\n  Generated queues (queue_plan)")
    if not table_exists(conn, "queue_plan"):
        print("    (no queue_plan table)")
        return
    rows = conn.execute(
        "SELECT category, COUNT(DISTINCT queue_no), MIN(queue_no), MAX(queue_no), COUNT(*) "
        "FROM queue_plan WHERE guild_id=? GROUP BY category",
        (guild,),
    ).fetchall()
    if not rows:
        print("    (no queues generated)")
        return
    for category, queues, first, last, entries in sorted(rows):
        print(f"    {category}: {queues} queue(s) (#{first}-#{last}), {entries} item rows")


def show_extras(conn, guild):
    print("\n  +1 of parties without a queue (party_extra)")
    if not table_exists(conn, "party_extra"):
        print("    (no party_extra table)")
        return
    rows = conn.execute(
        "SELECT category, COUNT(DISTINCT party), COUNT(*) FROM party_extra "
        "WHERE guild_id=? GROUP BY category",
        (guild,),
    ).fetchall()
    if not rows:
        print("    (none)")
        return
    for category, parties, entries in sorted(rows):
        print(f"    {category}: {parties} party(ies), {entries} item rows")


def show_plans(conn, guild):
    print("\n  Party plans")
    shown = False
    for table, title in PLAN_TABLES:
        if not table_exists(conn, table):
            continue
        conn.row_factory = sqlite3.Row
        row = conn.execute(f"SELECT * FROM {table} WHERE guild_id=?", (guild,)).fetchone()
        conn.row_factory = None
        if row is None:
            continue
        shown = True
        data = dict(row)
        print(f"    {title}")
        print(f"      parties: {data.get('party_count')}")
        print(f"      queue 1 starts at: P{data.get('queue_start')}")
        print(f"      Card rotation starts at: P{data.get('card_start')}")
        astro = data.get("astro_start")
        print(f"      Astrocore rotation starts at: {'P' + str(astro) if astro is not None else '(same as Card)'}")
        print(f"      war: {'ended' if data.get('day_closed') else 'ongoing'}")
        for label, key in (("last Card +1 party", "last_card_party"),
                           ("last Astrocore +1 party", "last_astro_party"),
                           ("queue 1 party at last generate", "used_queue_start")):
            value = data.get(key)
            print(f"      {label}: {'P' + str(value) if value is not None else '-'}")
    if not shown:
        print("    (no party plan set)")


def main(path):
    path = Path(path)
    if not path.exists():
        print(f"File not found: {path}")
        return 1
    conn = open_readonly(path)
    try:
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        print(f"Database: {path}  ({path.stat().st_size / 1024:.0f} KB)")
        print(f"Tables: {', '.join(tables) if tables else '(none)'}")
        guilds = guilds_in(conn)
        if not guilds:
            print("\nNo data for any server yet.")
            return 0
        print(f"Servers with data: {len(guilds)}")
        for guild in guilds:
            print(f"\n=== Server (guild_id) {guild} ===")
            show_rewards(conn, guild)
            show_plans(conn, guild)
            show_queues(conn, guild)
            show_extras(conn, guild)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PATH))
