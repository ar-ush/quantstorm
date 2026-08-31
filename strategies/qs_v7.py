# Name: Arush Gupta
# College: SVKM NMIMS Mukesh Patel School of Technology, Management and Engineering
# Roll Number: 70092300053

"""
qs_v7.py -- Divided Oracle: v7

qs_v6 scored +88.77 avg / +2662.97 total on the live leaderboard (30 matches),
up from qs_v3's +83.64. The per-opponent breakdown showed the weakest results
against forcing- and width-oriented opponents (o06_shift_power_camper +68.64,
o09_min_counter_squeeze +68.93, o08_forced_fill_engineer +76.27), which pointed
at the NEGOTIATION layer rather than the auction. Re-reading engine.trade_round
against v6's respond() found two structural leaks there, both fixed here.

Turn order is fixed by the engine: T1 maker quotes, then T2 taker, T3 maker,
T4 taker, T5 maker, T6 taker. Every counter you make sets the range the
OPPONENT must act on next, and MIDPOINT_SIDE_RULE="last_quoter_sells" makes
whoever counters last both short and liable for the forcing fee.

LEAK 1 -- WIDTH. v6 computed w = max(0, (ask - bid) - MIN_REDUCTION), shrinking
by one tick unconditionally. But engine._sanitise_response permits keeping

    max_width = min(ask - bid, max(final_cap, (ask - bid) - MIN_REDUCTION))

i.e. shrink by one until the round's final_cap, then hold there -- the engine's
own comment is explicit that "convergence now stops where the pricing math says
the range stops carrying information". v6 blew straight past that floor to
width 0 (by turn 3 in round 5, where final_cap is 2), showing the opponent a
single price to pick off with their private information. That is pure adverse
selection, and it was free to give away: WIDTH_PREMIUM is charged only on the
Maker's OPENING quote (apply_maker_obligation reads c.open_ask - c.open_bid),
so width on a counter costs nothing at all.

LEAK 2 -- CENTRE. v6 returned ("COUNTER", center, center + w) where `center`
was round(v) -- so the quoted range was [v, v + w], with its midpoint at
v + w/2, systematically ABOVE fair value. The opponent's sell-to-us side had
zero cushion, and any forced midpoint fill landed w//2 against us. This was
masked only because leak 1 drove w to 0 so quickly. Correct placement centres
the range on our value: nb = round(v) - w // 2.

Measured (research/sweep_counter_policy.py, 8 opponents = 3 reference bots +
5 adversarial fixtures, seed 3, n=300 mirrored):

    v6 baseline (shrink to 0, uncentred)      SUM +73.49
    centre fix only                           SUM +75.07   (+1.58)
    width fix only                            SUM +83.47   (+9.98)
    both (this version)                       SUM +84.35  (+10.86)
    width fix on MAKER counters only          SUM +82.72
    width fix on TAKER counters only          SUM +76.65

Both seats need the fix, which is what the turn order predicts: you never
choose the width you yourself face, only the width you hand the opponent.

Confirmed across seeds (research/confirm_counter_policy.py, 5 seeds, n=200):
delta +9.36 / +10.61 / +10.71 / +13.64 / +12.99, mean +11.46, SE 0.80,
t = 14.31. Positive at every seed AND against every one of the 8 opponents
individually (naive_ev +0.22 through distort +2.97) -- a genuine Pareto
improvement, not the head-to-head-only mirage that sank qs_v5.

Everything else is qs_v6 unchanged: the FORESIGHT/SUBSTITUTE tables validated
in v6, v4's BASE_THRESH=1.0 trade filter, anchor purification, the final-turn
forcing arithmetic, and v4's TRICK_ROOM/STEALTH_ROCK/TRANSFORM handling.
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
    name = "QS_v7"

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

        Width: the engine lets a counter hold `max(final_cap, span - 1)` -- one
        tick of mandatory shrink only while the range is still above the
        round's floor. Holding the maximum is free (WIDTH_PREMIUM prices the
        opening quote only) and it is the opponent, not us, who has to act on
        the range we leave. Centre: place v in the middle so both sides carry
        the same cushion and a forced midpoint fill lands on fair value.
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
        thresh = BASE_THRESH + (-1.0 if "SUBSTITUTE" in obs.powers_mine else 0.0)

        edge_buy = v - ask
        edge_sell = bid - v

        final_turn = (turn == self.config.N_TURNS)

        if edge_buy > thresh and edge_buy >= edge_sell:
            return "ACCEPT_BUY"
        if edge_sell > thresh:
            return "ACCEPT_SELL"

        if not final_turn:
            return self._counter(obs, bid, ask, v)

        my_shift = self._shift_mag(obs.powers_mine)
        their_shift = self._shift_mag(obs.powers_theirs)
        half_width = (ask - bid) / 2.0
        force_gain = half_width + (my_shift - their_shift) - self.config.FORCED_FILL_FEE

        if force_gain > 0 and edge_sell >= edge_buy:
            return ("COUNTER", ask, ask)

        return "ACCEPT_BUY" if edge_buy >= edge_sell else "ACCEPT_SELL"

    def use_transform(self, obs):
        return abs(obs.k_mine) <= FLAT_THRESHOLD
