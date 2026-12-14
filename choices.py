"""Slash-command dropdowns shared by several cogs."""

import discord

from constants import EMPERIUM_TABLE

# Guild League and League Prize appear as one linked entry.
CATEGORY_CHOICES = [
    discord.app_commands.Choice(
        name="Guild League / League Prize",
        value="Guild League",
    ),
    discord.app_commands.Choice(
        name="Emperium Overrun",
        value="Emperium Overrun",
    ),
    discord.app_commands.Choice(
        name="Designed Auction",
        value="Designed Auction",
    ),
    discord.app_commands.Choice(name="All", value="All"),
]

# Emperium Overrun leagues (Advance / Normal).
EMPERIUM_LEAGUE_CHOICES = [
    discord.app_commands.Choice(name=league, value=league)
    for league in EMPERIUM_TABLE
]
