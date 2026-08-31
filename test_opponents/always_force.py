# Name: Test Fixture
# College: N/A
# Roll Number: N/A

"""
always_force.py -- test-only opponent, NOT a submission candidate.

Never accepts, ever -- always counters, riding every round to a forced
midpoint fill, honestly centered otherwise. Stresses whether our shift-power
forcing logic (qs_v*'s final-turn force_gain calculation) is actually correct
against an opponent that races to force regardless of its own edge, and
whether we ever get stuck on the wrong side of a forced fill because we were
too eager to concede early rounds.
"""

import random


class Bot:
    name = "AlwaysForce"

    def reset(self, seat, config, seed):
        self.seat = seat
        self.config = config
        self.rng = random.Random(seed)

    def bid(self, obs, offered):
        return {}

    def quote(self, obs):
        v = round(obs.k_mine + sum(obs.foresight))
        cap = obs.final_cap
        lo = v - cap // 2
        return (lo, lo + cap)

    def respond(self, obs, quote, turn):
        bid, ask = quote
        v = round(obs.k_mine + sum(obs.foresight))
        w = max(0, (ask - bid) - self.config.MIN_REDUCTION)
        center = max(bid, min(v, ask - w))
        return ("COUNTER", center, center + w)

    def use_transform(self, obs):
        return abs(obs.k_mine) <= 1
