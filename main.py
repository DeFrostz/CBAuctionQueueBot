import hashlib
import json
import os
from pathlib import Path

import discord
from discord.ext import commands

from config import TOKEN
from database import init_database


intents = discord.Intents.default()

bot = commands.Bot(command_prefix="!", intents=intents)

commands_synced = False

# Support either a single SYNC_GUILD_ID or multiple as comma-separated SYNC_GUILD_IDS
SYNC_GUILD_ID = os.environ.get("SYNC_GUILD_ID")
SYNC_GUILD_IDS = os.environ.get("SYNC_GUILD_IDS")


# Remembers what was already registered on Discord, so a restart does not
# repeat the same requests (hosts that share an IP get rate limited easily).
# Set FORCE_SYNC=1 to ignore it once.
SYNC_STATE_PATH = Path("data") / "sync_state.json"


def load_sync_state():
    try:
        return json.loads(SYNC_STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_sync_state(state):
    try:
        SYNC_STATE_PATH.parent.mkdir(exist_ok=True)
        SYNC_STATE_PATH.write_text(json.dumps(state), encoding="utf-8")
    except OSError as e:
        print(f"Could not save sync state: {e}")


def commands_fingerprint():
    """Hash of every command definition as Discord would receive it."""
    payload = [command.to_dict(bot.tree) for command in bot.tree.get_commands()]
    text = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sync_is_forced():
    return os.environ.get("FORCE_SYNC", "").strip() not in ("", "0", "false", "False")


async def sync_guild_commands(guild, fingerprint=None):
    """
    Register the commands in one server. Returns True on success.
    With a fingerprint, nothing is sent when this server already has them.
    """
    name = getattr(guild, "name", "guild")
    state = load_sync_state()
    synced_guilds = state.setdefault("guilds", {})
    if fingerprint and not sync_is_forced() and synced_guilds.get(str(guild.id)) == fingerprint:
        print(f"Commands already up to date in {name} ({guild.id}), skipped")
        return True
    try:
        bot.tree.copy_global_to(guild=guild)
        synced = await bot.tree.sync(guild=guild)
    except Exception as e:
        print(f"Failed to sync commands to {name} ({guild.id}): {e}")
        return False
    print(f"Synced {len(synced)} commands to {name} ({guild.id})")
    if fingerprint:
        state = load_sync_state()
        state.setdefault("guilds", {})[str(guild.id)] = fingerprint
        save_sync_state(state)
    return True


def extra_guilds():
    """Servers named in SYNC_GUILD_ID / SYNC_GUILD_IDS (comma-separated)."""
    text = SYNC_GUILD_IDS or SYNC_GUILD_ID or ""
    guilds = []
    for part in (s.strip() for s in text.split(",")):
        if not part:
            continue
        if not part.isdigit():
            print(f"SYNC_GUILD_ID is invalid: {part}")
            continue
        guilds.append(discord.Object(id=int(part)))
    return guilds


async def remove_global_commands():
    """
    Delete the global copy on Discord, otherwise every command is listed twice
    next to the server copy. The command definitions in the bot stay, so new
    servers can still be synced.
    """
    state = load_sync_state()
    if state.get("global_removed") and not sync_is_forced():
        return
    try:
        await bot.http.bulk_upsert_global_commands(bot.application_id, [])
    except Exception as e:
        print(f"Failed to remove global commands: {e}")
        return
    state["global_removed"] = True
    save_sync_state(state)
    print("Removed global commands (commands are registered per server)")


@bot.event
async def on_ready():
    global commands_synced

    print(f"Bot Online : {bot.user}")
    print(
        f"Connected to {len(bot.guilds)} server(s): "
        f"{', '.join(guild.name for guild in bot.guilds) or 'none'}"
    )

    if commands_synced:
        return

    # Commands are registered per server only: they show up immediately and,
    # without a global copy, only once.
    fingerprint = commands_fingerprint()
    connected = {guild.id: guild for guild in bot.guilds}
    results = [await sync_guild_commands(guild, fingerprint) for guild in connected.values()]

    for guild in extra_guilds():
        if guild.id not in connected:
            await sync_guild_commands(guild, fingerprint)

    if not results:
        print("No Discord servers found for this bot")
        return

    # Keep the global copy while any server could not be synced.
    if all(results):
        await remove_global_commands()

    commands_synced = True


@bot.event
async def on_guild_join(guild):
    await sync_guild_commands(guild, commands_fingerprint())


async def load_extensions():
    await bot.load_extension("cogs.config_commands")
    await bot.load_extension("cogs.party_commands")
    await bot.load_extension("cogs.generate")
    await bot.load_extension("cogs.queue")
    await bot.load_extension("cogs.queue_panel")
    # Load last so all slash commands already exist before checks are attached.
    await bot.load_extension("cogs.permissions")


async def main():
    init_database()

    async with bot:
        await load_extensions()

        await bot.start(TOKEN)


def run():
    """Start the bot. Ctrl+C / the Stop button ends it quietly."""
    import asyncio

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Bot stopped")


if __name__ == "__main__":
    run()
