# Name: Arush Gupta
# College: SVKM NMIMS Mukesh Patel School of Technology, Management and Engineering
# Roll Number: 70092300053

"""
qs_v8.py -- Divided Oracle: v8

v7 fixed how we COUNTER. v8 fixes when we ACCEPT, and cleans up the final turn.

CHANGE 1 -- THE FINAL TURN BELONGS TO THE THREE-WAY MAX.
Only the T6 speaker can trigger a forced fill, and the turn order (T1 maker
quote, then T2/T4/T6 taker, T3/T5 maker) means T6 is ALWAYS the Taker. So the
Maker can never be the forcer and never pays FORCED_FILL_FEE; if a round goes
to a forced fill the Maker collects the fee and is long at the midpoint of the
range it set itself at T5.

At T6 a counter IS the forced fill, so there are exactly three outcomes and
each has a computable tick value:

    val_buy   = v - ask
    val_sell  = bid - v
    val_force = (mid + my_shift - their_shift) - v - FORCED_FILL_FEE

v7 instead ran an accept-threshold test first and only then a heuristic
`force_gain > 0 and edge_sell >= edge_buy`, which could not force when
edge_buy > edge_sell. That misses a real case: with v just above the midpoint
both accepts are bad (edge_buy = v - ask < 0) while forcing is short at
mid + shift and is positive whenever we hold shift powers and they do not.
v8 lets T6 be decided by an unconditional max over the three values, with no
threshold in the way -- the threshold answers "accept now or keep quoting?",
and at T6 there is no keep-quoting option for it to weigh.

Worth +5.23 SUM on the 13-opponent pool, improving EVERY opponent in it.

CHANGE 2 -- THE ACCEPT THRESHOLD SCALES WITH THE WIDTH.
v4 solved a flat minimum edge of 1.0 and v7 inherited it. But re-sweeping it
found it improving monotonically out to 4.0 and beyond, in both a flat and a
width-scaled parameterisation, which is the signature of a wrongly shaped
parameter rather than a mistuned one.

The mechanism: whoever ACCEPTS pays the half-spread. The aggressor hands w/2 to
the quoter, so declining a marginal trade and continuing to quote is worth
about w/2 -- and since a counter can always be made at turns 2..5, the option
to stay passive is nearly free. Concretely, if the opponent quotes honestly at
their own revealed sum k_theirs with width w and has no read on us:

    accept BUY at their ask  ->  edge = v - ask = k_mine - w/2
    counter instead          ->  they take our bid exactly when their own edge
                                 is positive, leaving us long at v - w/2, i.e.
                                 we make w/2

so countering wins whenever w/2 > k_mine - w/2, i.e. whenever k_mine < w. The
indifference point is an edge of w/2, which is a function of the CURRENT WIDTH,
not a constant -- ~2 in round 1 (floor 4) and ~1 in round 5 (floor 2). A flat
threshold has to average that, which is why no flat value ever turned over.

    thresh = ACCEPT_FLAT + ACCEPT_WIDTH_COEF * (ask - bid) / 2

Measured on the 13-opponent pool (3 seeds, n=250, SE ~1.1 on the SUM), the
width-scaled family DOMINATES the flat family at matched robustness: at the
setting where quote_distorter scores the same +5.16, width-scaled returns SUM
99.33 against flat's 98.30.

WHY NOT PUSH IT HIGHER. The threshold never stops paying on this pool, but
every increase also leans harder on our own value estimate, and the one
opponent that poisons that estimate (quote_distorter, whose Maker centre is
deliberately biased) degrades monotonically the whole way: +6.33 at v7's
setting down to +3.90 at flat 4.0. That is the qs_v5 trap in a new costume --
an aggregate gain driven by a pool that may not contain the archetype it hurts.
Two things argue for taking a fair amount of it anyway:

  - The live per-opponent breakdown showed no distortion problem. Our weakest
    live matchups were all forcing/width types (o06_shift_power_camper +68.64,
    o09_min_counter_squeeze +68.93, o08_forced_fill_engineer +76.27), and
    o07_obligation_harvester -- the one whose name suggests quote games -- was
    among our BEST at +91.23. Every one of those weak archetypes gets better as
    the threshold rises.
  - RULEBOOK.md's own analysis is that an honestly centred Maker breaks even at
    every width and that distortion provably does not pay, so a well-built
    hidden bot has little reason to distort in the first place.

Settled at ACCEPT_FLAT=1.0, coef=1.0: SUM 99.33 (+6.35 over change 1 alone,
+24.03 over qs_v6), with quote_distorter still comfortably profitable at +5.16.
Not maximal, deliberately -- the last 1.1 SUM costs another 1.3 of distortion
robustness and buys nothing on the archetypes that actually beat us.

POOL PROGRESSION (13 opponents, seeds 3/21/77, n=250 mirrored):
    qs_v6                       +75.30
    qs_v7  counter width+centre +87.75
    + clean final turn          +92.98
    + width-scaled threshold    +99.33   <- this file

Everything else is v7 unchanged.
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

# Accept only when the edge on the table beats staying passive and quoting.
# See CHANGE 2: the passive option is worth about half the current width.
ACCEPT_FLAT = 1.0
ACCEPT_WIDTH_COEF = 1.0
# SUBSTITUTE caps this round's loss at 2 ticks, so a marginal trade is cheaper
# to be wrong about while holding it.
SUBSTITUTE_RELIEF = 1.0


class Bot:
    name = "QS_v8"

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

    def _counter(self, obs, bid, ask, v):
        """Widest legal range, centred on our own value.

        Width: a counter may hold max(final_cap, span - 1) -- one tick of
        mandatory shrink only while still above the round's floor. Holding the
        maximum is free, since WIDTH_PREMIUM prices the opening quote only, and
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
