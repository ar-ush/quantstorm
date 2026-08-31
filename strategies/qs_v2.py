# Name: Arush Gupta
# College: SVKM NMIMS Mukesh Patel School of Technology, Management and Engineering
# Roll Number: 70092300053

"""
qs_v2.py -- Divided Oracle: v2

Everything from qs_v1.py, plus one new lever (see claude-context.md S3 for
the measured result): TE-relative shade. A first-price bid should not use a
fixed shade fraction regardless of budget state -- if we are already ahead of
the opponent on remaining TE this deal, unspent-TE salvage (0.08/point) is
already working for us, so it is cheaper (in opportunity-cost terms) to press
the advantage and contest powers harder; if we are behind on TE, preserving
what is left and leaning on salvage-of-the-gap is relatively more valuable
than winning a marginal auction. The adjustment is a small, bounded multiplier
on SHADE driven by (te_mine - te_theirs), not a new valuation model.
"""

import random


POWER_VALUES = {
    "FORESIGHT":    {1: 0.76, 2: 1.16, 3: 1.48, 4: 1.97, 5: 2.02},
    "TRICK_ROOM":   {1: 1.14, 2: 0.00, 3: 0.00, 4: 0.60, 5: 0.52},
    "SUBSTITUTE":   {1: 1.46, 2: 1.15, 3: 0.95, 4: 0.57, 5: 0.29},
    "STEALTH_ROCK": {1: 1.51, 2: 0.75, 3: 0.75, 4: 0.75, 5: 0.00},
    "TRANSFORM":    {1: 1.58, 2: 1.24, 3: 1.31, 4: 0.00, 5: 0.00},
}

BASE_SHADE = 0.60
SHADE_TE_SENSITIVITY = 0.20   # max +/-20% swing on shade from TE imbalance
FLAT_THRESHOLD = 1
OPP_FLAT_THRESHOLD = 2.0
FORESIGHT_MAG = 16


class Bot:
    name = "QS_v2"

    def reset(self, seat, config, seed):
        self.seat = seat
        self.config = config
        self.rng = random.Random(seed)
        self._opp_anchor = {}

    # ---------- shared valuation ----------

    def _shift_mag(self, powers_set):
        total = 0
        for name in ("TRICK_ROOM", "STEALTH_ROCK"):
            if name in powers_set and name in self.config.POWERS:
                total += int(self.config.POWERS[name]["magnitude"])
        return total

    def _update_anchor(self, obs, quote):
        r = obs.round
        if r in self._opp_anchor:
            return
        bid, ask = quote
        raw = (bid + ask) / 2.0
        n_r = self.config.REVEAL_PER_ROUND * r
        if "FORESIGHT" in obs.powers_theirs and n_r > 0:
            frac = min(FORESIGHT_MAG, n_r) / n_r
            raw -= obs.k_mine * frac
        self._opp_anchor[r] = raw

    def _opponent_estimate(self, obs):
        base = None
        if self._opp_anchor:
            base = self._opp_anchor[max(self._opp_anchor)]

        if obs.foresight:
            n_r = self.config.REVEAL_PER_ROUND * obs.round
            n_sample = len(obs.foresight)
            if n_sample > 0:
                if n_sample >= n_r:
                    base = float(sum(obs.foresight))
                else:
                    scaled = sum(obs.foresight) * (n_r / n_sample)
                    base = scaled if base is None else 0.5 * base + 0.5 * scaled

        return 0.0 if base is None else base

    def _value(self, obs):
        return float(obs.k_mine + self._opponent_estimate(obs))

    # ---------- auction ----------

    def _power_value(self, obs, name):
        return POWER_VALUES.get(name, {}).get(obs.round, 0.5)

    def _transform_value(self, obs):
        k = obs.k_mine
        base_swap = self._power_value(obs, "TRANSFORM")
        if abs(k) <= FLAT_THRESHOLD:
            return base_swap

        decisiveness = min(abs(k) / 8.0, 3.0)
        denial = base_swap * decisiveness

        opp_est = self._opp_anchor.get(max(self._opp_anchor)) if self._opp_anchor else None
        if opp_est is not None and abs(opp_est) <= OPP_FLAT_THRESHOLD:
            denial = max(denial, base_swap * 1.5)
        return denial

    def _effective_shade(self, obs):
        budget = self.config.TE_BUDGET
        imbalance = (obs.te_mine - obs.te_theirs) / budget  # in [-1, 1]
        factor = 1.0 + SHADE_TE_SENSITIVITY * max(-1.0, min(1.0, imbalance))
        return max(0.35, min(0.85, BASE_SHADE * factor))

    def bid(self, obs, offered):
        if not offered or obs.te_mine <= 0:
            return {}

        shade = self._effective_shade(obs)
        out = {}
        for name in offered:
            v = self._transform_value(obs) if name == "TRANSFORM" else self._power_value(obs, name)
            if v <= 0:
                continue
            fair_te = v / self.config.TE_SALVAGE
            amt = max(0, min(int(fair_te * shade), obs.te_mine))
            if amt > 0:
                out[name] = amt

        total = sum(out.values())
        if total > obs.te_mine:
            scale = obs.te_mine / total
            out = {k: v for k, v in ((k, int(v * scale)) for k, v in out.items()) if v > 0}

        return out

    # ---------- negotiation ----------

    def quote(self, obs):
        v = round(self._value(obs))
        cap = obs.final_cap
        lo = v - cap // 2
        return (lo, lo + cap)

    def respond(self, obs, quote, turn):
        bid, ask = quote
        if turn == 2 and not obs.is_maker:
            self._update_anchor(obs, quote)

        v = self._value(obs)
        thresh = -1.0 if "SUBSTITUTE" in obs.powers_mine else 0.0

        edge_buy = v - ask
        edge_sell = bid - v

        final_turn = (turn == self.config.N_TURNS)

        if edge_buy > thresh and edge_buy >= edge_sell:
            return "ACCEPT_BUY"
        if edge_sell > thresh:
            return "ACCEPT_SELL"

        if not final_turn:
            w = max(0, (ask - bid) - self.config.MIN_REDUCTION)
            center = max(bid, min(round(v), ask - w))
            return ("COUNTER", center, center + w)

        my_shift = self._shift_mag(obs.powers_mine)
        their_shift = self._shift_mag(obs.powers_theirs)
        half_width = (ask - bid) / 2.0
        force_gain = half_width + (my_shift - their_shift) - self.config.FORCED_FILL_FEE

        if force_gain > 0 and edge_sell >= edge_buy:
            return ("COUNTER", ask, ask)

        return "ACCEPT_BUY" if edge_buy >= edge_sell else "ACCEPT_SELL"

    def use_transform(self, obs):
        return abs(obs.k_mine) <= FLAT_THRESHOLD
