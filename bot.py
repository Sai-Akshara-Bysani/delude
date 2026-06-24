#250a55

#7a48e8

#https://discord.com/oauth2/authorize?client_id=1518877195165110313&permissions=68608&integration_type=0&scope=bot+applications.commands

import os
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
from game import Game

load_dotenv()

TOKEN = os.getenv("TOKEN")
# After inviting the bot, paste your server (guild) ID here so slash commands
# register instantly during development. Remove for global deployment.
GUILD_ID = int(os.getenv("GUILD_ID", 0)) or None
GUILD = discord.Object(id=GUILD_ID) if GUILD_ID else None

intents = discord.Intents.default()
intents.message_content = True
intents.members = True  # needed to DM members by username

bot = commands.Bot(command_prefix="!", intents=intents)
tree = bot.tree
game = Game()

# Channel where the game is running (set on /create)
game_channel: discord.TextChannel | None = None

# Tracks whose turn it is to ask the question this round
questioner_index = 0

# ==================================================
# HELPERS
# ==================================================

def alive_usernames():
    return [p.username for p in game.get_alive_players()]

def format_player_list(players):
    return "\n".join(f"• {p}" for p in players)

async def dm_user(username: str, message: str):
    """Send a DM to a Discord user by their username."""
    user = discord.utils.get(bot.users, name=username)
    if user:
        try:
            await user.send(message)
        except discord.Forbidden:
            pass  # User has DMs disabled

# ==================================================
# VOTE VIEW — shown privately to each voter
# ==================================================

class VoteView(discord.ui.View):
    """
    Shown privately (ephemeral) to a voter.
    Step 1: shows buttons for each eligible target.
    Step 2: shows a confirm/cancel prompt.
    """

    def __init__(self, voter_username: str, candidates: list[str]):
        super().__init__(timeout=60)
        self.voter_username = voter_username
        self.candidates = candidates
        self.selected: str | None = None
        self._build_candidate_buttons()

    def _build_candidate_buttons(self):
        for name in self.candidates:
            btn = discord.ui.Button(
                label=name,
                style=discord.ButtonStyle.secondary,
                custom_id=f"pick_{name}",
            )
            btn.callback = self._make_pick_callback(name)
            self.add_item(btn)

    def _make_pick_callback(self, name: str):
        async def callback(interaction: discord.Interaction):
            if interaction.user.name != self.voter_username:
                await interaction.response.send_message(
                    "❌ This vote menu isn't for you.", ephemeral=True
                )
                return

            self.selected = name
            # Swap to confirm/cancel view
            confirm_view = ConfirmVoteView(
                voter_username=self.voter_username,
                target_username=name,
            )
            await interaction.response.edit_message(
                content=f"🗳️ You selected **{name}**. Confirm your vote?",
                view=confirm_view,
            )
        return callback


class ConfirmVoteView(discord.ui.View):
    """Step 2: confirm or go back to the candidate list."""

    def __init__(self, voter_username: str, target_username: str):
        super().__init__(timeout=60)
        self.voter_username = voter_username
        self.target_username = target_username

    @discord.ui.button(label="✅ Confirm", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.name != self.voter_username:
            await interaction.response.send_message(
                "❌ This vote menu isn't for you.", ephemeral=True
            )
            return

        success = game.submit_vote(self.voter_username, self.target_username)

        if not success:
            await interaction.response.edit_message(
                content="❌ Your vote couldn't be recorded (invalid target or already voted).",
                view=None,
            )
            return

        await interaction.response.edit_message(
            content=f"✅ Vote cast for **{self.target_username}**. Locked in!",
            view=None,
        )

        # Announce in game channel that this person voted (no target shown)
        if game_channel:
            await game_channel.send(f"🗳️ **{self.voter_username}** has voted.")

        if game.all_votes_received():
            await tally_votes(game_channel)

    @discord.ui.button(label="↩️ Go Back", style=discord.ButtonStyle.secondary)
    async def go_back(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.name != self.voter_username:
            await interaction.response.send_message(
                "❌ This vote menu isn't for you.", ephemeral=True
            )
            return

        candidates = (
            [p.username for p in game.tied_candidates]
            if game.tied_candidates
            else alive_usernames()
        )
        # Remove self from targets
        candidates = [c for c in candidates if c != self.voter_username]

        vote_view = VoteView(
            voter_username=self.voter_username,
            candidates=candidates,
        )
        await interaction.response.edit_message(
            content="🗳️ **Vote to eliminate** — pick a player:",
            view=vote_view,
        )

# ==================================================
# VOTE TRIGGER — sends each alive player their private vote menu
# ==================================================

async def send_vote_menus(channel: discord.TextChannel, candidates: list[str] | None = None):
    """DM or ephemeral-style: send each alive player their vote menu via DM."""
    alive = game.get_alive_players()

    for player in alive:
        user = discord.utils.get(bot.users, name=player.username)
        if not user:
            continue

        eligible = candidates if candidates else [
            p.username for p in alive if p.username != player.username
        ]

        view = VoteView(voter_username=player.username, candidates=eligible)
        try:
            await user.send(
                "🗳️ **Vote to eliminate** — pick who you think is an imposter:",
                view=view,
            )
        except discord.Forbidden:
            await channel.send(
                f"⚠️ Couldn't DM **{player.username}** — they need to enable DMs."
            )

# ==================================================
# ROUND FLOW
# ==================================================

async def start_round(channel: discord.TextChannel):
    global questioner_index

    game.start_round()
    alive = game.get_alive_players()

    questioner_index = questioner_index % len(alive)
    questioner = alive[questioner_index]
    questioner_index += 1
    game.current_questioner = questioner

    await channel.send(
        f"\n━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 **Round {game.round_number}**\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📣 **{questioner.username}**, it's your turn!\n"
        f"Use `/ask` to set the question for this round."
    )


async def reveal_answers(channel: discord.TextChannel):
    displayed = game.get_display_answers()

    lines = [f"**📋 Answers — Round {game.round_number}**\n*\"{game.current_question}\"*\n"]
    for displayed_name, ans in displayed.items():
        lines.append(f"• **{displayed_name}**: {ans}")

    lines.append("\n🗳️ **Voting time!** Check your DMs to cast your vote.")
    await channel.send("\n".join(lines))

    # Send each player their private vote menu
    candidates = [
        p.username for p in game.get_alive_players()
    ]
    # Each player's own menu will exclude themselves (done inside VoteView)
    await send_vote_menus(channel, candidates)


async def tally_votes(channel: discord.TextChannel):
    result, is_tie = game.count_votes()

    if is_tie:
        tied_names = [p.username for p in result]
        game.clear_votes_for_revote()

        await channel.send(
            f"🤝 **It's a tie!**\n"
            f"Tied players: {', '.join(f'**{n}**' for n in tied_names)}\n\n"
            f"🔁 **Re-vote!** Check your DMs — you can only pick from the tied players."
        )
        await send_vote_menus(channel, candidates=tied_names)
        return

    eliminated = result
    was_imposter = game.is_imposter(eliminated)
    game.eliminate_player(eliminated)

    reveal = "🔴 an **IMPOSTER**" if was_imposter else "🟢 **INNOCENT**"
    await channel.send(
        f"\n⚡ **{eliminated.username}** has been eliminated!\n"
        f"They were... {reveal}!\n"
    )

    if game.check_innocents_win():
        await channel.send(
            "🎉 **INNOCENTS WIN!** All imposters have been found!\n"
            f"The imposters were: {', '.join(f'**{p.username}**' for p in game.imposters)}\n"
            "Use `/create` to start a new game."
        )
        game.end_game()
        return

    if game.check_imposters_win():
        imposter_names = ', '.join(f'**{p.username}**' for p in game.imposters)
        await channel.send(
            f"😈 **IMPOSTERS WIN!** Too many innocents were eliminated.\n"
            f"The imposters were: {imposter_names}\n"
            "Use `/create` to start a new game."
        )
        game.end_game()
        return

    await channel.send(
        f"Remaining: {', '.join(alive_usernames())}\n"
        f"Wrong eliminations: **{game.wrong_eliminations}/{game.max_wrong_eliminations}**\n"
        f"Imposters remaining: **{game.no_of_imposters}**"
    )
    await start_round(channel)

# ==================================================
# EVENTS
# ==================================================

@bot.event
async def on_ready():
    if GUILD:
        tree.copy_global_to(guild=GUILD)
        await tree.sync(guild=GUILD)
    else:
        await tree.sync()
    print(f"🎭 Delude is online as {bot.user}")
    print("Slash commands synced.")

# ==================================================
# SLASH COMMANDS — LOBBY
# ==================================================

@tree.command(name="create", description="Create a new Delude game lobby.")
async def create(interaction: discord.Interaction):
    global game_channel, questioner_index
    game.create_game()
    game_channel = interaction.channel
    questioner_index = 0
    await interaction.response.send_message(
        "🎭 **Delude** game created!\n"
        "Players can join with `/join`.\n"
        "Start with `/start` once at least 4 players are in."
    )


@tree.command(name="join", description="Join the Delude game lobby.")
async def join(interaction: discord.Interaction):
    if not game.created:
        await interaction.response.send_message(
            "❌ No game created yet. Use `/create` first.", ephemeral=True
        )
        return

    if game.started:
        await interaction.response.send_message(
            "❌ Game already started — wait for the next one!", ephemeral=True
        )
        return

    username = interaction.user.name

    if game.find_player(username):
        await interaction.response.send_message(
            "⚠️ You're already in the lobby!", ephemeral=True
        )
        return

    game.add_player(username)
    await interaction.response.send_message(
        f"✅ **{username}** joined! ({game.get_player_count()} player(s) in lobby)"
    )


@tree.command(name="leave", description="Leave the lobby (before the game starts).")
async def leave(interaction: discord.Interaction):
    if game.started:
        await interaction.response.send_message(
            "❌ Can't leave mid-game.", ephemeral=True
        )
        return

    username = interaction.user.name

    if not game.find_player(username):
        await interaction.response.send_message(
            "⚠️ You're not in the lobby.", ephemeral=True
        )
        return

    game.remove_player(username)
    await interaction.response.send_message(
        f"👋 **{username}** left. ({game.get_player_count()} player(s) remaining)"
    )


@tree.command(name="players", description="List players currently in the lobby.")
async def players(interaction: discord.Interaction):
    if not game.created:
        await interaction.response.send_message(
            "❌ No active game. Use `/create`.", ephemeral=True
        )
        return

    player_list = game.get_players()
    if not player_list:
        await interaction.response.send_message("The lobby is empty.", ephemeral=True)
        return

    names = format_player_list([p.username for p in player_list])
    await interaction.response.send_message(
        f"**Players in lobby ({len(player_list)}):**\n{names}"
    )


# ==================================================
# SLASH COMMANDS — START
# ==================================================

@tree.command(name="start", description="Start the game (requires 4+ players).")
async def start(interaction: discord.Interaction):
    global game_channel

    if not game.created:
        await interaction.response.send_message(
            "❌ No game created. Use `/create` first.", ephemeral=True
        )
        return

    if game.started:
        await interaction.response.send_message(
            "❌ Game is already running!", ephemeral=True
        )
        return

    if not game.can_start():
        await interaction.response.send_message(
            f"❌ Need at least 4 players. Currently: {game.get_player_count()}",
            ephemeral=True,
        )
        return

    game.start_game()
    game_channel = interaction.channel

    await interaction.response.send_message(
        f"🎭 **The game has begun!** {game.get_player_count()} players.\n"
        f"⚠️ There are **{game.no_of_imposters} imposters** among you.\n"
        f"Wrong eliminations allowed: **{game.max_wrong_eliminations}**\n\n"
        "Everyone will receive their role via DM now..."
    )

    # DM roles
    for player in game.get_players():
        if game.is_imposter(player):
            assigned = game.get_assigned_identity(player)
            await dm_user(
                player.username,
                f"🔴 **You are an IMPOSTER!**\n"
                f"Answer all questions **as if you are `{assigned.username}`**.\n"
                f"Stay hidden! 🎭",
            )
        else:
            await dm_user(
                player.username,
                f"🟢 **You are INNOCENT.**\n"
                f"Answer honestly as yourself and find the imposters! 🔍",
            )

    await start_round(interaction.channel)


# ==================================================
# SLASH COMMANDS — IN GAME
# ==================================================

@tree.command(name="ask", description="Set the question for this round (questioner only).")
@app_commands.describe(question="The question for all players to answer this round.")
async def ask(interaction: discord.Interaction, question: str):
    if not game.started:
        await interaction.response.send_message(
            "❌ No game in progress.", ephemeral=True
        )
        return

    username = interaction.user.name
    questioner = game.current_questioner

    if not questioner or username != questioner.username:
        await interaction.response.send_message(
            f"⚠️ Only **{questioner.username}** can ask the question this round.",
            ephemeral=True,
        )
        return

    game.set_question(question, username)
    alive = game.get_alive_players()
    names = ", ".join(p.username for p in alive)

    await interaction.response.send_message(
        f"❓ **Question for Round {game.round_number}:**\n"
        f"*{question}*\n\n"
        f"Players — answer via `/answer` (or DM me directly).\n"
        f"Waiting on: {names}"
    )


@tree.command(name="answer", description="Submit your answer for this round.")
@app_commands.describe(answer="Your answer to the round question.")
async def answer(interaction: discord.Interaction, answer: str):
    if not game.started:
        await interaction.response.send_message(
            "❌ No game in progress.", ephemeral=True
        )
        return

    if not game.current_question:
        await interaction.response.send_message(
            "⚠️ No question has been set yet.", ephemeral=True
        )
        return

    username = interaction.user.name
    player = game.find_player(username)

    if not player:
        await interaction.response.send_message(
            "❌ You're not in this game.", ephemeral=True
        )
        return

    if not player.alive:
        await interaction.response.send_message(
            "💀 You're eliminated and can't answer.", ephemeral=True
        )
        return

    if game.has_answered(username):
        await interaction.response.send_message(
            "⚠️ You've already submitted an answer this round.", ephemeral=True
        )
        return

    success = game.submit_answer(username, answer)
    if not success:
        await interaction.response.send_message(
            "❌ Couldn't record your answer.", ephemeral=True
        )
        return

    # Confirm privately so nobody sees the answer in the channel
    await interaction.response.send_message(
        f"✅ Answer recorded!", ephemeral=True
    )

    # Let the channel know someone answered (no content revealed)
    if game_channel:
        answered_count = len(game.answers)
        total = len(game.get_alive_players())
        await game_channel.send(
            f"📝 **{username}** answered. ({answered_count}/{total})"
        )

    if game.all_answers_received():
        await reveal_answers(game_channel)


@tree.command(name="vote", description="Open your private voting menu.")
async def vote(interaction: discord.Interaction):
    if not game.started:
        await interaction.response.send_message(
            "❌ No game in progress.", ephemeral=True
        )
        return

    username = interaction.user.name
    voter = game.find_player(username)

    if not voter:
        await interaction.response.send_message(
            "❌ You're not in this game.", ephemeral=True
        )
        return

    if not voter.alive:
        await interaction.response.send_message(
            "💀 You're eliminated and can't vote.", ephemeral=True
        )
        return

    if game.has_voted(username):
        await interaction.response.send_message(
            "⚠️ You've already voted this round.", ephemeral=True
        )
        return

    if not game.answers or not game.all_answers_received():
        await interaction.response.send_message(
            "⚠️ Voting hasn't opened yet — wait for all answers to come in.",
            ephemeral=True,
        )
        return

    candidates = (
        [p.username for p in game.tied_candidates]
        if game.tied_candidates
        else [p.username for p in game.get_alive_players() if p.username != username]
    )

    view = VoteView(voter_username=username, candidates=candidates)
    await interaction.response.send_message(
        "🗳️ **Vote to eliminate** — pick who you think is an imposter:",
        view=view,
        ephemeral=True,
    )


# ==================================================
# SLASH COMMANDS — UTILITY
# ==================================================

@tree.command(name="status", description="Show the current game status.")
async def status(interaction: discord.Interaction):
    if not game.created:
        await interaction.response.send_message(
            "No active game. Use `/create` to start one.", ephemeral=True
        )
        return

    if not game.started:
        await interaction.response.send_message(
            f"**Lobby** — {game.get_player_count()} player(s) waiting.\n"
            f"{format_player_list([p.username for p in game.get_players()])}\n"
            "Use `/start` when ready.",
            ephemeral=True,
        )
        return

    alive = game.get_alive_players()
    eliminated = [p for p in game.get_players() if not p.alive]

    lines = [
        f"**🎭 Delude — Round {game.round_number}**",
        f"Alive ({len(alive)}): {', '.join(p.username for p in alive)}",
    ]
    if eliminated:
        lines.append(
            f"Eliminated ({len(eliminated)}): {', '.join(p.username for p in eliminated)}"
        )
    lines.append(
        f"Wrong eliminations: {game.wrong_eliminations}/{game.max_wrong_eliminations}"
    )
    lines.append(f"Imposters remaining: {game.no_of_imposters}")

    await interaction.response.send_message("\n".join(lines), ephemeral=True)


@tree.command(name="end", description="Force end the current game.")
async def end(interaction: discord.Interaction):
    if not game.created:
        await interaction.response.send_message(
            "No active game to end.", ephemeral=True
        )
        return

    imposters = [p.username for p in game.imposters] if game.started else []
    game.end_game()

    msg = "🛑 Game has been ended."
    if imposters:
        msg += f"\nThe imposters were: **{', '.join(imposters)}**"
    await interaction.response.send_message(msg)


@tree.command(name="delude", description="Show all Delude commands and how to play.")
async def delude_help(interaction: discord.Interaction):
    await interaction.response.send_message(
        "**🎭 Delude — Command Reference**\n\n"
        "**Lobby:**\n"
        "`/create` — Create a new game\n"
        "`/join` — Join the lobby\n"
        "`/leave` — Leave the lobby\n"
        "`/players` — List lobby players\n"
        "`/start` — Start the game (4+ players)\n\n"
        "**In-game:**\n"
        "`/ask <question>` — Ask the round question (questioner only)\n"
        "`/answer <answer>` — Submit your answer (ephemeral — only you see it)\n"
        "`/vote` — Open your private vote menu\n"
        "`/status` — Show game state\n"
        "`/end` — Force end the game\n\n"
        "**How to play:**\n"
        "Each round, one player asks a question. Everyone answers — "
        "but imposters answer *as the person they've been swapped with*. "
        "Vote out who you think is an imposter. "
        "Innocents win when all imposters are gone. "
        "Imposters win if too many innocents are eliminated!",
        ephemeral=True,
    )


@bot.command()
async def ping(ctx):
    await ctx.send("🎭 Delude is alive!")


bot.run(TOKEN)
