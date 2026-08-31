# Name: Test Fixture
# College: Test Fixture
# Roll Number: Test Fixture

"""foresight_deflation -- TEST FIXTURE ONLY, never a submission.

Replica of the live leaderboard's o10_foresight_deflation (qs_v6: +74.27).

Strategy: refuse to contest FORESIGHT at all, and concentrate the whole 24 TE
budget on the powers whose payoff does not depend on reading the opponent.
The name says "deflation" and the mechanism that fits it is this: FORESIGHT is
the power everyone overpays for, so decline to bid it up. The opponent then
wins it uncontested at whatever their own valuation shades to, and every TE
they sink into it is TE not available for SUBSTITUTE or the shift powers --
and TE_SALVAGE means unspent TE is worth 0.08 PnL/point outright.

This is the pool's test of whether our FORESIGHT table is still too rich. An
opponent who never contests a power makes overvaluing it maximally expensive,
because there is no bidding war to justify the price -- we simply pay it.
"""

import random


class Bot:
    name = "ForesightDeflate"

    def reset(self, seat, config, seed):
        self.config = config
        self.rng = random.Random(seed)
        self._anchor = None

    def _value(self, obs):
        est = 0.0 if self._anchor is None else self._anchor
        if obs.foresight:
            n_r = self.config.REVEAL_PER_ROUND * obs.round
            if len(obs.foresight) >= n_r:
                est = float(sum(obs.foresight))
            else:
                est = sum(obs.foresight) * (n_r / max(1, len(obs.foresight)))
        return float(obs.k_mine) + est

    def bid(self, obs, offered):
        if not offered or obs.te_mine <= 0:
            return {}
        out = {}
        for name in offered:
            if name == "FORESIGHT":
                continue          # deliberately never contested
            want = {"SUBSTITUTE": 13, "TRICK_ROOM": 10, "STEALTH_ROCK": 9,
                    "TRANSFORM": 7}.get(name, 3)
            amt = min(want, obs.te_mine)
            if amt > 0:
                out[name] = amt
        while sum(out.values()) > obs.te_mine and out:
            del out[min(out, key=lambda k: out[k])]
        return out

    def quote(self, obs):
        v = int(round(self._value(obs)))
        cap = obs.final_cap
        lo = v - cap // 2
        return (lo, lo + cap)

    def respond(self, obs, quote, turn):
        bid, ask = quote
        if turn == 2 and not obs.is_maker:
            self._anchor = (bid + ask) / 2.0

        v = self._value(obs)
        edge_buy = v - ask
        edge_sell = bid - v

        if turn == self.config.N_TURNS:
            mid = (bid + ask) // 2
            val_force = mid - v - self.config.FORCED_FILL_FEE
            if val_force >= edge_buy and val_force >= edge_sell:
                return ("COUNTER", ask, ask)
            return "ACCEPT_BUY" if edge_buy >= edge_sell else "ACCEPT_SELL"

        if edge_buy > 1.5 and edge_buy >= edge_sell:
            return "ACCEPT_BUY"
        if edge_sell > 1.5:
            return "ACCEPT_SELL"

        span = ask - bid
        w = min(span, max(obs.final_cap, span - self.config.MIN_REDUCTION))
        nb = int(round(v)) - w // 2
        nb = max(bid, min(nb, ask - w))
        return ("COUNTER", nb, nb + w)

    def use_transform(self, obs):
        return abs(obs.k_mine) <= 1
