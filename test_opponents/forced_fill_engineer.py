# Name: Test Fixture
# College: Test Fixture
# Roll Number: Test Fixture

"""forced_fill_engineer -- TEST FIXTURE ONLY, never a submission.

Replica of the live leaderboard's o08_forced_fill_engineer (qs_v6: +76.27).

Strategy: treat the forced midpoint fill as the intended outcome and engineer
the range it lands on, rather than treating it as a failure to agree.

The engine only lets the T6 speaker force, and T6 is always the Taker, so this
bot plays the two seats differently:

  - As TAKER it steers to T6 and forces whenever shorting the midpoint beats
    both accepts, having spent turns 2 and 4 walking the range DOWN so that
    the midpoint it ends up short at is as high as the nesting rule permits.
  - As MAKER it cannot force, so it does the opposite: it walks the range UP,
    since if the Taker forces, the Maker is long at that midpoint and collects
    the 2-tick fee.

Both halves are the same idea -- move the midpoint to the side your seat will
end up on -- which is the manipulation a bot that merely centres its counters
honestly does not defend against.
"""

import random


class Bot:
    name = "FillEngineer"

    def reset(self, seat, config, seed):
        self.config = config
        self.rng = random.Random(seed)
        self._anchor = None

    def _shift(self, powers):
        return sum(
            int(self.config.POWERS[n]["magnitude"])
            for n in ("TRICK_ROOM", "STEALTH_ROCK")
            if n in powers and n in self.config.POWERS
        )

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
            want = {"TRICK_ROOM": 10, "STEALTH_ROCK": 8, "FORESIGHT": 6,
                    "SUBSTITUTE": 6, "TRANSFORM": 4}.get(name, 3)
            amt = min(want, obs.te_mine)
            if amt > 0:
                out[name] = amt
        while sum(out.values()) > obs.te_mine and out:
            del out[min(out, key=lambda k: out[k])]
        return out

    def quote(self, obs):
        # Wide opening: more room to walk the range before the floor binds.
        v = int(round(self._value(obs)))
        width = obs.spread_cap
        lo = v - width // 2
        return (lo, lo + width)

    def respond(self, obs, quote, turn):
        bid, ask = quote
        if turn == 2 and not obs.is_maker:
            self._anchor = (bid + ask) / 2.0

        v = self._value(obs)
        net = self._shift(obs.powers_mine) - self._shift(obs.powers_theirs)
        edge_buy = v - ask
        edge_sell = bid - v

        if turn == self.config.N_TURNS:
            mid = (bid + ask) // 2
            val_force = (mid + net) - v - self.config.FORCED_FILL_FEE
            if val_force >= edge_buy and val_force >= edge_sell:
                return ("COUNTER", ask, ask)
            return "ACCEPT_BUY" if edge_buy >= edge_sell else "ACCEPT_SELL"

        # Rarely accept -- the forced fill is the plan.
        if edge_buy > 5.0 and edge_buy >= edge_sell:
            return "ACCEPT_BUY"
        if edge_sell > 5.0:
            return "ACCEPT_SELL"

        span = ask - bid
        w = min(span, max(obs.final_cap, span - self.config.MIN_REDUCTION))
        # Taker will be short at the midpoint -> push it up. Maker will be long
        # at the midpoint -> push it down.
        if obs.is_maker:
            nb = bid
        else:
            nb = ask - w
        nb = max(bid, min(nb, ask - w))
        return ("COUNTER", nb, nb + w)

    def use_transform(self, obs):
        return abs(obs.k_mine) <= 1
