# Name: Arush Gupta
# College: SVKM NMIMS Mukesh Patel School of Technology, Management and Engineering
# Roll Number: 70092300053

"""
qs_v13.py -- Divided Oracle: v13.  qs_v12 + a derived TRANSFORM row.

qs_v7 through qs_v11 all worked on the negotiation. But game_config.py's own
measurements put the AUCTION axis at +77.3 ticks/match against +24.6 for reading
and +31.6 for width -- it is the biggest axis in the game, and every version so
far inherited a hand-written POWER_VALUES table containing entries that cannot
possibly be right. v12 replaces the table with values DERIVED from measured game
statistics, and adds the budget discipline those values turn out to require.

=====================================================================
1. THE INHERITED TABLE WAS WRONG, AND ONE ENTRY WAS A PURE GIVEAWAY
=====================================================================
`fill_shift` pays a holder's magnitude to whichever side that holder is on, so
TRICK_ROOM is worth 3 * P(forced fill this round) in EVERY round. The inherited
table had TRICK_ROOM = 0.00 in rounds 2 and 3, which would require forced fills
to be impossible there. Measured across the whole pool
(research/measure_power_conditional.py, 15 opponents x 5 seeds x 400 mirrored
deals = 30000 contracts per round):

    round            1       2       3       4       5
    P(forced fill)  .5112   .4291   .2226   .2273   .1780
    P(we hold TR)   .1383   .0000   .0000   .1531   .1687

Half of all round-1 contracts are forced fills, and we held TRICK_ROOM exactly
NEVER in rounds 2 and 3 -- because we bid zero, so the opponent took it free
while the field paid ~10 TE for it (starter_bot.py publishes ~1.37 ticks/win, so
the whole field's bid is predictable).

That P(force) profile is also an independent confirmation of qs_v11's Maker skew.
The skew is paid out of the FORCE branch, and its measured gain concentrated
almost entirely in rounds 1-2 -- exactly where P(force) is 0.51 and 0.43 rather
than 0.18-0.23. Two unrelated measurements, same mechanism.

Rather than sweep the table -- which would fit it to this pool -- each value is
computed from the primitive it is a function of:

    TRICK_ROOM(r)   = 3 * P(force in r)
    STEALTH_ROCK(r) = 2 * sum_{r' >= r} P(force in r')   (persistent; and not
                      eligible in round 5, nothing left to act on)
    SUBSTITUTE(r)   = E[(-raw_r - 2)^+], raw_r = our own round-r contract PnL,
                      since the power refunds exactly the excess loss beyond 2
    FORESIGHT(r)    = P(Maker) * obligation_edge(r) + trading value per win

The obligation edge is exact, not measured: the charge p_w uses the DEFAULT
unseen count while a FORESIGHT holder's own unseen count is 16 lower, worth
lam*(q-p) = 0.0633/0.1661/0.2460/0.5467/1.3464 by round
(research/derive_parity.py). The trading half is measured by ablation -- a
variant blind to obs.foresight in round r only -- and then divided by the
frequency with which the leak is actually delivered, because POWER_VALUES must
be value PER WIN, not per deal.

    value per WIN        r1     r2     r3     r4     r5     mean   published
    FORESIGHT          2.90   2.26   3.94   5.59   4.75     3.89     1.22
    TRICK_ROOM         1.53   1.29   0.67   0.68   0.53     0.94     1.37
    SUBSTITUTE         1.21   1.05   0.93   0.62   0.47     0.86     1.07
    STEALTH_ROCK       3.14   2.11   1.26   0.81   0.00     1.46     1.47

STEALTH_ROCK's derived mean lands on the starter's published 1.47 to two
decimals, which is the cross-check that the method is sound. FORESIGHT comes out
3x the published figure because this bot exploits the leak harder than a generic
one does: in rounds 1-4 the sample cap of 16 covers their entire reveal, so
`sum(obs.foresight)` is their revealed sum EXACTLY, not an estimate. A power is
worth what it does for US, so that is the right number to bid on.

=====================================================================
2. THOSE VALUES BANKRUPT YOU UNLESS THE BUDGET IS PACED
=====================================================================
Break-even TE for a v-tick power is v / TE_SALVAGE = 12.5v. FORESIGHT in round 4
is worth 5.59 ticks = 70 TE against a budget of 24. Almost every power in the
game is now worth more than the entire budget, so shading against value stops
being the binding consideration and the BUDGET becomes it. Dropping the derived
table into v11's flat bidder measures +102.12 SUM15 against v11's +116.95 -- a
15-point LOSS, because it spends everything in rounds 1-2 and is broke for the
rounds where FORESIGHT is worth 3.94 / 5.59 / 4.75.

The fix is derived, and its one free parameter cancels. Let lambda be the
marginal value of TE in ticks per point; a bidder should treat a v-tick power as
worth v / lambda energy. Unspent TE is worth exactly TE_SALVAGE, so
lambda >= TE_SALVAGE with equality only when the budget does not bind. When it
binds, lambda is whatever makes the budget clear:

    sum_r shade * v_r / lambda = te    =>   lambda = shade * V / te

and substituting back, THE SHADE CANCELS:

    b_r = te_remaining * v_r / V_remaining,
    V_remaining = v_r + sum_{r' > r} E[v_{r'}]

Pure proportional pacing with no free parameter: spend the share of the budget
that this round's power represents of the remaining expected value. E[v_{r'}] is
the mean derived value over the powers still ELIGIBLE in round r', computed at
runtime from config.offered_powers() minus the one-shots obs.auction_log shows
already consumed. In round 1 that turns a 23-TE fair bid for STEALTH_ROCK into a
7-TE paced bid.

=====================================================================
3. NEVER OUTBID AN OPPONENT WHO CANNOT BID  (kept from qs_v11)
=====================================================================
They cannot bid above te_theirs, and a tie is a coin flip the winner still pays
for, so te_theirs + 1 wins outright: capping there is the same win probability at
a strictly lower price. If te_theirs == 0 a bid of 1 takes the power for nothing.
Five of the six other entrants' bots fetched from GitHub never read te_theirs at
all, and bid a flat shade of a published value -- so the field really is broke by
round 3, exactly when FORESIGHT is at its most valuable.

    b = min( SHADE * v_r / TE_SALVAGE,     # never overpay for the power
             te * v_r / V_remaining,       # never outrun your own pace
             te_theirs + 1 )               # never outbid what they can bid

MEASURED (POOL15 = 13 pool + rational_taker + wide_rational, 8 seeds, n=250):

    setting                        SUM15   REF-3  REPLICA-5  rattaker
    qs_v11 (inherited, no pacing) +116.95  +31.48   +13.15     +5.77
    DERIVED table, no pacing      +102.12  +29.59    +7.50     +3.98   <- bankrupt
    inherited table + pacing      +119.54  +31.50   +13.83     +6.03
    DERIVED table + pacing        +123.31  +34.33   +13.33     +5.61   <- this file

HONEST CAVEAT, recorded because the control was run. Value-based pacing beats
FLAT te/(rounds left) pacing by only +0.99 SUM / +0.28 REF-3, both inside the
error bar (SE ~0.9) -- so most of the pacing gain is "pace at all", not this
particular formula. What the value table carries is separable and real:
inherited+flat +118.77 vs derived+flat +122.32. The derived form is kept because
it posts the best REF-3 and the lowest SE, and because it responds to what is
actually on the block rather than to the calendar.

=====================================================================
REJECTED IN THIS ROUND -- honest record
=====================================================================
A "bargain override": if te_theirs + 1 is already below the power's fair value we
can guarantee the win at a price below value, so pacing arguably should not
ration a sure thing. Measured -5.49 SUM15 / -1.44 REF-3. The reasoning was
wrong -- early in a deal te_theirs is ~24, so "sure <= fair" fires for every
high-value power and the override spends the entire budget in round 1. It only
does what I intended once the opponent is ALREADY broke, and by then the ordinary
te_theirs + 1 cap has the same effect.

Pacing on the MAX future value rather than the mean (on the theory that TE is
held back for the single best power, not the average one): mix 50/50 +124.39,
max +123.96 against mean's +123.31, with REF-3 flat at +34.04 / +34.30 / +34.33
and SE rising to 1.10. No effect outside noise; the derived mean form kept.

Everything in the negotiation layer is qs_v11 unchanged: floor-width openings,
Maker skew of half the floor (ask at fair), parity-aligned bid, widest legal
counters centred on value, width-scaled accept threshold, derived self weight.
"""

import random


# Derived from measured game primitives, not tuned. See the docstring and
# research/measure_power_conditional.py. Values are ticks PER WIN, per round.
POWER_VALUES = {
    "FORESIGHT":    {1: 2.90, 2: 2.26, 3: 3.94, 4: 5.59, 5: 4.75},
    "TRICK_ROOM":   {1: 1.53, 2: 1.29, 3: 0.67, 4: 0.68, 5: 0.53},
    "SUBSTITUTE":   {1: 1.21, 2: 1.05, 3: 0.93, 4: 0.62, 5: 0.47},
    "STEALTH_ROCK": {1: 3.14, 2: 2.11, 3: 1.26, 4: 0.81, 5: 0.00},
    # TRANSFORM by the same ablation method as FORESIGHT, since it has no closed
    # form either: a swap leaves S unchanged (the engine asserts it) and moves only
    # INFORMATION. Rounds 4-5 are 0.00 because config.POWERS["TRANSFORM"]["rounds"]
    # is (1, 2, 3) -- it is never offered there, which the measurement confirms
    # independently (P(hold) = .0801 .0860 .1051 .0000 .0000).
    "TRANSFORM":    {1: 0.70, 2: 0.86, 3: 0.78, 4: 0.00, 5: 0.00},
}

SHADE = 0.60
FLAT_THRESHOLD = 1
OPP_FLAT_THRESHOLD = 2.0

# How much of our published information the opponent actually extracts. Their
# round-r opening quote can only reflect rounds 1..r-1, which bounds the discount
# below and forces w(1) = 1.0 exactly.
READ_QUALITY = 0.5

# Fraction of the floor width by which the Maker's quote is skewed down.
# 0.5 puts the ASK exactly at fair value -- the p_buy = 1/2 landmark.
MAKER_SKEW = 0.5

ACCEPT_FLAT = 1.0
ACCEPT_WIDTH_COEF = 1.0
SUBSTITUTE_RELIEF = 1.0


class Bot:
    name = "QS_v13"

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
        range, so their centres echo our value back at us.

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
            # Read the magnitude from the config rather than hard-coding 16.
            fs_spec = self.config.POWERS.get("FORESIGHT")
            fs_mag = int(fs_spec["magnitude"]) if fs_spec else 0
            frac = min(fs_mag, n_r) / n_r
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
        return POWER_VALUES.get(name, {}).get(obs.round, 0.0)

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

    def _future_value(self, obs):
        """Expected value still to come: mean over what stays ELIGIBLE later.

        One-shot powers already won are gone from the slate for the rest of the
        deal, and obs.auction_log is the record of what was won. STEALTH_ROCK is
        ineligible in round 5 and TRANSFORM after round 3, which
        config.offered_powers() already encodes.
        """
        consumed = set()
        for entry in obs.auction_log:
            name = entry.get("power")
            spec = self.config.POWERS.get(name)
            if spec is not None and spec.get("once_per_deal", False):
                consumed.add(name)

        total = 0.0
        for r in range(obs.round + 1, self.config.N_ROUNDS + 1):
            eligible = [n for n in self.config.offered_powers(r)
                        if n not in consumed]
            if not eligible:
                continue
            total += sum(POWER_VALUES.get(n, {}).get(r, 0.5)
                         for n in eligible) / len(eligible)
        return total

    def bid(self, obs, offered):
        """Three caps, each separately sound; take the tightest.

        value  -- never pay more than the power is worth, shaded because a
                  first-price winner pays its own bid.
        pace   -- lambda, the marginal value of TE, is set by making the budget
                  clear; substituting it back cancels the shade and leaves
                  te * v / V_remaining.
        rival  -- they cannot bid above te_theirs and a tie is a coin flip the
                  winner still pays for, so te_theirs + 1 wins outright and
                  anything above it is the same win probability at a worse price.
        """
        if not offered or obs.te_mine <= 0:
            return {}

        rival_cap = obs.te_theirs + 1
        future = self._future_value(obs)

        out = {}
        for name in offered:
            v = (self._transform_value(obs) if name == "TRANSFORM"
                 else self._power_value(obs, name))
            if v <= 0:
                continue
            amt = int(v / self.config.TE_SALVAGE * SHADE)
            denom = v + future
            if denom > 0:
                amt = min(amt, int(obs.te_mine * v / denom))
            amt = min(amt, rival_cap, obs.te_mine)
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

        Width: countering down to the floor to lock the opponent out measures
        WORSE (+98.29 against +110.24), because a counter pays no WIDTH_PREMIUM
        and whoever accepts pays us w/2 -- the half-spread is worth more than the
        lockout. Centre: pinning to either edge was tested and the INVERTED
        control also beat centring, so "pin to an edge" was the effect rather
        than "pin to the right edge"; centred stands.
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
