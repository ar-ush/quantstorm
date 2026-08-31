# Name: Arush Gupta
# College: SVKM NMIMS Mukesh Patel School of Technology, Management and Engineering
# Roll Number: 70092300053

"""
qs_v11.py -- Divided Oracle: v11.  First version built for the PATCHED engine.

The patch that changed everything: the OPENING quote now has a floor
(`final_cap <= ask - bid <= spread_cap`), and `_sanitise_response` already
capped a counter's shrink at that same floor. Put together, a Maker that opens
AT the floor makes `max_width == floor`, so the only legal counter is the exact
same market. The round becomes take-it-or-leave-it and NO counter can move the
price for the whole round.

Three changes over qs_v10, each derived before it was measured.

=====================================================================
1. THE MAKER'S QUOTE IS SKEWED DOWN BY HALF THE FLOOR (ask at fair)
=====================================================================
A floor-width opening cannot be countered, so exactly three things can happen,
and the rules fix our side in each:

    they ACCEPT_BUY  at our ask   ->  we are SHORT at mu + f/2
    they ACCEPT_SELL at our bid   ->  we are LONG  at mu - f/2
    nobody accepts by T6          ->  we are LONG  at mu, and COLLECT the fee

The third line is forced: MIDPOINT_SIDE_RULE = "last_quoter_sells", only the T6
speaker can force, and T6 is always the Taker -- so the forcer is the last
quoter, hence short, hence the Maker is long and is PAID FORCED_FILL_FEE. Two of
three branches leave the Maker long, and at floor width those three
probabilities sum to one because there is no fourth option. Hence

    dEV/dmu = p_buy - p_sell - p_force = 2*p_buy - 1

so the optimum is exactly p_buy = 1/2, i.e. mu + f/2 + theta = median(u), i.e.

    mu = v - f/2 - theta        theta = the Taker's accept threshold

theta = 0 -- a Taker that always takes the better side -- gives the landmark
mu = v - f/2: PUT THE ASK AT FAIR VALUE, the whole spread on the buy side. Any
Taker with theta > 0 leaves the middle band |u - mu| < f/2 + theta in the FORCE
branch, where we are long AND paid, which pushes p_buy well below 1/2 and makes
the skew worth more still.

Measured on the 14-opponent pool (8 seeds, n=250, research/derive_skew.py),
skew = -rho * floor so it carries no per-round constants:

    rho     SUM14    REF-3   REPLICA-5   rattaker
    0.000  + 96.87  +26.22     +10.40     +6.12    (= qs_v10)
    0.250  +102.16  +28.21     +11.40     +5.55
    0.375  +106.31  +30.11     +12.02     +4.65
    0.500  +107.33  +30.81     +11.69     +4.12    <- derived landmark
    0.625  +107.84  +30.95     +11.12     +4.67
    0.750  +106.84  +30.36     +11.29     +3.37

An interior optimum sitting ON the derived value, and REF-3 +26.22 -> +30.81 is
the largest gain on the three opponents I did not invent in the whole project.
The round profile matches -f/2 rather than a flat constant: a flat -2 restricted
to rounds 1-2 (floor 4, where -2 IS -f/2) keeps +99.75 of +101.83, while
restricted to round 5 (floor 2, where the rule wants -1) it gives +89.99, i.e.
nothing.

rho was chosen MINIMAX, not fitted. theta belongs to the opponent, and the
pool's mix of thresholds is not the tournament's, so the downside was priced
against the worst archetype: test_opponents/rational_taker.py never counters
when the range cannot be moved and never forces unless forcing strictly wins,
which is theta = 0. It costs +6.12 -> +4.12 -- still clearly positive -- and
rho above 0.5 buys nothing on REF-3 while costing more there. Pushing the skew
far past the landmark is a trap the diagnostic caught: at a flat -5 the pool SUM
still climbs to +107.44 but REF-3 COLLAPSES to +19.11 while REPLICA-5 explodes
to +38.26, which is the pure overfitting signature.

=====================================================================
2. PARITY-ALIGNED OPENING BID (free, exact, and strictly derived)
=====================================================================
S is a sum of 40 fair +/-1 coins, so S is ALWAYS EVEN. A window of w+1
consecutive integers holds floor(w/2)+1 even values when `lo` is EVEN and only
ceil(w/2) when it is odd -- so at even w an even `lo` reaches one more
attainable value at the same width and the same premium. The obligation charges
p_w = straddle_prob(r, w), which is computed for lo = k_mine - w//2, and that is
even only when w % 4 == 0. Exact consequences (research/derive_parity.py):

    r1, r2  floor 4   an ODD lo costs  -0.3753 / -0.3952
    r3, r4  floor 3   parity irrelevant (odd width)
    r5      floor 2   an EVEN lo GAINS +0.4805

so aligning `lo` to even is free in rounds 3-4, avoids a loss in rounds 1-2 and
collects a bonus in round 5. Measured on top of the skew: +107.33 -> +110.24
SUM14, REF-3 +30.81 -> +31.28, and rattaker +4.12 -> +5.74 -- better on the
pool, better on the un-invented three, AND better against the worst-case
archetype. A genuine Pareto improvement.

The same script also proves the opening WIDTH question, which qs_v10 answered by
inheritance rather than on purpose: lam*(q_w - p_w) - 0.22*(w - floor) is
maximised at w = floor in every round, with AND without FORESIGHT (the leak
raises the floor's edge to +0.06/+0.17/+0.25/+0.55/+1.35 by round and makes
wider quotes worse still). research/measure_open_width.py confirms it from the
other side: the flat control is monotone AWAY from the floor (+90.76, +85.60,
+84.94, +85.85, +80.64, +73.56) and no derived w* = C*sigma rule beats it.

=====================================================================
3. NEVER OUTBID AN OPPONENT WHO CANNOT BID (strict dominance)
=====================================================================
`obs.te_theirs` is visible and qs_v10 ignored it completely. The opponent cannot
bid more than te_theirs, and equal non-zero bids go to a coin flip that the
winner still pays for, so a bid of te_theirs + 1 wins outright. Therefore

    bid = min(value_bid, te_theirs + 1)

has the SAME win probability as any larger bid at a strictly lower price, and if
te_theirs == 0 a bid of 1 wins for nothing (two zero bids award the power to
nobody, so 1 beats 0). qs_v10 would cheerfully pay 11 TE into an opponent with
none. This needs no tuning and cannot be wrong; TE saved is banked at
TE_SALVAGE = 0.08/point on top.

=====================================================================
MEASURED AND NOT ADOPTED -- honest record
=====================================================================
Pricing the T6 force at the range we will actually leave behind. v10 prices a
force at the CURRENT midpoint, then returns ("COUNTER", ask, ask), which the
sanitiser rewrites to floor width pinned at the top -- so the fill really lands
at ask - floor//2, and since the forcer is short that top pin is the best
available price. v10 therefore gets the right FILL by accident but the wrong
DECISION, under-forcing because it prices the fill too low. Correcting it is
strictly right arithmetic and measured -0.17 SUM14 / -0.03 REF-3, i.e. nothing:
the decision boundary is almost never binding. Left out to keep this version a
clean three-change delta, and recorded rather than quietly kept.

POOL PROGRESSION -- 14 opponents, 8 seeds, n=250, PATCHED engine.
(Old-engine numbers in qs_v10's docstring are NOT comparable: both the engine
and the pool changed.)

    qs_v10                          + 96.87   REF-3 +26.22   rattaker +6.12
    + Maker skew rho=0.5            +107.33   REF-3 +30.81   rattaker +4.12
    + parity-aligned lo             +110.24   REF-3 +31.28   rattaker +5.74
    + te_theirs dominance cap       <- this file

Everything else is qs_v10 unchanged.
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
# discount below and forces w(1) = 1.0 exactly.  (qs_v10, unchanged.)
READ_QUALITY = 0.5

# Fraction of the floor width by which the Maker's quote is skewed down.
# 0.5 puts the ASK exactly at fair value -- the p_buy = 1/2 landmark.
MAKER_SKEW = 0.5

ACCEPT_FLAT = 1.0
ACCEPT_WIDTH_COEF = 1.0
SUBSTITUTE_RELIEF = 1.0


class Bot:
    name = "QS_v11"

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
        -20.80 SUM on the old engine (research/sweep_v9_estimator.py).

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

        # They cannot bid above te_theirs, and a tie is a coin flip the winner
        # still pays for, so te_theirs + 1 wins outright. Anything above that is
        # the same win probability at a higher price -- strictly dominated.
        # te_theirs == 0 means they cannot contest at all and 1 TE takes it.
        cap = obs.te_theirs + 1

        out = {}
        for name in offered:
            v = self._transform_value(obs) if name == "TRANSFORM" else self._power_value(obs, name)
            if v <= 0:
                continue
            fair_te = v / self.config.TE_SALVAGE
            amt = min(int(fair_te * SHADE), cap, obs.te_mine)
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
        """Floor width, ask at fair value, bid aligned to an even tick.

        Width: lam*(q_w - p_w) - WIDTH_PREMIUM*(w - floor) is maximised at the
        floor in every round with or without FORESIGHT, and the floor is also
        what locks the Taker out of re-pricing the round at all.
        Centre: skewed down by half the floor, so the ask sits at fair value --
        two of the three reachable branches leave the Maker long.
        Alignment: S is always even, so an even bid reaches one more attainable
        value at even widths and the obligation is charged as if we had.
        """
        w = obs.final_cap
        v = self._value(obs) - MAKER_SKEW * w
        lo = 2 * int(round((v - w / 2.0) / 2.0))
        return (lo, lo + w)

    def _counter(self, obs, bid, ask, v):
        """Widest legal range, centred on our own value.

        Width: a counter may hold max(final_cap, span - 1) -- one tick of
        mandatory shrink only while still above the round's floor. Holding the
        maximum is free, since WIDTH_PREMIUM prices the OPENING quote only.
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
