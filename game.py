import random

class Player:
    def __init__(self, username):
        self.username = username
        self.alive = True

    def __str__(self):
        return self.username

class Game:
    def __init__(self):
        self.created = False
        self.started = False

        self.players = []

        self.no_of_imposters = 0
        self.imposters = []

        self.imposter_map = {}

        self.current_question = None
        self.current_questioner = None
        self.answers = {}

        self.votes = {}
        self.votes_count = {}

        self.round_number = 0

        self.wrong_eliminations = 0
        self.max_wrong_eliminations = 0

        # For tie re-votes: list of Player objects that are tied
        self.tied_candidates = []

    # ==================================================
    # LOBBY
    # ==================================================

    def create_game(self):
        self.players.clear()

        self.imposters.clear()
        self.imposter_map.clear()

        self.answers.clear()
        self.votes.clear()
        self.votes_count.clear()

        self.round_number = 0

        self.wrong_eliminations = 0

        self.tied_candidates = []
        self.current_questioner = None

        self.started = False
        self.created = True

    def add_player(self, username):
        new_player = Player(username)
        self.players.append(new_player)

    def find_player(self, username):
        for player in self.players:
            if player.username == username:
                return player
            
        return None

    def remove_player(self, username):
        player = self.find_player(username)

        if player:
            self.players.remove(player)

    def get_player_count(self):
        return len(self.players)

    def get_players(self):
        return self.players

    # ==================================================
    # START GAME
    # ==================================================

    def can_start(self):
        if self.get_player_count() >= 4:
            return True
        
        return False

    def start_game(self):

        self.no_of_imposters = self.calculate_imposter_count()
        self.max_wrong_eliminations = self.no_of_imposters

        self.assign_imposters()
        self.create_identity_cycle()

        self.started = True

    # ==================================================
    # IMPOSTERS
    # ==================================================

    def calculate_imposter_count(self): 
        players = self.get_player_count()

        if players <= 6:
            return 2

        elif players <= 9:
            return 3

        elif players <= 11:
            return 4

        else:
            return 5

    def assign_imposters(self):
        self.imposters = random.sample(
            self.players,
            self.no_of_imposters
        )

    def create_identity_cycle(self):
        self.imposter_map.clear()

        for i in range(len(self.imposters)):

            current = self.imposters[i]

            next_imposter = self.imposters[
                (i + 1) % len(self.imposters)
            ]

            self.imposter_map[current] = next_imposter

    def is_imposter(self, player):
        return player in self.imposters

    def get_assigned_identity(self, player):
        if player in self.imposter_map:
            return self.imposter_map[player]

        return player
    
    def get_alive_players(self):
        alive_players = []

        for player in self.players:

            if player.alive:
                alive_players.append(player)

        return alive_players

    # ==================================================
    # QUESTIONS
    # ==================================================

    def set_question(self, question, questioner_username=None):
        self.current_question = question
        if questioner_username:
            self.current_questioner = self.find_player(questioner_username)

    def submit_answer(self, username, answer):
        player = self.find_player(username)

        if not player or not player.alive:
            return False

        self.answers[player] = answer
        return True

    def all_answers_received(self):
        alive = self.get_alive_players()
        return len(self.answers) == len(alive)

    def has_answered(self, username):
        player = self.find_player(username)
        return player in self.answers

    def get_display_answers(self):
        displayed_answers = {}

        for player, answer in self.answers.items():

            displayed_name = self.get_assigned_identity(player)

            displayed_answers[
                displayed_name.username
            ] = answer

        return displayed_answers

    # ==================================================
    # VOTING
    # ==================================================

    def submit_vote(self, voter_username, target_username):
        voter = self.find_player(voter_username)
        target = self.find_player(target_username)

        if not voter or not voter.alive:
            return False

        if not target or not target.alive:
            return False

        # In a re-vote, only tied candidates are valid targets
        if self.tied_candidates and target not in self.tied_candidates:
            return False

        self.votes[voter] = target
        return True

    def has_voted(self, username):
        voter = self.find_player(username)
        return voter in self.votes

    def all_votes_received(self):
        alive = self.get_alive_players()
        return len(self.votes) == len(alive)

    def count_votes(self):
        """
        Counts votes and returns either:
          - (player, False)  → clear winner, no tie
          - (tied_list, True) → tie between these players, re-vote needed
        """
        self.votes_count.clear()

        for target in self.votes.values():
            if target in self.votes_count:
                self.votes_count[target] += 1
            else:
                self.votes_count[target] = 1

        if not self.votes_count:
            return None, False

        max_votes = max(self.votes_count.values())
        top_players = [
            p for p, v in self.votes_count.items() if v == max_votes
        ]

        if len(top_players) > 1:
            self.tied_candidates = top_players
            return top_players, True

        self.tied_candidates = []
        return top_players[0], False

    def clear_votes_for_revote(self):
        """Reset votes (but keep tied_candidates) for a re-vote round."""
        self.votes.clear()
        self.votes_count.clear()

    def eliminate_player(self, player):
        player.alive = False

        if player in self.imposters:
            self.no_of_imposters -= 1

        else:
            self.wrong_eliminations += 1

        # Clear tie state after elimination
        self.tied_candidates = []

    # ==================================================
    # WIN CONDITIONS
    # ==================================================

    def check_innocents_win(self):
        if self.no_of_imposters == 0:
            return True
        
        return False

    def check_imposters_win(self):
        max_limit = self.max_wrong_eliminations

        if self.wrong_eliminations == max_limit:
            return True
        
        return False

    # ==================================================
    # ROUND CONTROL
    # ==================================================

    def start_round(self):
        self.answers.clear()
        self.votes.clear()
        self.votes_count.clear()
        self.tied_candidates = []
        self.current_questioner = None

        self.round_number += 1


    def end_game(self):
        self.players.clear()

        self.imposters.clear()
        self.imposter_map.clear()

        self.answers.clear()
        self.votes.clear()
        self.votes_count.clear()

        self.round_number = 0

        self.wrong_eliminations = 0
        self.tied_candidates = []
        self.current_questioner = None

        self.started = False
        self.created = False
        