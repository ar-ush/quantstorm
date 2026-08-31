# Name: Test Fixture
# College: N/A
# Roll Number: N/A

"""
always_accept.py -- test-only opponent, NOT a submission candidate.

Never counters. As Taker, accepts immediately on turn 2 in whichever
direction its crude own-hand valuation prefers, blind to how good the price
actually is. Stresses whether our Maker quoting (honest center at floor
width) is giving away more surplus than it should against a counterparty
that will trade at any price without negotiating.
"""

import random


class Bot:
    name = "AlwaysAccept"

    def reset(self, seat, config, seed):
        self.seat = seat
        self.config = config
        self.rng = random.Random(seed)

    def bid(self, obs, offered):
        return {}

    def quote(self, obs):
        v = round(obs.k_mine + sum(obs.foresight))
        cap = obs.spread_cap
        lo = v - cap // 2
        return (lo, lo + cap)

    def respond(self, obs, quote, turn):
        bid, ask = quote
        v = obs.k_mine + sum(obs.foresight)
        mid = (bid + ask) / 2.0
        return "ACCEPT_BUY" if v >= mid else "ACCEPT_SELL"

    def use_transform(self, obs):
        return abs(obs.k_mine) <= 1
