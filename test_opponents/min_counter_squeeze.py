# Name: Test Fixture
# College: Test Fixture
# Roll Number: Test Fixture

"""min_counter_squeeze -- TEST FIXTURE ONLY, never a submission.

Replica of the live leaderboard's o09_min_counter_squeeze (qs_v6 scored
+68.93 there, second-worst of the ten).

Strategy: never accept early; instead counter every single turn with the
MINIMUM legal width and the range pinned as far toward its own value as the
nesting rule allows. Because a counter may only shrink and must stay inside
the previous range, repeatedly taking the minimum width ratchets the range
down onto its own price, so by the final turn the opponent is choosing between
two prices that are both this bot's number. It squeezes rather than trades.

This is the natural predator of a bot that voluntarily narrows: every tick of
width the opponent gives up is a tick this bot keeps. It is precisely the
opponent qs_v7's "hold the maximum legal width" fix is meant to blunt, so it
belongs in the pool that fix is judged on.
"""

import random


class Bot:
    name = "MinSqueeze"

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
            want = {"FORESIGHT": 8, "SUBSTITUTE": 7, "TRICK_ROOM": 5,
                    "STEALTH_ROCK": 4, "TRANSFORM": 5}.get(name, 3)
            amt = min(want, obs.te_mine)
            if amt > 0:
                out[name] = amt
        while sum(out.values()) > obs.te_mine and out:
            del out[min(out, key=lambda k: out[k])]
        return out

    def quote(self, obs):
        # Open as tight as legal: less room for the opponent to retreat through.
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

        # Only a very large edge is worth paying the spread for.
        if edge_buy > 4.0 and edge_buy >= edge_sell:
            return "ACCEPT_BUY"
        if edge_sell > 4.0:
            return "ACCEPT_SELL"

        # Squeeze: minimum legal width, pinned onto our own value.
        span = ask - bid
        w = max(0, span - self.config.MIN_REDUCTION)
        nb = int(round(v)) - w // 2
        nb = max(bid, min(nb, ask - w))
        return ("COUNTER", nb, nb + w)

    def use_transform(self, obs):
        return abs(obs.k_mine) <= 1
