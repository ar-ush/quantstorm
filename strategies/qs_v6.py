# Name: Arush Gupta
# College: SVKM NMIMS Mukesh Patel School of Technology, Management and Engineering
# Roll Number: 70092300053

"""
qs_v6.py -- Divided Oracle: v6

qs_v5 took the Monte Carlo grant-ablation findings (research/derive_power_values.py)
at face value and lost to qs_v4 in aggregate against the 3 real reference bots
(26.05 -> 21.75 summed, seed3 n300) despite winning head-to-head against v4
itself (+1.89/deal) -- a non-transitivity trap: being better against one
specific opponent (a prior version of yourself) does not imply being better
against a genuinely diverse opponent pool, which is what the leaderboard
actually samples.

Isolated each v5 change against naive_ev/rational/adaptive_bidder individually
(research/isolate_v5_changes.py) to find out which one caused the regression:

  - New FORESIGHT table alone: SUM 26.42 vs baseline 26.05 -- a genuine, if
    small, improvement even against real bots. KEPT.
  - New SUBSTITUTE table alone: SUM 26.00 vs baseline 26.05 -- neutral
    (within noise), but grounded in solid measurement (round 5 t=3.9 vs old
    table) and SUBSTITUTE's payoff mechanism doesn't depend on forcing, so no
    reason to expect it generalizes badly. KEPT.
  - TRICK_ROOM/STEALTH_ROCK -> 0 alone: SUM 21.72 vs baseline 26.05 -- a
    large, real regression, and the dominant cause of v5's overall loss.
    REVERTED to v4's values. Root cause understood: both powers only pay off
    on a FORCED fill, and whether a round gets forced depends on BOTH
    players' negotiation behavior, not just ours. The Monte Carlo measurement
    used self-play (qs_v4 vs qs_v4, with our own BASE_THRESH=1.0 trade filter
    on both sides), which forces relatively rarely -- so it under-measures
    these powers' value against opponents with different endgame behavior
    (naive_ev/rational have no such filter and may force differently), and it
    completely misses that against non-bidding opponents (naive_ev, rational
    never bid at all), even an "overvalued" bid still wins the power
    essentially uncontested for a couple of TE -- bidding zero doesn't save
    that TE for anything better, it just forfeits a near-free acquisition.
    Lesson: a power's realized value is a property of the MATCHUP, not just
    of your own policy in isolation -- don't fully trust a self-play-only
    measurement for anything whose payoff is conditional on the opponent's
    behavior (forcing-dependent powers), only for things that pay off
    unconditionally (like SUBSTITUTE, or FORESIGHT's information value).
  - TRANSFORM never-fire alone: SUM 24.98 vs baseline 26.05 -- a smaller but
    still real regression against real bots, despite "always decline" having
    tested best in a pure self-play A/B/C (research/debug_transform.py) and
    quote_distorter improving under it. Same underlying issue: measured in a
    context (self-play, adversarial distortion) that doesn't represent the
    matchups that actually make up most of the leaderboard. REVERTED to v4's
    fire-on-flat policy.

v6 = v4 + {new FORESIGHT table, new SUBSTITUTE table}, everything else
identical to v4 (BASE_THRESH=1.0, anchor purification, forcing arithmetic,
TRICK_ROOM/STEALTH_ROCK/TRANSFORM exactly as v4).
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
BASE_THRESH = 1.0


class Bot:
    name = "QS_v6"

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
        return abs(obs.k_mine) <= FLAT_THRESHOLD
