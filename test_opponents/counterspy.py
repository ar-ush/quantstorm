# Name: Test Fixture
# College: Test Fixture
# Roll Number: Test Fixture

"""counterspy -- TEST FIXTURE ONLY, never a submission.

Replica of the live leaderboard's o04_counterspy (qs_v6: +83.93).

Strategy: read the opponent's price off every range they show, not just their
opening quote. A bot that centres its counters on its own value -- which is the
correct thing to do, and exactly what qs_v7 now does -- republishes that value
every time it speaks. This bot tracks the midpoint of each range the opponent
hands it and treats the latest as a direct read of their number, then folds
that into its own estimate of the score.

Two reasons this fixture matters more than its middling leaderboard rank:

1. It punishes informative counters. qs_v7's centred counters are worth ~+1.6
   SUM against the pool but they are also a broadcast, and this is the only
   opponent in the pool that listens.

2. It is the DOUBLE-COUNTING probe. Our own _opponent_estimate() reads their
   quote centre as an estimate of k_theirs and adds our own k_mine on top. That
   is only correct if their centre carries no read of US. This bot's centre
   deliberately does carry one, so against it our value estimate counts k_mine
   roughly twice. Nothing else in the pool tests that.
"""

import random


class Bot:
    name = "CounterSpy"

    def reset(self, seat, config, seed):
        self.config = config
        self.rng = random.Random(seed)
        self._their_mid = None       # latest read of the opponent's own number
        self._their_open = None

    def _value(self, obs):
        """Blend our own hand with whatever we have read off their ranges."""
        own = float(obs.k_mine)

        if obs.foresight:
            n_r = self.config.REVEAL_PER_ROUND * obs.round
            if len(obs.foresight) >= n_r:
                return own + float(sum(obs.foresight))
            return own + sum(obs.foresight) * (n_r / max(1, len(obs.foresight)))

        # Their opening centre estimates their own revealed sum.
        theirs = 0.0 if self._their_open is None else self._their_open

        # Their later counters are centred on their FULL value estimate, i.e.
        # their revealed sum plus their guess at ours -- so it is an estimate of
        # the score itself, not of their hand. Average the two readings.
        if self._their_mid is not None:
            return 0.5 * (own + theirs) + 0.5 * self._their_mid
        return own + theirs

    def bid(self, obs, offered):
        if not offered or obs.te_mine <= 0:
            return {}
        out = {}
        for name in offered:
            want = {"FORESIGHT": 9, "SUBSTITUTE": 9, "TRICK_ROOM": 6,
                    "STEALTH_ROCK": 5, "TRANSFORM": 6}.get(name, 3)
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
        mid = (bid + ask) / 2.0
        if turn == 2 and not obs.is_maker:
            self._their_open = mid
        else:
            # Every range they hand us after the open is a fresh read.
            self._their_mid = mid

        v = self._value(obs)
        edge_buy = v - ask
        edge_sell = bid - v

        if turn == self.config.N_TURNS:
            m = (bid + ask) // 2
            val_force = m - v - self.config.FORCED_FILL_FEE
            if val_force >= edge_buy and val_force >= edge_sell:
                return ("COUNTER", ask, ask)
            return "ACCEPT_BUY" if edge_buy >= edge_sell else "ACCEPT_SELL"

        if edge_buy > 1.0 and edge_buy >= edge_sell:
            return "ACCEPT_BUY"
        if edge_sell > 1.0:
            return "ACCEPT_SELL"

        span = ask - bid
        w = min(span, max(obs.final_cap, span - self.config.MIN_REDUCTION))
        nb = int(round(v)) - w // 2
        nb = max(bid, min(nb, ask - w))
        return ("COUNTER", nb, nb + w)

    def use_transform(self, obs):
        return abs(obs.k_mine) <= 1
