# Name: Arush Gupta
# College: SVKM NMIMS Mukesh Patel School of Technology, Management and Engineering
# Roll Number: 70092300053
# Email Address: arush.gupta.2406@gmail.com

"""
qs_v14.py -- Divided Oracle: v14.  qs_v13 + the reflected quote.

Everything in v13 is kept unchanged. One thing is added, in `quote()` only, and
it comes from noticing that v13's own opening market was never two-sided.

=====================================================================
1. THE SHIPPED QUOTE CHARGES A SELLER A FULL WIDTH AND A BUYER NOTHING
=====================================================================
v11 derived the Maker skew from the three-branch census at floor width. Only the
turn-6 speaker can force, turn 6 is always the Taker, and MIDPOINT_SIDE_RULE is
"last_quoter_sells", so the Maker is LONG on a force and also collects
FORCED_FILL_FEE. The Maker is long in two of the three reachable branches, so

    dEV/dmu = p_buy - p_sell - p_force = 2*p_buy - 1

and the stationary point is p_buy = 1/2, which puts the ask exactly at fair
value. That derivation is still correct. What it never says is what the resulting
market looks like from the other side. Write it out at skew 0.5, width w:

    quote = [v - w, v]
    they BUY  at ask = v      -> our edge = 0
    they SELL at bid = v - w  -> our edge = w

The skew was derived to price the FORCE branch -- a force makes us long, which is
the same direction as "they sell" -- and in doing so it quoted the buy branch at
zero edge. Every version from v11 to v13 has sold at fair value to anybody
willing to lift it.

That is the right price against a counterparty who chooses its side by value: it
is exactly the indifference point, which is what makes p_buy = 1/2 a stationary
point at all. It is the wrong price against a counterparty that lifts whatever it
is shown.

=====================================================================
2. THE COUNTERPARTY PUBLISHES WHICH ONE IT IS, AND THE ENGINE HANDS IT OVER
=====================================================================
`obs.contracts` carries `forced`, `maker_seat` and `long_seat` for every round of
this deal already played. Restrict attention to rounds where WE made the market
and the round was not forced. Then the counterparty faced a price WE set, with no
counter available to it -- v13 always opens at the floor, which collapses
`max_width` to the floor and leaves the Taker only accept-buy, accept-sell or
force -- and it chose a side. `long_seat` records which.

    lean = (times they bought - times they sold) / (times they crossed)

Only OUR Maker rounds count. A round they made is not evidence about them: an
acceptance there is a decision about a counter WE priced, not about a market they
priced. Measured, the "early read" that also counts their Maker rounds is worse
than not reading at all (+167.52 against a +169.06 baseline), and it drags the
combined rule down from +181.94 to +179.72. It was rejected on that control.

Nothing is remembered between deals -- it is all recomputed from `obs.contracts`
on each call, so there is no instance state at all and `--isolate` stays
bit-identical. RULEBOOK section 8 permits within-deal memory explicitly; this does
not even need it.

=====================================================================
3. THE ADJUSTMENT NEEDS NO NEW CONSTANT: IT IS THE SAME SKEW, INTERPOLATED
=====================================================================
MAKER_SKEW = 0.5 is the no-information answer, and it is the answer for the two
branches that leave the Maker LONG -- they sell, or nobody crosses and the force
makes us long. So 0.5 is not a neutral number: it is one step of skew in the
"they are on the short side" direction. Once `lean` says which side they are
actually on, the same step is what interpolates:

    skew = MAKER_SKEW * (1 - lean)

    lean = -1  revealed seller  skew 1.0   [v - 3w/2, v - w/2]
    lean =  0  no read yet      skew 0.5   [v - w,     v      ]   <- v13
    lean = +1  revealed buyer   skew 0.0   [v - w/2,   v + w/2]

One existing constant, used as a step rather than a level. The buy branch goes
from zero edge to w/2 and the sell branch from w to 3w/2, both by the same 0.5w
increment that MAKER_SKEW already represents.

The revealed-buyer endpoint lands on a second landmark independently: skew 0 is
the CENTRED quote, and `_lattice_straddle` computes the obligation's straddle
probability for a centred quote. Every skew the bot applies is paid for in
obligation -- it moves the real straddle rate away from the p_w it is charged.
At lean = +1 that cost goes to zero. Two unrelated quantities, one position.

MEASURED (23 opponents: 13-bot pool + 2 purpose-built adversaries + the 8 real
entrants fetched from GitHub, 8 seeds, n=250 mirrored, research/derive_symmetry.py):

    setting                          SUM23   REF-3   FIELD8   worst column
    qs_v13                         +169.06  +34.29   +44.70      --
    skew = 0.5*(1-lean)  THIS FILE +181.94  +35.17   +50.04    -0.16 qsalpha
    step 1.0 instead of 0.5        +187.86  +34.84   +52.08    -0.64 naive_ev
    buy side only, step 1.0        +183.54  +34.60   +50.51    -0.49 qsalpha

REF-3 is naive_ev + rational + adaptive_bidder, the only opponents in the pool
that are not my own invention, and FIELD8 is a hold-out of real entrants never
tuned against. The rule was fixed before the numbers: adopt only if REF-3 AND
FIELD8 both improve and no single column regresses by more than 1.0.

The bigger SUM at step 1.0 is DECLINED. REF-3 peaks at the 0.5 step and falls
monotonically past it (+35.17, +34.84, +33.96, +33.97, +33.12 at steps 0.5, 1.0,
1.5, 2.0, 3.0) while SUM keeps climbing to +188.38 -- SUM rising as the honest
column falls is the fitted-to-this-pool signature, and the pool is mostly bots I
wrote myself. The 0.5 step is also the only cell whose worst column is inside
noise.

DOWNSIDE IS BOUNDED BY CONSTRUCTION. Every configuration quotes one side w/2
better than the other, so a counterparty that always takes the better side is
indifferent to which configuration it faces. The interpolation cannot be turned
against us by an opponent who notices it: buying once to induce the flip leaves
them facing [v - w/2, v + w/2], where selling earns them the same zero it earned
before.

REJECTED IN THIS ROUND -- honest record
---------------------------------------
Reading the signal as INFORMATION about S rather than as a price. If an opponent
buys at our ask that is evidence S > ask, so the natural home for the adjustment
is `_value()`, where it would also move counters and accepts. Measured: +168.75
SUM against a +169.06 baseline -- nothing. Added on top of the pricing form it
SUBTRACTS (+179.83 against +183.54). The inverted control collapses to +139.26,
so the signal is strongly signed; it simply is not a belief. It stays in quote().

Counting rounds where THEY made the market ("the early read"), which would move
the first exploitable round from 3 to 2: on its own it is worse than no signal at
all (+167.52 against +169.06) and it drags the combined rule from +181.94 to
+179.72. An acceptance in their Maker round is a decision about a counter WE
priced, not about a market they were shown -- so it is not evidence about them.

Widening above the floor once a regime is detected: +185.61 SUM but FIELD8 falls
and rattaker regresses -1.76. The floor's lockout argument is untouched by any of
this and the floor stays.

The forcer branch -- widen hard when they have only ever forced, on the argument
that counters cannot leave our opening range so a forced fill is a price whose
ceiling we set: +187.18 SUM and +35.70 REF-3, the best pair measured, but it
regresses always_force by -2.75. A mechanism that loses to the exact archetype
its derivation targets is not understood well enough to ship. The reason is
visible in the engine: the obligation charges p_w for the WIDTH quoted while
paying out only on an actual straddle, so a wide quote pushed off-centre pays
lambda*p_w with almost no chance of collecting.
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
# below and forces w(1) = 1.0 exactly.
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
    name = "QS_v14"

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
