# Name: Test Fixture
# College: N/A
# Roll Number: N/A

"""
quote_distorter.py -- test-only opponent, NOT a submission candidate.

As Maker, deliberately skews its opening quote center away from its true
k_mine (a "baiting" distortion the rulebook says doesn't pay for the
distorter -- see rational.py's withdrawn-claim note). The point here isn't
to see if the distorter wins (it shouldn't); it's to check whether OUR
anchor-purification logic (qs_v*'s _update_anchor / _opponent_estimate),
which assumes honest centering, gets meaningfully damaged when that
assumption is violated. If our valuation degrades gracefully we're fine; if
it blows up (e.g. wild overcorrection), that's a real v4 fix.
"""

import random


BIAS = 3  # ticks of deliberate distortion, away from true k_mine


class Bot:
    name = "QuoteDistorter"

    def reset(self, seat, config, seed):
        self.seat = seat
        self.config = config
        self.rng = random.Random(seed)
        self._anchor = {}

    def _get_anchor(self, obs, quote):
        r = obs.round
        if r not in self._anchor:
            if not obs.is_maker and quote is not None:
                self._anchor[r] = (quote[0] + quote[1]) / 2
            else:
                self._anchor[r] = 0.0
        return self._anchor[r]

    def _value(self, obs, quote=None):
        if obs.is_maker or quote is None:
            return float(obs.k_mine + sum(obs.foresight))
        anchor = self._get_anchor(obs, quote)
        if obs.foresight:
            anchor = 0.5 * anchor + 0.5 * sum(obs.foresight)
        return float(anchor + obs.k_mine)

    def bid(self, obs, offered):
        return {}

    def quote(self, obs):
        true_v = obs.k_mine + sum(obs.foresight)
        # Alternate bias direction by round so it isn't a trivially-learnable
        # constant offset.
        sign = 1 if obs.round % 2 == 0 else -1
        v = round(true_v) + sign * BIAS
        cap = obs.final_cap
        lo = v - cap // 2
        return (lo, lo + cap)

    def respond(self, obs, quote, turn):
        bid, ask = quote
        v = self._value(obs, quote)
        if v > ask:
            return "ACCEPT_BUY"
        if v < bid:
            return "ACCEPT_SELL"
        w = max(0, (ask - bid) - self.config.MIN_REDUCTION)
        center = max(bid, min(round(v), ask - w))
        return ("COUNTER", center, center + w)

    def use_transform(self, obs):
        return abs(obs.k_mine) <= 1
