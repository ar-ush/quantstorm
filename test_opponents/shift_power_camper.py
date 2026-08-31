# Name: Test Fixture
# College: Test Fixture
# Roll Number: Test Fixture

"""shift_power_camper -- TEST FIXTURE ONLY, never a submission.

Replica of the live leaderboard's o06_shift_power_camper, which is qs_v6's
WORST matchup (+68.64 against a +88.77 average). Built from the name plus the
engine's forcing arithmetic, to give the local pool an opponent that exercises
the behaviour the real one apparently does.

Strategy: camp on the fill-shift powers. Bid hard on TRICK_ROOM (magnitude 3)
and STEALTH_ROCK (magnitude 2, persistent once won), then steer every round it
holds net shift into a FORCED MIDPOINT FILL, because fill_shift() pays the
shift to whoever is short and the forcer is always short under
MIDPOINT_SIDE_RULE="last_quoter_sells". Holding TRICK_ROOM makes forcing worth
+3 against a 2-tick fee, so forcing is profitable on the fee alone.

Only the T6 speaker can force, and T6 is always the Taker, so as Maker it
cannot force -- there it just quotes honestly at the floor and refuses to
accept anything short of a large edge, hoping the Taker forces into its shift.
"""

import random


class Bot:
    name = "ShiftCamper"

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
            if name == "TRICK_ROOM":
                want = 14
            elif name == "STEALTH_ROCK":
                want = 11
            elif name == "SUBSTITUTE":
                want = 5
            elif name == "FORESIGHT":
                want = 4
            else:
                want = 2
            amt = min(want, obs.te_mine)
            if amt > 0:
                out[name] = amt
        while sum(out.values()) > obs.te_mine:
            worst = min(out, key=lambda k: out[k])
            del out[worst]
            if not out:
                break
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
        my_shift = self._shift(obs.powers_mine)
        their_shift = self._shift(obs.powers_theirs)
        net = my_shift - their_shift

        edge_buy = v - ask
        edge_sell = bid - v
        final_turn = (turn == self.config.N_TURNS)

        # Camping: with net shift in hand, hold out for the forced fill rather
        # than take a small edge now.
        thresh = 3.5 if net > 0 else 1.0

        if final_turn:
            mid = (bid + ask) // 2
            val_force = (mid + net) - v - self.config.FORCED_FILL_FEE
            if val_force >= edge_buy and val_force >= edge_sell:
                return ("COUNTER", ask, ask)
            return "ACCEPT_BUY" if edge_buy >= edge_sell else "ACCEPT_SELL"

        if edge_buy > thresh and edge_buy >= edge_sell:
            return "ACCEPT_BUY"
        if edge_sell > thresh:
            return "ACCEPT_SELL"

        span = ask - bid
        w = min(span, max(obs.final_cap, span - self.config.MIN_REDUCTION))
        # Skew the range so the midpoint drifts toward the side the shift pays.
        nb = int(round(v)) - w // 2 - (1 if net > 0 else 0)
        nb = max(bid, min(nb, ask - w))
        return ("COUNTER", nb, nb + w)

    def use_transform(self, obs):
        return abs(obs.k_mine) <= 1
