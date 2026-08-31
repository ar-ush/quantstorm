# Name: Test Fixture
# College: N/A
# Roll Number: N/A

"""
random_legal.py -- test-only opponent, NOT a submission candidate.

Plays uniformly random but legal actions everywhere: random bid split across
offered powers (never over budget), random-width opening quote, random
accept/counter with a legal shrink. Represents an unpredictable/low-skill
hidden bot -- stresses that we never crash, never rely on any assumption
about opponent rationality, and still extract value against noise.
"""

import random


class Bot:
    name = "RandomLegal"

    def reset(self, seat, config, seed):
        self.seat = seat
        self.config = config
        self.rng = random.Random(seed)

    def bid(self, obs, offered):
        if not offered or obs.te_mine <= 0:
            return {}
        budget = obs.te_mine
        out = {}
        for name in offered:
            if budget <= 0:
                break
            amt = self.rng.randint(0, budget)
            out[name] = amt
            budget -= amt
        return out

    def quote(self, obs):
        lo_cap, hi_cap = obs.final_cap, obs.spread_cap
        w = self.rng.randint(lo_cap, hi_cap)
        center = obs.k_mine + self.rng.randint(-3, 3)
        lo = center - w // 2
        return (lo, lo + w)

    def respond(self, obs, quote, turn):
        bid, ask = quote
        choice = self.rng.random()
        if choice < 0.3:
            return "ACCEPT_BUY"
        if choice < 0.6:
            return "ACCEPT_SELL"
        max_w = max(0, (ask - bid) - self.config.MIN_REDUCTION)
        w = self.rng.randint(0, max_w) if max_w > 0 else 0
        lo_bound = bid
        hi_bound = ask - w
        if hi_bound < lo_bound:
            hi_bound = lo_bound
        new_bid = self.rng.randint(lo_bound, hi_bound)
        return ("COUNTER", new_bid, new_bid + w)

    def use_transform(self, obs):
        return self.rng.random() < 0.5
