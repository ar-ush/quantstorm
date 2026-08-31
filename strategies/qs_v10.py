# Name: Arush Gupta
# College: SVKM NMIMS Mukesh Patel School of Technology, Management and Engineering
# Roll Number: 70092300053

"""
qs_v10.py -- Divided Oracle: v10

Same idea as qs_v9 -- do not take our own revealed sum at full weight when
centring a quote -- but the weight is DERIVED from an information bound instead
of grid-searched, and it is round-dependent as a result.

    v = w(round) * k_mine + opponent_estimate
    w(r) = 1 - READ_QUALITY * (r - 1) / r          READ_QUALITY = 0.5
         = 1.000, 0.750, 0.667, 0.625, 0.600  for r = 1..5

WHY FITTING THIS CONSTANT WAS THE WRONG METHOD
----------------------------------------------
qs_v9 set a flat SELF_WEIGHT = 0.75 by sweeping the 13-opponent pool. The
diagnostic that killed that approach is the REF-3 column in
research/confirm_selfweight.py: naive_ev + rational + adaptive_bidder are the
only three opponents whose behaviour is not my own guess, and their total is
FLAT across the whole swept range (34.42 at w=1.0 through 35.24 at w=0.75).
Nearly the entire apparent gain came from REPLICA-5 -- five bots in
test_opponents/ that I wrote myself from nothing but the leaderboard's opponent
names. Tuning a free scalar against my own fixtures is fitting to fiction, and
the board's own guidance is explicit that a bot tuned to beat exactly those ten
may do worse against a live field.

THE DERIVATION
--------------
The algebra is exact. If the opponent's quote centre embeds a read on us,

    centre  = k_theirs + alpha * k_mine
    S      ~= k_theirs + k_mine  =  centre + (1 - alpha) * k_mine

so the correct self weight is exactly 1 - alpha, and v8's implicit 1.0 is the
assumption that the opponent is blind to us. Any opponent that models us at all
makes us count our own hand twice. That channel is not hypothetical: feeding
their later counters into the anchor -- counters clamped inside OUR range, so
carrying our own value straight back to us -- cost -20.80 SUM
(research/sweep_v9_estimator.py). Same mechanism, larger dose.

alpha is then bounded by what they could POSSIBLY know. Their round-r opening
quote is published before they see anything of ours in round r, so it can only
reflect our quotes from rounds 1..r-1, which revealed our first 4(r-1) coins out
of the 4r now summed in k_mine. Hence

    alpha_r = READ_QUALITY * (r - 1) / r

and w_1 = 1.0 falls out as a hard consequence rather than a choice: before we
have ever spoken, no opponent can know anything about our hand, so there is
nothing to discount. That single forced value is what makes this a derivation
and not a reparameterisation.

READ_QUALITY is one bounded, interpretable quantity in [0, 1] -- how much of our
published information the opponent actually extracts -- rather than a free real
number. Measured on the pool (8 seeds, n=250, research/derive_not_fit.py), with
q = 0 identically equal to v8's w = 1.0:

    q      FULL SUM    REF-3   REPLICA-5   distort
    0.00     +97.12   +34.42       +5.40     +5.34
    0.50    +103.09   +35.45       +9.91     +4.15
    0.75    +102.46   +34.38      +11.71     +3.24
    1.00     +97.86   +32.29      +12.07     +1.98
    (v9 fitted flat 0.75: +102.32, REF-3 +35.24, REPLICA-5 +9.01)

A genuine interior optimum, bracketed on both sides. q = 0.5 also posts REF-3
+35.45, the best of EVERY setting tested in this session including v8's own
+34.42 -- so on the only opponents I have not invented, this is the strongest
configuration measured, which is the opposite of the overfitting signature that
condemned the fitted constant. Note q = 1.0 (assume they read us perfectly)
overcorrects badly: it tops REPLICA-5 but craters REF-3 and distort.

ALSO TESTED AND NOT ADOPTED -- honest record
--------------------------------------------
A derived SEAT ASYMMETRY for the accept threshold's flat term. Only the T6
speaker can force and T6 is always the Taker, so on a forced fill the Maker
COLLECTS FORCED_FILL_FEE and is long at a midpoint it set itself, while the
Taker pays it -- suggesting thresh_maker ~= w/2 + FEE*P(force) and
thresh_taker ~= w/2, i.e. a flat term for the Maker only. Measured: maker 1.0 /
taker 0.0 gave +101.61 against the flat +102.32, and maker 2.0 / taker 0.0 gave
+101.84. The inverted control (maker 0.0 / taker 1.0) was worse still at
+100.00, so the SIGN of the derivation is right, but the MAGNITUDE is not: the
passive option is worth P(cross)*w/2 + P(force)*FEE, and those are ALTERNATIVES
rather than additive terms, so the fee partly replaces the width term instead of
stacking on it. Kept the flat 1.0 for both seats. A derivation that does not
survive measurement is still just a hypothesis.

Also rejected: exact bookkeeping of our own published centre (subtract q times
the last centre we published from their anchor) collapsed to +50.38, because our
published centre already contains their anchor, so subtracting it deletes their
information too and the error compounds round over round.

POOL PROGRESSION (13 opponents, mean PnL/deal summed, 8 seeds):
    qs_v6                          +97.12-era baseline +74.04 @3 seeds; live +88.77
    qs_v7  counter width + centre  +86.76 @5 seeds
    qs_v8  clean T6 + width thresh +97.12
    qs_v9  self weight 0.75 FITTED +102.32
    qs_v10 self weight DERIVED    +103.09   <- this file

Everything else is qs_v8/v9 unchanged.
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

# How much of our published information the opponent actually extracts. Their
# round-r opening quote can only reflect rounds 1..r-1, which is what bounds the
# discount below and forces w(1) = 1.0 exactly.
READ_QUALITY = 0.5

# Accept only when the edge on the table beats staying passive and quoting --
# the aggressor pays the half-spread, so the passive option is worth ~w/2.
ACCEPT_FLAT = 1.0
ACCEPT_WIDTH_COEF = 1.0
# SUBSTITUTE caps this round's loss at 2 ticks, so a marginal trade is cheaper
# to be wrong about while holding it.
SUBSTITUTE_RELIEF = 1.0


class Bot:
    name = "QS_v10"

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

        Their OPENING quote only. Their later counters are clamped inside our own
        range, so their centres echo our value back at us; folding those in cost
        -20.80 SUM (research/sweep_v9_estimator.py).

        Anchor purification: FORESIGHT's sample cap of 16 fully covers their
        reveal in rounds 1-4 (4*round <= 16), so if THEY hold it their centre is
        contaminated by an exactly-known quantity -- our own k_mine, scaled by
        the fraction of our reveal they were shown -- which subtracts straight
        out.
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

    def _self_weight(self, obs):
        """1 - alpha, where alpha bounds what they can know of our hand.

        Their round-r opening quote precedes anything we say in round r, so it
        can only reflect our first 4(r-1) revealed coins out of the 4r in
        k_mine. w(1) = 1.0 is forced: before we have spoken there is nothing for
        them to have read, so there is nothing to discount.
        """
        r = obs.round
        return 1.0 - READ_QUALITY * (r - 1) / r

    def _value(self, obs):
        return float(self._self_weight(obs) * obs.k_mine
                     + self._opponent_estimate(obs))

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
        # Only the T6 speaker can force, and T6 is always the Taker, so the
        # Maker never forces and never pays the fee. No accept threshold belongs
        # here: it weighs "accept vs keep quoting", and at T6 there is no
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
