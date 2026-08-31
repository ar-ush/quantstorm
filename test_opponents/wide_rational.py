"""A rational opponent that opens WIDE, so our counter policy actually matters.

test_opponents/rational_taker.py opens at the floor, which locks the round and
means we never get to counter it at all -- it scored an identical +5.74 against
every counter-policy variant in derive_taker_lockout.py, so it carries zero
information about counters. This bot is its complement: it opens at the CAP, so
every one of our counters is exercised, and it responds with exact three-way
pricing and NO accept threshold, so it never leaves value in the force branch
for us to farm.

Together the two are the minimax bracket for counter policy: rational_taker
prices the floor-lockout branch, wide_rational prices the negotiation branch.
"""

import random


class Bot:
    name = "WideRational"

    def reset(self, seat, config, seed):
        self.seat = seat
        self.config = config
        self.rng = random.Random(seed)
        self._anchor = {}

    def _shift_mag(self, powers):
        return sum(int(self.config.POWERS[n]["magnitude"])
                   for n in ("TRICK_ROOM", "STEALTH_ROCK")
                   if n in powers and n in self.config.POWERS)

    def _value(self, obs):
        v = float(obs.k_mine)
        if obs.foresight:
            n_r = self.config.REVEAL_PER_ROUND * obs.round
            n = len(obs.foresight)
            v += sum(obs.foresight) * (n_r / n if n < n_r else 1.0)
        elif self._anchor:
            v += self._anchor[max(self._anchor)]
        return v

    def bid(self, obs, offered):
        if not offered or obs.te_mine <= 0:
            return {}
        left = max(1, self.config.N_ROUNDS - obs.round + 1)
        amt = min(obs.te_mine, max(1, obs.te_mine // left))
        return {offered[0]: amt}

    def quote(self, obs):
        # Widest legal opening: maximum room to retreat through.
        v = int(round(self._value(obs)))
        w = obs.spread_cap
        return (v - w // 2, v - w // 2 + w)

    def respond(self, obs, quote, turn):
        bid, ask = quote
        if turn == 2 and not obs.is_maker and obs.round not in self._anchor:
            self._anchor[obs.round] = (bid + ask) / 2.0

        v = self._value(obs)
        buy, sell = v - ask, bid - v

        if turn == self.config.N_TURNS:
            floor = obs.final_cap
            nb = max(bid, ask - floor)
            fmid = (nb + ask) // 2
            force = ((fmid + self._shift_mag(obs.powers_mine)
                      - self._shift_mag(obs.powers_theirs)) - v
                     - self.config.FORCED_FILL_FEE)
            if force > buy and force > sell:
                return ("COUNTER", nb, ask)
            return "ACCEPT_BUY" if buy >= sell else "ACCEPT_SELL"

        # No threshold: take any positive edge rather than riding to the fill.
        if buy > 0 and buy >= sell:
            return "ACCEPT_BUY"
        if sell > 0:
            return "ACCEPT_SELL"

        span = ask - bid
        if span <= obs.final_cap:
            return "ACCEPT_BUY" if buy >= sell else "ACCEPT_SELL"
        w = max(obs.final_cap, span - self.config.MIN_REDUCTION)
        nb = int(round(v)) - w // 2
        nb = max(bid, min(nb, ask - w))
        return ("COUNTER", nb, nb + w)

    def use_transform(self, obs):
        return abs(obs.k_mine) <= 1
