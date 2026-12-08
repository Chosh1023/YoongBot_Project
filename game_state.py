"""Independent levels; commit a result only after the HOME handshake."""
class GameState:
    def __init__(self, players=("A", "B"), stages=3, names=None):
        self.players = tuple(players)
        self.stages = stages
        self.names = dict(names or {p:f"플레이어 {p}" for p in self.players})
        self.reset()

    def reset(self):
        self.turn = 0
        self.finished = False
        self.winner = None
        self.scores = {p:[0]*self.stages for p in self.players}
        self.pending = None
        self.history = []

    @property
    def player(self):
        return self.players[self.turn % len(self.players)]

    def total(self, player):
        return sum(self.scores[player])

    def level(self, player):
        return min(self.stages, self.total(player)+1)

    @property
    def stage(self):
        return self.level(self.player)

    def submit_result(self, success):
        if self.finished or self.pending is not None:
            return False
        self.pending = (self.player, self.stage, bool(success))
        return True

    def home_done(self):
        if self.pending is None or self.finished:
            return False
        p, stage, success = self.pending
        self.pending = None
        if success:
            self.scores[p][stage-1] = 1
        self.history.append((self.turn+1,p,stage,success))
        if self.total(p) >= self.stages:
            self.finished = True
            self.winner = p
        else:
            self.turn += 1
        return True

    def cancel_pending(self):
        self.pending = None

    def winners(self):
        return [self.winner] if self.winner else []

    def result_text(self):
        totals = " : ".join(str(self.total(p)) for p in self.players)
        return f"{self.names[self.winner]} 승리 ({totals})" if self.winner else totals
