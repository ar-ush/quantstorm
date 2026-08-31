"""The adversary that punishes a skewed Maker quote. NOT a leaderboard replica.

diagnose_shift.py found that lowering our Maker centre by ~2 ticks is worth
+11 SUM on the pool and +4.1 on REF-3. The mechanism is the branch structure of
a FLOOR-WIDTH quote, which no counter can move:

    they buy at our ask   -> we are SHORT at mu + f/2
    they sell at our bid  -> we are LONG  at mu - f/2
    they run it to T6     -> we are LONG  at mu, and collect FORCED_FILL_FEE

We are long in two branches of three, so dEV/dmu = p_buy - p_sell - p_force and
the optimum is at p_buy = 1/2. A threshold bot leaves the middle of the
distribution in the FORCE branch, which pushes p_buy far below 1/2 and makes
skewing down worth a lot.

Against a Taker that never leaves value in the middle, that reverses. This bot
is that Taker. It NEVER counters for free and never forces unless forcing is
strictly better than both accepts, so the middle region becomes an accept
instead of a force and p_buy climbs back to ~1/2. Its purpose is to price the
downside of the skew, so the shipped skew can be chosen minimax over opponent
archetypes rather than fitted to the pool's mix.

It is a legitimate opponent in its own right: honest valuation, floor-width
quote, exact three-way comparison every turn, and no thresholds anywhere.
"""

import random


class Bot:
    name = "RationalTaker"

    def reset(self, seat, config, seed):
        self.seat = seat
        self.config = config
        self.rng = random.Random(seed)
        self._anchor = {}

    def _shift_mag(self, powers):
        return sum(int(self.config.POWERS[n]["magnitude"])
                   for n in ("TRICK_ROOM", "STEALTH_ROCK")
                   if n in powers and n in self.config.POWERS)

    def _value(self, obs):
        v = float(obs.k_mine)
        if obs.foresight:
            n_r = self.config.REVEAL_PER_ROUND * obs.round
            n = len(obs.foresight)
            v += sum(obs.foresight) * (n_r / n if n < n_r else 1.0)
        elif self._anchor:
            v += self._anchor[max(self._anchor)]
        return v

    def bid(self, obs, offered):
        if not offered or obs.te_mine <= 0:
            return {}
        share = max(1, obs.te_mine // max(1, self.config.N_ROUNDS - obs.round + 1))
        return {offered[0]: min(share, obs.te_mine)}

    def quote(self, obs):
        v = int(round(self._value(obs)))
        w = obs.final_cap
        return (v - w // 2, v - w // 2 + w)

    def respond(self, obs, quote, turn):
        bid, ask = quote
        if turn == 2 and not obs.is_maker and obs.round not in self._anchor:
            self._anchor[obs.round] = (bid + ask) / 2.0

        v = self._value(obs)
        buy = v - ask
        sell = bid - v

        # Forcing is only available to the T6 speaker, and it is priced at the
        # range we would actually leave behind: floor width pinned at the top,
        # since the forcer is short and wants the highest fill it can reach.
        if turn == self.config.N_TURNS:
            floor = obs.final_cap
            nb = max(bid, ask - floor)
            fmid = (nb + ask) // 2
            force = ((fmid + self._shift_mag(obs.powers_mine)
                      - self._shift_mag(obs.powers_theirs)) - v
                     - self.config.FORCED_FILL_FEE)
            if force > buy and force > sell:
                return ("COUNTER", nb, ask)
            return "ACCEPT_BUY" if buy >= sell else "ACCEPT_SELL"

        # Before T6: countering is only worth it if the range can actually be
        # moved. At floor width it cannot, so take the better side immediately
        # rather than leaving the middle of the distribution in the force branch.
        span = ask - bid
        if span <= obs.final_cap:
            return "ACCEPT_BUY" if buy >= sell else "ACCEPT_SELL"

        w = max(obs.final_cap, span - self.config.MIN_REDUCTION)
        nb = int(round(v)) - w // 2
        nb = max(bid, min(nb, ask - w))
        return ("COUNTER", nb, nb + w)

    def use_transform(self, obs):
        return abs(obs.k_mine) <= 1
