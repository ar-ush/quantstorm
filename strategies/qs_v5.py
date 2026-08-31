# Name: Arush Gupta
# College: SVKM NMIMS Mukesh Patel School of Technology, Management and Engineering
# Roll Number: 70092300053

"""
qs_v5.py -- Divided Oracle: v5

qs_v4's borrowed POWER_VALUES table (from adaptive_bidder.py) was measured
against THAT bot's policy, not ours -- and RULEBOOK.md's own POWERS table
notes value is state/policy-dependent. Built a proper grant-ablation Monte
Carlo harness (research/derive_power_values.py, methodology described in
adaptive_bidder.py's own docstring: grant a power to one seat for a nominal
1 TE, both seats otherwise identical, mirrored self-play nets to exactly 0.0
so any residual conditional on the power being drawn IS the per-win value)
and re-measured every power/round cell against qs_v4's actual policy, at
n=12000 mirrored deals/cell with proper standard errors (a first pass with no
error bars produced numbers that looked meaningful but weren't -- see
research/debug_transform.py, three very different use_transform policies
scored within 1-2 SE of each other and of zero). Full numbers, SEs and
significance in scorecard.md and outputs/derived_power_values_v2.txt.

Confirmed findings (>=2 SE from both zero and the old table, several >5 SE):
  - TRICK_ROOM is worthless under our policy in every round (all |t|<1 vs
    zero; old table's 1.14/0.6/0.52 are 3.3-3.4 SE too high). Its value is
    entirely conditional on a forced fill happening AND us holding it then --
    qs_v4's BASE_THRESH=1.0 trade filter (added in v4 specifically to avoid
    marginal trades) means we resolve most rounds via acceptance, so the
    shift bonus rarely materializes. Slashed to a token 0.15 (round 1 only;
    all others to 0).
  - STEALTH_ROCK is *also* worthless under our policy (all 4 eligible rounds
    show 2.3-7.0 SE below the old table's 0.75-1.51, converging to ~0). Same
    root cause -- it is a forced-fill-conditional power and we rarely force.
    Slashed to 0 across the board.
  - FORESIGHT is real (all rounds positive-signed, 4/5 rounds significant)
    but meaningfully overvalued for rounds 2-5 (measured 30-45% below the old
    table, 3-8 SE). Table replaced with measured values, rounded up slightly
    for bidding safety margin.
  - SUBSTITUTE does NOT decay through the deal the way the old table assumed
    -- it protects any settlement regardless of how the round resolves, so
    unlike the two forcing-dependent powers above it doesn't need a forced
    fill to pay off. Round 5 measured significantly HIGHER than old (1.01 vs
    0.29, t=3.9); round 4 directionally higher but short of significance
    (kept as a smoothed compromise). Rounds 1-3 statistically indistinguishable
    from old, kept as-is.
  - TRANSFORM's "fire when flat" theory is not supported: round 2 measured
    significantly NEGATIVE (t=-3.0 vs zero) under the current use_transform
    policy, and a direct A/B/C test (research/debug_transform.py: always
    decline vs current flat-threshold vs always fire) found "always decline"
    clearly beat both alternatives. use_transform now always declines.
    Denial bidding (protecting a hand we know is decisive from being stolen
    by a flat-triggered opponent) is kept -- that's a different, still-valid
    argument independent of whether firing helps us -- but rebuilt on a
    direct decisiveness scale instead of a "base_swap value" that measurement
    no longer supports.
"""

import random


POWER_VALUES = {
    "FORESIGHT":    {1: 0.55, 2: 0.35, 3: 0.65, 4: 1.15, 5: 1.55},
    "TRICK_ROOM":   {1: 0.15, 2: 0.00, 3: 0.00, 4: 0.00, 5: 0.00},
    "SUBSTITUTE":   {1: 1.46, 2: 1.15, 3: 0.95, 4: 0.75, 5: 1.00},
    "STEALTH_ROCK": {1: 0.00, 2: 0.00, 3: 0.00, 4: 0.00},
}

SHADE = 0.60
BASE_THRESH = 1.0
FLAT_THRESHOLD = 1
FORESIGHT_MAG = 16
TRANSFORM_DENIAL_SCALE = 0.18   # ticks per unit of decisiveness^2/8, see _transform_value


class Bot:
    name = "QS_v5"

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
        return POWER_VALUES.get(name, {}).get(obs.round, 0.0)

    def _transform_value(self, obs):
        """Pure denial: protect a hand we know is decisive. We no longer bid
        to acquire+fire on a flat hand -- measurement showed that firing
        policy doesn't pay under our own subsequent play (see docstring)."""
        k = obs.k_mine
        if abs(k) <= FLAT_THRESHOLD:
            return 0.0
        decisiveness = min(abs(k) / 8.0, 3.0)
        return TRANSFORM_DENIAL_SCALE * decisiveness * decisiveness

    def bid(self, obs, offered):
        if not offered or obs.te_mine <= 0:
            return {}

        out = {}
        for name in offered:
            v = self._transform_value(obs) if name == "TRANSFORM" else self._power_value(obs, name)
            if v <= 0:
                continue
            fair_te = v / self.config.TE_SALVAGE
            amt = max(0, min(int(fair_te * SHADE), obs.te_mine))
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
        thresh = BASE_THRESH + (-1.0 if "SUBSTITUTE" in obs.powers_mine else 0.0)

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
        return False
