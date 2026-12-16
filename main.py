import os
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


async def sync_guild_commands(guild):
    """Register the commands in one server. Returns True on success."""
    name = getattr(guild, "name", "guild")
    try:
        bot.tree.copy_global_to(guild=guild)
        synced = await bot.tree.sync(guild=guild)
    except Exception as e:
        print(f"Failed to sync commands to {name} ({guild.id}): {e}")
        return False
    print(f"Synced {len(synced)} commands to {name} ({guild.id})")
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
    try:
        await bot.http.bulk_upsert_global_commands(bot.application_id, [])
    except Exception as e:
        print(f"Failed to remove global commands: {e}")
        return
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
    connected = {guild.id: guild for guild in bot.guilds}
    results = [await sync_guild_commands(guild) for guild in connected.values()]

    for guild in extra_guilds():
        if guild.id not in connected:
            await sync_guild_commands(guild)

    if not results:
        print("No Discord servers found for this bot")
        return

    # Keep the global copy while any server could not be synced.
    if all(results):
        await remove_global_commands()

    commands_synced = True


@bot.event
async def on_guild_join(guild):
    await sync_guild_commands(guild)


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
