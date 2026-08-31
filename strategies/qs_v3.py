# Name: Arush Gupta
# College: SVKM NMIMS Mukesh Patel School of Technology, Management and Engineering
# Roll Number: 70092300053

"""
qs_v3.py -- Divided Oracle: leaderboard checkpoint (logic identical to qs_v1.py)

This is the exact file that was submitted to the live leaderboard and scored
+83.64 avg / +2509.26 total PnL over 30 matches against the hidden standard
bots (see scorecard.md). Kept as its own version per the "never delete a
version" rule, even though its game logic is unchanged from qs_v1.py -- it is
the one real ground-truth data point we have against the actual hidden field,
as opposed to our local backtests against naive_ev/rational/adaptive_bidder.

Architecture starting point is `strategies/adaptive_bidder.py` (explicitly
permitted to copy per RULEBOOK.md S12, constants included -- it is the
provided reference). Keeps its POWER_VALUES table and SHADE, and adds four
independently-reasoned improvements documented in claude-context.md S2:

  1. Anchor purification -- when the opponent was Maker and held FORESIGHT,
     their quote center is contaminated by an EXACT, known quantity (our own
     currently-revealed coins, since FORESIGHT's sample cap of 16 fully
     covers our reveal for rounds 1-4). Subtracting it out gives a
     near-noise-free read of the opponent's revealed sum, used every later
     round we are Maker too (not just the round we read it).
  2. TRANSFORM defense scaled by how decisive OUR hand is, not gated on
     reading the opponent as flat. Both reference bots decide use_transform
     from their own hand alone, so a flat-triggered opponent will steal a
     genuinely decisive hand of ours for free unless we contest the auction.
  3. Forcing arithmetic on the final negotiation turn: shift powers
     (TRICK_ROOM / STEALTH_ROCK) benefit their holder identically regardless
     of who ends up long or short, so the only real cost of deliberately
     forcing is the 2-tick fee + becoming short. Force only when
     half_width + (my_shift - their_shift) > FORCED_FILL_FEE, and when we do,
     pin the counter at (ask, ask) -- final_cap is only a floor on mandatory
     shrink, voluntarily countering tighter is legal -- to maximize the
     forced price. Verified live in outputs/v1_verbose_check.txt.
  4. Defensive local clamp on total bids to obs.te_mine before returning,
     since an over-budget vector is zeroed entirely by the engine (confirmed
     in engine.py and information.md Q2), not rescaled.

Empirically: +8.92 ticks/deal vs naive_ev, +7.90 vs rational, +4.46 vs
adaptive_bidder (n=300 mirrored deals, seed 3). No warnings, no clamps, in
any test run. --isolate score identical to non-isolated. Self-mirror nets
exactly 0.00. Full test log in claude-context.md and outputs/.
"""

import random


POWER_VALUES = {
    "FORESIGHT":    {1: 0.76, 2: 1.16, 3: 1.48, 4: 1.97, 5: 2.02},
    "TRICK_ROOM":   {1: 1.14, 2: 0.00, 3: 0.00, 4: 0.60, 5: 0.52},
    "SUBSTITUTE":   {1: 1.46, 2: 1.15, 3: 0.95, 4: 0.57, 5: 0.29},
    "STEALTH_ROCK": {1: 1.51, 2: 0.75, 3: 0.75, 4: 0.75, 5: 0.00},
    "TRANSFORM":    {1: 1.58, 2: 1.24, 3: 1.31, 4: 0.00, 5: 0.00},
}

SHADE = 0.60
FLAT_THRESHOLD = 1
OPP_FLAT_THRESHOLD = 2.0
FORESIGHT_MAG = 16


class Bot:
    name = "DividedOracleBot"

    def reset(self, seat, config, seed):
        self.seat = seat
        self.config = config
        self.rng = random.Random(seed)
        self._opp_anchor = {}   # round -> purified estimate of opponent's revealed sum at that round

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
        """Best current point estimate of the opponent's revealed sum."""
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

        # Final turn, no positive edge either way: weigh a deliberate force.
        my_shift = self._shift_mag(obs.powers_mine)
        their_shift = self._shift_mag(obs.powers_theirs)
        half_width = (ask - bid) / 2.0
        force_gain = half_width + (my_shift - their_shift) - self.config.FORCED_FILL_FEE

        if force_gain > 0 and edge_sell >= edge_buy:
            return ("COUNTER", ask, ask)

        return "ACCEPT_BUY" if edge_buy >= edge_sell else "ACCEPT_SELL"

    def use_transform(self, obs):
        return abs(obs.k_mine) <= FLAT_THRESHOLD
