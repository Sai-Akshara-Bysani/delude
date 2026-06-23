#250a55

#7a48e8

#https://discord.com/oauth2/authorize?client_id=1518877195165110313&permissions=68608&integration_type=0&scope=bot+applications.commands

import os
import discord
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("TOKEN")

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

@bot.event
async def on_ready():
    print(f"Delude is online as {bot.user}")

@bot.command()
async def ping(ctx):
    await ctx.send("🎭 Delude is alive!")

bot.run(TOKEN)
