# Name: Arush Gupta
# College: SVKM NMIMS Mukesh Patel School of Technology, Management and Engineering
# Roll Number: 70092300053

"""
qs_v15.py -- Divided Oracle: v15.  qs_v14 + the self-weight made consistent.

Everything in v14 is kept unchanged. One thing is corrected, in `_value()` only,
and it is not a new mechanism -- it removes a contradiction between two pieces of
v14 that were each derived correctly and never reconciled.

=====================================================================
1. THE SHRINK IS A DE-CONTAMINATION TERM, NOT A HEDGE
=====================================================================
`_self_weight` shrinks our own hand -- 1.00, 0.75, 0.667, 0.625, 0.60 by round.
v13's docstring states the reason and the algebra is right. The opponent's
opening-quote midpoint is THEIR estimate of S, so it already carries a slice of
our hand:

    anchor  ~=  k_theirs + beta * k_mine,      beta = READ_QUALITY * (r-1)/r

    value = k_mine + k_theirs = k_mine + (anchor - beta*k_mine)
          = (1 - beta) * k_mine + anchor

So `1 - beta` is not a confidence discount and not an obfuscation. It exists for
one reason only: to subtract our own hand back out of a number that was built by
someone who had partially inferred it. If the estimate of k_theirs did not come
from their quote, there is nothing to subtract.

=====================================================================
2. WITH FORESIGHT THE ESTIMATE IS EXACT, AND v14 SHRANK IT ANYWAY
=====================================================================
RULEBOOK section 5: FORESIGHT shows `min(16, 4r)` of their currently-revealed
coins. In rounds 1-4, `4r <= 16`, so the leak is their ENTIRE revealed sum --
`sum(obs.foresight)` is k_theirs exactly, not an estimate. v13's own docstring
says this in as many words, and it is why the derived FORESIGHT row is three
times the starter's published figure.

`_opponent_estimate` acts on it: when `n_sample >= n_r` it DISCARDS the anchor
and returns the leak. That number contains no beta*k_mine term. There is nothing
to de-contaminate. v14 applied the shrink regardless.

At round 4 that is a 0.375 * k_mine error -- about 1.2 ticks on a typical hand --
on the round where this bot's own table prices FORESIGHT at 5.59 ticks and where
it spends the top of its TE budget to win it. We pay the most for the cleanest
signal in the game and then price it as if it were dirty.

=====================================================================
3. THE CORRECTION IS THE SAME CONSTANT, GRADED BY PROVENANCE
=====================================================================
`_opponent_estimate` already knows how much of its answer came from the anchor;
it simply never told anyone. Return that fraction and the weight follows:

    self_weight = 1 - READ_QUALITY * (r-1)/r * anchor_fraction

    anchor only (no leak)         anchor_frac 1.0   -> 1 - beta        <- v14
    leak covers their reveal      anchor_frac 0.0   -> 1.0
    round 5 leak, 16 of 20 coins  anchor_frac 0.5   -> 1 - beta/2
    no anchor at all              anchor_frac 0.0   -> 1.0

The round-5 case is forced by the code that was already there: `4r = 20 > 16`, so
line-for-line v14 blends `0.5 * anchor + 0.5 * scaled`, which is half contaminated
and half clean, so half the subtraction applies. The no-anchor case is round 1
only, where `(r-1)/r = 0` makes both readings 1.0 -- it cannot change behaviour,
and is written the honest way rather than the convenient way.

No new constant. Same READ_QUALITY, same (r-1)/r form. The weight is now a
function of where the estimate came from, which is what the derivation always
said it was.

MEASURED -- see outputs/v15_final_check.txt. Gate fixed before the numbers, and
identical to the gate v14 cleared: adopt only if REF-3 AND FIELD8 both improve and
no single column regresses by more than 1.0.

WHY THIS IS THE SAFE CLASS OF CHANGE. It adds no mechanism, no threshold and no
tunable. It cannot fire at all unless we hold FORESIGHT, and when we do not hold
it every path through `_value` is bit-identical to v14. The blast radius is
exactly the rounds we paid for.

REJECTED IN THIS ROUND -- honest record
---------------------------------------
Making `use_transform` compare |anchor| against |k_mine|. `_transform_value`
already reads `_opp_anchor` when deciding what to BID for TRANSFORM, while the
exercise decision at `use_transform` looks only at our own hand -- bid on their
hand, exercise on ours, which is the same species of inconsistency as the one
fixed above. It is left alone deliberately: |anchor| is upward-biased by quote
noise, so a `|anchor| > |k_mine|` swap trades on that bias rather than on the
hand, and TRANSFORM is worth 0.70-0.86 per win in rounds 1-3 only. Small upside,
sharp edge, and no time to measure it properly. Recorded so it is not mistaken
for an oversight.
"""

import random


# Derived from measured game primitives, not tuned. See qs_v13's docstring and
# research/measure_power_conditional.py. Values are ticks PER WIN, per round.
POWER_VALUES = {
    "FORESIGHT":    {1: 2.90, 2: 2.26, 3: 3.94, 4: 5.59, 5: 4.75},
    "TRICK_ROOM":   {1: 1.53, 2: 1.29, 3: 0.67, 4: 0.68, 5: 0.53},
    "SUBSTITUTE":   {1: 1.21, 2: 1.05, 3: 0.93, 4: 0.62, 5: 0.47},
    "STEALTH_ROCK": {1: 3.14, 2: 2.11, 3: 1.26, 4: 0.81, 5: 0.00},
    "TRANSFORM":    {1: 0.70, 2: 0.86, 3: 0.78, 4: 0.00, 5: 0.00},
}

SHADE = 0.60
FLAT_THRESHOLD = 1
OPP_FLAT_THRESHOLD = 2.0

# How much of our published information the opponent actually extracts. Their
# round-r opening quote can only reflect rounds 1..r-1, which bounds the discount
# below and forces w(1) = 1.0 exactly. Applied only to the part of the opponent
# estimate that CAME from their quote -- see _value.
READ_QUALITY = 0.5

# Fraction of the floor width by which the Maker's quote is skewed down, per
# step of evidence about which side the counterparty takes. 0.5 with no evidence
# puts the ASK exactly at fair value -- the p_buy = 1/2 landmark; one step up
# from there is the centred quote, one step down doubles the seller's cost.
MAKER_SKEW = 0.5

ACCEPT_FLAT = 1.0
ACCEPT_WIDTH_COEF = 1.0
SUBSTITUTE_RELIEF = 1.0


class Bot:
    name = "QS_v15"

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
        """Estimate of k_theirs, and how much of it came from THEIR QUOTE.

        The second return value is the share of the estimate carried by the
        anchor. It is the only part contaminated by our own hand, so it is the
        only part `_value` has to subtract back out. A FORESIGHT leak is a direct
        read of their coins and carries none of us.
        """
        base = None
        anchor_frac = 0.0
        if self._opp_anchor:
            base = self._opp_anchor[max(self._opp_anchor)]
            anchor_frac = 1.0

        if obs.foresight:
            n_r = self.config.REVEAL_PER_ROUND * obs.round
            n_sample = len(obs.foresight)
            if n_sample > 0:
                if n_sample >= n_r:
                    # Rounds 1-4: the cap of 16 covers their whole reveal, so
                    # this IS k_theirs. The anchor is discarded outright.
                    base = float(sum(obs.foresight))
                    anchor_frac = 0.0
                else:
                    scaled = sum(obs.foresight) * (n_r / n_sample)
                    if base is None:
                        base, anchor_frac = scaled, 0.0
                    else:
                        base = 0.5 * base + 0.5 * scaled
                        anchor_frac = 0.5

        if base is None:
            return 0.0, 0.0
        return base, anchor_frac

    def _self_weight(self, obs, anchor_frac):
        """1 - alpha, where alpha bounds what they can know of our hand.

        Their round-r opening quote precedes anything we say in round r, so it
        can only reflect our first 4(r-1) revealed coins out of the 4r in
        k_mine. w(1) = 1.0 is forced: before we have spoken there is nothing for
        them to have read, so there is nothing to discount.

        Scaled by `anchor_frac` because the whole term exists to undo the slice
        of our own hand that THEIR QUOTE put into the estimate. An estimate that
        did not come from their quote does not carry that slice, and shrinking it
        prices a contamination that is not there.
        """
        r = obs.round
        return 1.0 - READ_QUALITY * (r - 1) / r * anchor_frac

    def _value(self, obs):
        opp, anchor_frac = self._opponent_estimate(obs)
        return float(self._self_weight(obs, anchor_frac) * obs.k_mine + opp)

    # ---------- revealed side ----------

    def _revealed_side(self, obs):
        """+1 they cross as a BUYER, -1 as a SELLER, 0 no evidence yet.

        Only rounds we made the market count. We always open at the floor, which
        collapses `max_width` and leaves the Taker no counter, so a cross there
        is a clean choice between two prices WE set. A round they made is not
        evidence about them -- an acceptance there is a decision about a counter
        we priced ourselves. Measured, counting those rounds too is worse than
        counting nothing.
        """
        bought = sold = 0
        for c in obs.contracts:
            if c.forced or c.maker_seat != obs.seat:
                continue
            if c.long_seat != obs.seat:
                bought += 1
            else:
                sold += 1
        n = bought + sold
        return (bought - sold) / float(n) if n else 0.0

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
        """Floor width; the ask at fair value until they reveal they are a buyer.

        Width: lam*(q_w - p_w) - WIDTH_PREMIUM*(w - floor) is maximised at the
        floor in every round with or without FORESIGHT, and the floor is also
        what locks the Taker out of re-pricing the round at all.
        Centre: skewed down by half the floor, so the ask sits at fair value --
        two of the three reachable branches leave the Maker long. That is one
        step of skew towards "they are on the short side", so once `lean` says
        which side they are actually on, the same step interpolates:
        skew 1.0 on a revealed seller, 0.5 with no read, 0.0 on a revealed
        buyer -- and skew 0.0 is the centred quote, which is also where the
        obligation's straddle charge stops costing anything.
        Alignment: S is always even, so an even bid reaches one more attainable
        value at even widths and the obligation is charged as if we had.
        """
        w = obs.final_cap
        skew = MAKER_SKEW * (1.0 - self._revealed_side(obs))
        v = self._value(obs) - skew * w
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
