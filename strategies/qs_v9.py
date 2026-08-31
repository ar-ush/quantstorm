# Name: Arush Gupta
# College: SVKM NMIMS Mukesh Patel School of Technology, Management and Engineering
# Roll Number: 70092300053

"""
qs_v9.py -- Divided Oracle: v9

One change from qs_v8: the value estimate no longer takes our own revealed sum
at full weight.

    v = SELF_WEIGHT * k_mine + opponent_estimate      (SELF_WEIGHT = 0.75)

WHY DISCOUNTING REAL INFORMATION IS CORRECT HERE
------------------------------------------------
v is not a forecast, it is the CENTRE OF A TWO-WAY PRICE. Those are different
objects. A forecast wants the minimum-MSE estimate of S; a quote centre also has
to survive being picked off, because whoever accepts chooses which side to take
and will only do so when it suits them. Centring on a noisy private view means
being run over on whichever side the error falls. Shading the centre toward
consensus -- here, toward the opponent's own quote -- is the standard
market-making response, and a self weight below 1 is exactly that.

There is a second, sharper reason specific to this game. v8's estimator is
v = k_mine + anchor, where anchor is the opponent's quote centre read as an
estimate of k_theirs. That is only right if their centre carries NO read on us.
If they model us at all, their centre is k_theirs + alpha * k_mine, so

    S ~= k_theirs + k_mine = (centre - alpha*k_mine) + k_mine
                           = centre + (1 - alpha) * k_mine

and the correct self weight is 1 - alpha. v8's implicit 1.0 assumes an opponent
blind to us; any opponent that reads us at all makes us double-count our own
hand. How violent that channel is was measured directly
(research/sweep_v9_estimator.py SWEEP C): feeding the opponent's later counters
into the anchor -- counters which are clamped inside OUR range and so carry our
own value back to us -- cost -20.80 SUM. Same mechanism, larger dose.

MECHANISM RULED OUT. The other candidate explanation was the clamp: _counter()
ends with nb = max(bid, min(nb, ask - w)), so a v far from their range pins our
counter to the boundary and destroys the centring v7 bought. If that were the
cause, the honest fix would be to narrow the counter until the centre is
reachable rather than to discount k_mine. Tested directly
(research/bracket_selfweight.py): clamp-aware narrowing cost -39.89 SUM. Giving
up width to buy centring is catastrophic -- consistent with v7's own numbers,
where the width fix was worth +9.98 and the centring fix only +1.58. Width
dominates. The clamp is not the mechanism; adverse selection is.

CHOOSING THE LEVEL -- AND WHY NOT THE OPTIMUM
---------------------------------------------
13-opponent pool, 8 seeds, n=250 (research/confirm_selfweight.py):

    self_weight   FULL SUM     REF-3   REPLICA-5   distort   adaptive
    1.00 (v8)       +97.12    +34.42       +5.40     +5.34      +7.02
    0.55           +105.24    +35.00      +12.88     +3.87      +6.26
    0.60           +104.70    +34.97      +12.43     +3.89      +6.32
    0.65           +102.54    +34.89      +10.90     +3.94      +6.21
    0.70           +102.44    +34.80      +10.42     +4.40      +6.22
    0.75           +102.32    +35.24       +9.01     +4.69      +6.72
    0.80           +101.41    +34.90       +8.36     +5.12      +6.73

Every setting from 0.55 to 0.80 beats 1.0 by +4.3 to +8.1 at t = 4 to 7, so the
DIRECTION is not in doubt. The LEVEL is, and the REF-3 column is why 0.55 was
rejected despite topping the table.

REF-3 is naive_ev + rational + adaptive_bidder -- the only three opponents in
the pool whose behaviour is not a guess of mine. It is FLAT across the entire
range (34.42 to 35.24). So essentially the whole +8 at 0.55 comes from
REPLICA-5: the five bots in test_opponents/ that I wrote from nothing but the
live leaderboard's opponent NAMES. Those replicas are hypotheses about the
archetypes actually beating us, not fiction -- they reproduce the right
qualitative pattern, being our hardest local matchups exactly as the real ones
are on the board -- but they were built from names alone, and they were built on
top of this bot's own logic, so they may share its blind spots by construction.
Buying a 45% discount on our own hand on that evidence alone is the qs_v5
mistake with better manners.

0.65 / 0.70 / 0.75 form a flat plateau (+5.42 / +5.33 / +5.21, indistinguishable
at SE ~1.1). Within a plateau the right move is the most robust point, not the
nominal maximum, and 0.75 has BOTH the best REF-3 of any setting tested
(+35.24, above v8's own +34.42) and the mildest quote_distorter cost (-0.65
against -1.47 at 0.55). Same aggregate, strictly better robustness. That is why
0.75 rather than a compromise between extremes.

POOL PROGRESSION (13 opponents, mean PnL/deal summed):
    qs_v6                        +74.04   (live: +88.77)
    qs_v7  counter width+centre  +86.76
    qs_v8  clean T6 + width thresh +98.60
    qs_v9  self_weight 0.75     +102.32   <- this file

REJECTED ON THE WAY HERE (all in research/, all logged in outputs/):
  - Shift compensation on the counter centre, and threshold relief under shift
    disadvantage (sweep_v9_shift.py): both monotonically negative, -0.20 to
    -3.13, and neither moved shift_power_camper much. The camper's edge does not
    come from forced-fill shift arithmetic against us.
  - Dropping the variance-inflating FORESIGHT rescale (sweep_v9_estimator.py
    SWEEP A): theoretically correct -- engine.apply_foresight's own docstring
    says the raw sample sum is the honest estimator and rescaling has ~12x the
    variance -- but worth only -0.14, i.e. nothing, because it can only bite in
    round 5 and only when we also hold FORESIGHT. Left v8's form alone rather
    than churn the code for an unmeasurable effect.
  - Reading the opponent's later counters as anchors: -20.80.
  - Opening wider than the round's floor (sweep_v7_followups.py SWEEP A):
    non-monotone noise at SE ~1.1.
  - SHADE: re-swept and CONFIRMED at 0.60 with a genuine interior optimum
    (0.35 -> 98.41, 0.45 -> 97.41, 0.60 -> 99.33, 0.75 -> 96.74, 0.90 -> 93.31).
    v1's value was right; no change.
"""

import random


POWER_VALUES = {
    "FORESIGHT":    {1: 0.55, 2: 0.35, 3: 0.65, 4: 1.15, 5: 1.55},
    "TRICK_ROOM":   {1: 1.14, 2: 0.00, 3: 0.00, 4: 0.60, 5: 0.52},
    "SUBSTITUTE":   {1: 1.46, 2: 1.15, 3: 0.95, 4: 0.75, 5: 1.00},
    "STEALTH_ROCK": {1: 1.51, 2: 0.75, 3: 0.75, 4: 0.75, 5: 0.00},
    "TRANSFORM":    {1: 1.58, 2: 1.24, 3: 1.31, 4: 0.00, 5: 0.00},
}

SHADE = 0.60
FLAT_THRESHOLD = 1
OPP_FLAT_THRESHOLD = 2.0
FORESIGHT_MAG = 16

# A quote centre is not a forecast: it must survive being picked off, so it is
# shaded toward the opponent's own price rather than sitting on our private view.
# Also corrects the double-count when their quote already embeds a read of us.
SELF_WEIGHT = 0.75

# Accept only when the edge on the table beats staying passive and quoting --
# the aggressor pays the half-spread, so the passive option is worth ~w/2.
ACCEPT_FLAT = 1.0
ACCEPT_WIDTH_COEF = 1.0
# SUBSTITUTE caps this round's loss at 2 ticks, so a marginal trade is cheaper
# to be wrong about while holding it.
SUBSTITUTE_RELIEF = 1.0


class Bot:
    name = "QS_v9"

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
        """Read the opponent's opening quote centre as an estimate of their hand.

        Their opening quote only: their later counters are clamped inside OUR
        range, so their centres carry our own value back to us and folding them
        in costs -20.80 SUM (research/sweep_v9_estimator.py).

        Anchor purification: FORESIGHT's sample cap of 16 fully covers their
        reveal in rounds 1-4 (4*round <= 16), so if THEY hold it their centre is
        contaminated by an exactly-known quantity -- our own k_mine, scaled by
        the fraction of our reveal they saw -- which subtracts straight out.
        """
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
        return float(SELF_WEIGHT * obs.k_mine + self._opponent_estimate(obs))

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

        # An over-budget vector is ZEROED by the engine, not rescaled, which
        # would cost the round's auction outright -- so clamp it ourselves.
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

    def _counter(self, obs, bid, ask, v):
        """Widest legal range, centred on our own value.

        Width: a counter may hold max(final_cap, span - 1) -- one tick of
        mandatory shrink only while still above the round's floor. Holding the
        maximum is free, since WIDTH_PREMIUM prices the OPENING quote only, and
        it is the opponent who must act on whatever range we leave behind.
        Centre: place v in the middle so both sides carry equal cushion and a
        forced midpoint fill lands on fair value.
        """
        span = ask - bid
        w = min(span, max(obs.final_cap, span - self.config.MIN_REDUCTION))
        nb = int(round(v)) - w // 2
        nb = max(bid, min(nb, ask - w))
        return ("COUNTER", nb, nb + w)

    def respond(self, obs, quote, turn):
        bid, ask = quote
        if turn == 2 and not obs.is_maker:
            self._update_anchor(obs, quote)

        v = self._value(obs)
        edge_buy = v - ask
        edge_sell = bid - v

        # ---- final turn: a counter IS the forced fill, so price all three ----
        # Only the T6 speaker can force and T6 is always the Taker, so the Maker
        # never forces and never pays the fee. No accept-threshold belongs here:
        # the threshold weighs "accept vs keep quoting", and at T6 there is no
        # keep-quoting option left to weigh.
        if turn == self.config.N_TURNS:
            my_shift = self._shift_mag(obs.powers_mine)
            their_shift = self._shift_mag(obs.powers_theirs)
            mid = (bid + ask) // 2
            val_force = ((mid + my_shift - their_shift) - v
                         - self.config.FORCED_FILL_FEE)
            if val_force >= edge_buy and val_force >= edge_sell:
                return ("COUNTER", ask, ask)
            return "ACCEPT_BUY" if edge_buy >= edge_sell else "ACCEPT_SELL"

        # ---- turns 2-5: accept only if the edge beats staying passive ----
        thresh = ACCEPT_FLAT + ACCEPT_WIDTH_COEF * (ask - bid) / 2.0
        if "SUBSTITUTE" in obs.powers_mine:
            thresh -= SUBSTITUTE_RELIEF

        if edge_buy > thresh and edge_buy >= edge_sell:
            return "ACCEPT_BUY"
        if edge_sell > thresh:
            return "ACCEPT_SELL"

        return self._counter(obs, bid, ask, v)

    def use_transform(self, obs):
        return abs(obs.k_mine) <= FLAT_THRESHOLD
