# Divided Oracle — how I built my bot

**Arush Gupta** · SVKM NMIMS MPSTME · QuantStorm 2026 · submitted **`strategies/qs_v14.py`**

---

What the game actually is, what maths I used and why, and how I got from a first attempt to the
version I submitted. Written mainly for whoever enters next year and goes digging through old
repos — that's what I wanted and couldn't find. The things that didn't work are in here too;
they took just as long and are more useful.

**About this repo:** my research scripts and raw logs aren't committed (55 scripts, 127 stdout
dumps), so docstrings referring to files like `research/measure_power_conditional.py` won't
resolve — those existed and produced the numbers quoted. Everything else here runs.

## Contents

1. [The game, in one page](#1-the-game-in-one-page)
2. [Where the money actually is](#2-where-the-money-actually-is)
3. [The maths I used, and why that maths](#3-the-maths-i-used-and-why-that-maths)
4. [The bot, piece by piece](#4-the-bot-piece-by-piece)
5. [What v14 added](#5-what-v14-added)
6. [How it evolved, v1 to v14](#6-how-it-evolved-v1-to-v14)
7. [The method](#7-the-method)
8. [What I got wrong](#8-what-i-got-wrong)
9. [What the numbers do and don't prove](#9-what-the-numbers-do-and-dont-prove)
10. [What I'd try next](#10-what-id-try-next)
11. [Running it](#11-running-it)

## 1. The game, in one page

Two players, 40 coins of ±1, split 20/20. Nobody sees the other side's coins. `S` is the sum of
all 40 — everything settles against it, and **neither player ever learns it**. A deal is 5
rounds: reveal 4 of your own coins → blind sealed-bid auction for one randomly drawn power →
6-turn negotiation → one contract. Five contracts settle at once; PnL is zero-sum and the
engine asserts it sums to zero.

Constants that matter (`game_config.py`): `N_COINS` 40 / `N_PRIVATE` 20 · `REVEAL_PER_ROUND` 4
· `TE_BUDGET` 24 (auction currency, per deal) · `TE_SALVAGE` 0.08 (value of unspent TE
*advantage*) · `N_TURNS` 6 · `MIN_REDUCTION` 1 · `FORCED_FILL_FEE` 2.0 · `MAKER_OBLIGATION` 3.0
(call it λ) · `WIDTH_PREMIUM` 0.22 per tick of opening width above the floor.

**The auction.** First price — higher bid wins and pays *its own bid*. Ties are a coin flip and
the winner still pays. The trap: if your bids total more than `obs.te_mine`, **all of your bids
that round become zero.** Not scaled down. The `starter_bot.py` docstring says "scaled down
proportionally" and it's stale — the rulebook and `engine.py` both say zeroed, so I clamp the
vector myself. Losing a round's auction to an arithmetic slip is a stupid way to lose points.

**The negotiation.** The Maker opens two-sided, width in `[final_cap(r), spread_cap(r)]`. The
naming is backwards from what you'd guess: **`final_cap` is the floor**, `spread_cap` the
ceiling. Counters must shrink the spread by ≥1 but are never *forced* below `final_cap`. If
nobody accepts by turn 6 the contract forces at the midpoint, and whoever countered last goes
short and pays the fee.

**The powers.** `FORESIGHT` (see 16 of their revealed coins) · `TRICK_ROOM` (shift a forced
fill 3 ticks) · `SUBSTITUTE` (cap your loss at 2 this round) · `STEALTH_ROCK` (persistent
2-tick shift, once per deal, rounds 1–4) · `TRANSFORM` (the *option* to swap hands, once per
deal, rounds 1–3).

## 2. Where the money actually is

I guessed at this for four versions. The answer was sitting in a comment in `game_config.py`
(~line 128), where the organisers explain choosing 6 turns over 4:

```
    N_TURNS   auction axis   reading axis   width axis
          4         +136.5         +10.6        +22.1
          6          +77.3         +24.6        +31.6
```

At the settings actually being played, **the auction is worth about three times as much as
reading the opponent's quote.** That table redirected the whole project. Read the config file's
*comments*, not just its constants — the organisers explain their own balance decisions in
there, and those explanations tell you where the leverage is.

## 3. The maths I used, and why that maths

None of it is advanced — first-year probability, one Lagrange multiplier, and one observation
about even numbers. The hard part was never the maths. It was noticing which line of the
rulebook *was* a maths problem.

### 3.1 The one idea it all rests on

This is not a "predict the number" problem. You never learn `S`. What you have is a
**settlement formula** — a short piece of arithmetic in `engine.py` that turns your choices
into PnL, with a handful of branches. So the method is always: write `E[PnL]` as a function of
the one thing you control, then differentiate it, bound it, or list its branches, and do what
the answer says. The recurring trigger was *find a place in `engine.py` where a number is
computed from something I choose.*

### 3.2 Branch census, then a first-order condition

Law of total expectation: when the payoff is piecewise you can't differentiate it directly, so
weight each branch by its probability first, then set the derivative to zero. Used for the
Maker's quote centre (§4.2). I was stuck on where to put the centre because I didn't know which
*side* of the trade I'd end up on. So I stopped being clever and listed every way a round can
end — they buy, they sell, it forces — and asked which side I'm on in each. Three lines, and
the answer (long in two of the three) was immediate. I'd been going in circles for an hour
before that. The FOC then gives `dEV/dμ = 2·p_buy − 1 = 0`, so `p_buy = 1/2`. Why not something
fancier? The branches are finite and enumerable. No reason to model a distribution when you can
count.

**Caveat:** an FOC finds a *stationary point*, not necessarily a maximum, and it assumes the
opponent stands still while I move. Neither is guaranteed — so I swept the skew afterwards and
the measured optimum landed on the derived point. **Derive it, then confirm it. An unconfirmed
derivation is a hypothesis.**

### 3.3 A Lagrange multiplier for the TE budget

Maximise `Σ E[value] − λ(Σ bids − budget)`, where λ is the marginal value of one TE, then pick
λ so the budget clears. Used for pacing bids across the 5 rounds. I had 24 TE, five rounds, no
idea how to split it. The naive answer is a fifth per round, but that ignores that round 3
might offer `FORESIGHT` and round 5 nothing worth having. Phrase it as "a shared budget across
time" and it's a textbook multiplier problem. Why not a heuristic? The heuristic has a knob and
the multiplier doesn't: substituting λ back, the **shade cancels out entirely** and I'm left
with `te × v / (v + future)` — no free parameter at all. That's the whole argument. A tunable
pacing constant is one more thing I'd have overfitted to my own bots. Control I ran anyway:
value-weighted pacing beats flat `te/(rounds left)` by only +0.99 SUM, inside the error bar, so
most of the gain is "pace at all", not "pace cleverly".

### 3.4 Auction theory — but only the dominance half

The rules say *first-price sealed bid, pay your own bid, ties coin-flipped* — a named object
with known results. I used exactly two of them, deliberately.

**(a) You must shade.** Bidding true value wins the item at exactly what it's worth — zero
surplus by construction. The optimal shade depends on the distribution of the other bidder's
value, which I don't know, so I used 0.60 from the provided `adaptive_bidder.py` (which the
organisers ship and allow). Its own docstring notes the basin is broad — 0.55 to 0.65 all
behave the same, and a flat optimum is a good reason to stop thinking about something.

**(b) `te_theirs + 1` weakly dominates.** They can't bid above `te_theirs`, and a tie is a coin
flip the winner still pays for. So `te_theirs + 1` wins outright and every bid above it has
*identical* win probability at a worse price.

I trust (b) far more than (a): (a) is an **equilibrium** argument, assuming something about how
they bid, while (b) is a **dominance** argument that holds whatever they do. Against hidden
opponents, dominance arguments are the only safe ones — every time I could get a result that
way instead, I did.

### 3.5 Information bounds instead of fitted parameters

Rather than estimating how much the opponent knows, bound it combinatorially. Used for
`_self_weight` (§4.1). I already had a version using a flat `SELF_WEIGHT = 0.75` found by
sweeping. It worked, but I couldn't answer "why 0.75?" and that bothered me. So I asked what
the number was *for* — it's "how much of my public information has the opponent already priced
in?" That has an exact ceiling: their round-`r` opening quote is spoken before my round-`r`
reveal, so it reflects at most `4(r−1)` of my `4r` coins. The fraction is `(r−1)/r`. No data
needed.

The bound also makes a prediction the fitted version doesn't — it forces `w(1) = 1.0` exactly,
because before I've spoken there is nothing to discount, while a flat 0.75 discounts round 1
for no reason. Tested, the derived form beat the fitted one on the three opponents I hadn't
written. **A derived parameter comes with a shape, and the shape is checkable. A fitted
parameter is just a number.**

### 3.6 Parity — the cheapest maths in the file

`S` is a sum of 40 values of ±1. Flip one coin and `S` moves by 2. Start from all `+1` (`S =
40`) and you can never leave the even integers. **`S` is always even.** So the support of `S`
is a lattice of spacing 2, and a quote with an odd bid wastes an endpoint on a value `S` can't
take — while the obligation charges me for the full width regardless. Snap the bid to even: `lo
= 2 * int(round((v - w/2.0) / 2.0))`. Found by writing out a tiny example by hand instead of
trusting intuition. Five minutes, +2.9 SUM, improved every column including the worst-case
adversary. There is always one of these. Look for it.

### 3.7 Monte Carlo difference estimation

I want `E[PnL | power granted] − E[PnL | not granted]`. No closed form exists, so simulate both
on the *same* deals and difference. This produced the 25 numbers in `POWER_VALUES`. Two things
make it work: **common random numbers** (identical coin draws with and without the grant — the
hand draw is by far the biggest variance source and differencing paired runs cancels it) and
**mirroring** (both seats on the same coins, averaged). Without them the signal is buried.

**The subtlety that cost me a version:** this is a *conditional* expectation — conditional on
the power, the round, **and my own policy**. v4 inherited `adaptive_bidder`'s table, measured
against *that bot's* policy. Re-measured against mine (v12), the table was worth +6.4 SUM with
the pacing rule and **−15 SUM without it.** They aren't separable; tested one at a time both
look like noise.

**Sanity check:** the values must decay in a direction the rules force. `STEALTH_ROCK` is
persistent, so it must be worth less the later you get it and exactly zero in round 5.
Measured: 3.14 → 2.11 → 1.26 → 0.81 → 0.00. If your table doesn't reproduce a shape the rules
force, the measurement is broken.

### 3.8 Error bars, and minimax rather than mean-maximising

Every headline number here is 8 seeds × `n_deals=250` mirrored, per opponent, with the standard
error reported; the pool total has SE ≈ 0.9. That one number makes the rest of the document
decidable — it's why a −0.16 regression is noise and a −2.75 regression is real, and why v15's
−0.033/deal is a null rather than a loss. **Without an error bar, "it improved" isn't a claim,
it's a vibe.**

And the thing to maximise isn't the mean. The tournament is a round robin against bots I've
never seen, while 13 of my 23 test opponents are bots I wrote — so maximising the mean against
a field I invented rewards whatever exploits my own blind spots. Worst-column survives being
wrong about who turns up. Concretely: `step = 1.0` scored +5.9 pool SUM better than what I
shipped, with a worse worst column and a falling honest column. I took the smaller number.

### 3.9 Where my maths is weakest

The blending in `_opponent_estimate` is the least principled thing in the bot. With both a
`FORESIGHT` sample and a quote-derived anchor I combine them 50/50. The right answer is
**inverse-variance weighting** — weight each estimate by its precision. I couldn't derive the
two variances cleanly in the time I had (the anchor's variance depends on the opponent's
policy, which is exactly what I don't know), so I used an even split, the least-committal
choice when you don't know. It works, but it isn't derived, and by my own standard in §7 that's
the weakest joint in the file.

## 4. The bot, piece by piece

### 4.1 Estimating S

```python
value = self_weight(r) * k_mine + opponent_estimate
```

**Why my own coins get less than full weight.** `k_mine` is a fact, so why discount it? Because
I'm not using it to *know* `S` — I'm using it to price against an opponent who also knows part
of it. My revealed coins are public. If they've seen my first 8 and I centre on all 12, the
part they've already priced in gives me no edge. The question isn't "what do I know" but "what
do I know that they don't". Hence the bound from §3.5: `return 1.0 - READ_QUALITY * (r - 1) /
r`.

**Reading their quote.** Their *opening* quote centre estimates their hand — only the opening
one, because later counters are clamped inside my range and just echo my own value back at me.
One correction: if *they* hold `FORESIGHT`, their centre is contaminated by something I know
exactly — my own `k_mine`, scaled by how much of my reveal they saw. `FORESIGHT` shows 16 coins
and my reveal is `4r ≤ 16` in rounds 1–4, so it covers everything and subtracts straight back
out (`raw -= obs.k_mine * frac`). I read the 16 from `config.POWERS["FORESIGHT"]["magnitude"]`
rather than typing it, and the same for every constant — costs nothing, survives a config
tweak.

### 4.2 The quote

**Width: always the floor.** At settlement the opening quote is scored

```
straddled:      Taker pays Maker  λ(1 − p_w)
not straddled:  Maker pays Taker  λ · p_w
always:         Maker pays Taker  0.22 · (w − floor)
```

with `p_w = config.straddle_prob(r, w)`. Quote honestly and your true straddle rate **is**
`p_w`, so `E[obligation] = p_w·λ(1−p_w) − (1−p_w)·λ·p_w = 0`. Zero, at **any** width — the
obligation is a free option and doesn't push you either way. But `WIDTH_PREMIUM` is a flat
0.22/tick with nothing offsetting it, so width is a pure cost: **open at the floor, every
round.** A second reason mattered more: opening at the floor collapses `max_width`, leaving the
Taker no legal counter — only accept-buy, accept-sell or force. **A floor quote locks the
opponent out of re-pricing the round.**

**Centre: the branch census.** *They buy* → I'm short. *They sell* → I'm long. *It forces* →
only the turn-6 speaker can force, turn 6 is always the Taker, and the midpoint rule is
`last_quoter_sells`, so **I'm long** and I collect the fee. Long in two of three, so `dEV/dμ =
2p_buy − 1`, `p_buy = 1/2`, and the skew that makes them indifferent is exactly the one putting
**the ask at fair value** — half the floor:

```python
MAKER_SKEW = 0.5
v = self._value(obs) - 0.5 * w      # market becomes [v - w, v]
```

Largest single gain against the honest reference bots in the project. And when I swept the skew
to check, the measured optimum landed *on* the derived landmark. That's the difference between
a number you found and a number you understand. Parity (§3.6) is applied on top, for a free
+2.9 SUM.

### 4.3 The auction

The bid is the tightest of three caps, each independently correct:

```python
amt = int(v / self.config.TE_SALVAGE * SHADE)              # 1. value, shaded
amt = min(amt, int(obs.te_mine * v / (v + future)))        # 2. Lagrangian pacing
amt = min(amt, obs.te_theirs + 1, obs.te_mine)             # 3. rival cap
```

A power worth `v` ticks is worth `v / 0.08` TE; first price, so shade (§3.4a). Then budget
clearing, no free parameter (§3.3). Then weak dominance (§3.4b) — if they've burned their TE
this drops my bid to 1. `future` is computed, not assumed: one-shot powers already won are gone
from the slate (`obs.auction_log` + `config.POWERS[...]["once_per_deal"]`), and
`config.offered_powers(r)` already knows `STEALTH_ROCK` can't appear in round 5 or `TRANSFORM`
after round 3. The value table is measured, not tuned (§3.7); `FORESIGHT` is the one that
*rises* into the late rounds (2.90, 2.26, 3.94, 5.59, 4.75), because by then there's enough
revealed information for the leak to be worth something.

**TRANSFORM is not like the others.** It's the only power whose value can be negative, and the
only one where winning it and *not* using it is a real strategy. A hand of twenty `−1`s is a
**great** hand — you know exactly what you have, so you sell it. The worthless hand is the
**balanced** one summing to about zero, because it tells you nothing the prior didn't. So if my
hand is flat I want the swap and fire it (`return abs(obs.k_mine) <= FLAT_THRESHOLD`). If it's
decisive I don't want the swap — but I still want to **buy** it, to stop them taking my good
hand. That's a denial bid, scaling with how decisive my hand is and rising again if their
anchor says *their* hand is flat.

### 4.4 The negotiation

**Turn 6 is a three-way max, not an accept decision.** I got this wrong until v8. On turn 6 a
counter **is** a forced fill, so it's a choice between three priced outcomes:

```python
val_force = (mid + my_shift - their_shift) - v - FORCED_FILL_FEE
if val_force >= edge_buy and val_force >= edge_sell:
    return ("COUNTER", ask, ask)          # deliberately force
return "ACCEPT_BUY" if edge_buy >= edge_sell else "ACCEPT_SELL"
```

The shifts come from whoever holds `TRICK_ROOM` / `STEALTH_ROCK`, netted off. And there is **no
accept threshold** on turn 6 — a threshold answers "accept, or keep quoting?" and at turn 6
there's no keep-quoting option left to weigh. Removing it gained +5.23 SUM and improved *every*
opponent, which is the signature of a bug fix rather than a tuning win.

**The accept threshold scales with width.** On turns 2–5 accepting costs you the option to keep
negotiating, worth roughly the half-spread — because whoever accepts pays the other side `w/2`.
So `thresh = ACCEPT_FLAT + ACCEPT_WIDTH_COEF * (ask - bid)/2`, minus `SUBSTITUTE_RELIEF` when I
hold `SUBSTITUTE` and my downside is capped. +6.4 SUM over the flat version.

**Counters go wide and centred.** Biggest single jump of the project (+12.6 SUM, beat the
previous version against all 13 pool opponents). I'd assumed the lockout logic applied to
counters too — shrink to the floor, deny them room. It measures **worse**: +98.29 against
+110.24. A *counter* pays no `WIDTH_PREMIUM` (charged on the opening only) and whoever accepts
pays me `w/2`, so the half-spread beats the lockout and the right move is the **widest legal**
range. Two rules, opposite directions, both correct, because the settlement formula treats
openings and counters differently.

## 5. What v14 added

Everything above is v13. The one change that made v14 came from looking at my own quote from
the other side of the market.

At skew 0.5 and width `w`, my market is `[v − w, v]`. They **buy** at ask `= v` → my edge is
**0**; they **sell** at bid `= v − w` → my edge is **w**. I'd derived the skew to price the
*force* branch and in doing so quoted the buy side at exactly zero edge. Every version from v11
to v13 was selling at fair value to anybody willing to lift it. That's the right price against
a counterparty who picks its side by value — it's the indifference point, which is *why* `p_buy
= 1/2` is a stationary point at all. It's the wrong price against one that just takes whatever
it's shown, and plenty of bots do exactly that.

**They publish which one they are, and the engine hands you the record.** `obs.contracts`
carries `forced`, `maker_seat` and `long_seat` for every round played. Restrict to rounds where
*I* made the market and it wasn't forced: there they faced a price I set with no counter
available (because I always open at the floor), and they chose a side. `long_seat` records
which, giving `lean = (bought − sold) / crossed`.

And **it needs no new constant.** `MAKER_SKEW = 0.5` isn't neutral — it's the answer for the
two branches that leave me long, so it's already *one step of skew in the "they're a seller"
direction*. Once `lean` says which side they're actually on, the same step interpolates: `skew
= MAKER_SKEW * (1.0 - lean)`.

| `lean` | meaning | skew | market |
|---|---|---|---|
| −1 | revealed seller | 1.0 | `[v − 3w/2, v − w/2]` |
| 0 | no read yet | 0.5 | `[v − w, v]` ← v13 |
| +1 | revealed buyer | 0.0 | `[v − w/2, v + w/2]` |

The `lean = +1` endpoint lands on a second landmark independently: skew 0 is the **centred**
quote, which is also where the obligation's straddle charge stops costing anything. Two
unrelated quantities agreeing on one position was the best sign I had that it wasn't a
coincidence. **Downside is bounded by construction** — every configuration quotes one side
`w/2` better than the other, so an opponent who always takes the better side is indifferent to
which they face, and buying once to induce the flip just leaves them facing `[v − w/2, v +
w/2]` where selling earns the same zero it earned before. **And no state:** `lean` is
recomputed from `obs.contracts` every call.

| Version | POOL15 | REF-3 | FIELD8 | | step | pool SUM | REF-3 | hold-out | worst |
|---|---|---|---|---|---|---|---|---|---|
| qs_v13 | +124.36 | +34.29 | +44.70 | | 0 (v13) | +169.06 | +34.29 | +44.70 | — |
| **qs_v14** | **+131.90** | **+35.17** | **+50.04** | | **0.5 ← shipped** | **+181.94** | **+35.17** | **+50.04** | **−0.16** |
| | | | | | 1.0 | +187.86 | +34.84 | +52.08 | −0.64 |
| | | | | | 1.5 | +183.63 | +33.96 | +49.48 | −1.19 |
| | | | | | 3.0 | +188.38 | +33.12 | +48.00 | −5.96 |

21 of 23 opponents improve, 2 flat, worst regression −0.16; the two hardest matchups in the
project were the proportionally largest gainers (+59%, +62%). On the right-hand table the pool
total climbs to +188 while REF-3 — the only three opponents I didn't write — falls
monotonically past 0.5. **Total rising while the honest column falls is the signature of
fitting to your own fixtures.** 0.5 is the REF-3 peak, the only row whose worst column is
inside noise, and the only one reusing a constant the file already had. I left ~+6.4 pool SUM
on the table on purpose, and I'd do it again.

## 6. How it evolved, v1 to v14

Full history is in `strategies/` — I never deleted a version, including the losers. That
mattered twice, when I needed to check whether an idea had already been tried.

| v | Change | Outcome |
|---|---|---|
| v1 | Architecture from `adaptive_bidder.py`, my own valuation | Leaderboard **+83.64** (as v3) |
| v2 | TE-relative bid shade, grid-searched | **Rejected** — no effect |
| v4 | Trade filter — don't accept marginal edges | +0.61/deal |
| v5 | Fully re-derived power table, never fire TRANSFORM | **Rejected** — §8.1 |
| v6 | v4 + only the surviving rows of v5's table | Leaderboard **+88.77** |
| v7 | Counters go wide and centred | **+12.6 SUM**, biggest jump |
| v8 | Clean turn-6 three-way max; width-scaled threshold | +5.2 then +6.4 SUM |
| v9 | Self-weight, flat 0.75, grid-searched | Superseded — worked, but fitted |
| v10 | Same idea, **derived** from an information bound | Better on REF-3 than the fitted form |
| — | *engine re-patched; opening quotes gained a floor; earlier numbers void* | |
| v11 | Maker skew from the branch census; parity; rival cap | **+10.5 SUM** |
| v12 | Auction rebuilt: measured table + Lagrangian pacing | +123.31 pool |
| v13 | Derived TRANSFORM row, performance-neutral | +124.36 |
| **v14** | **Revealed-side quote** | **+131.90 — submitted** |
| v15 | Self-weight graded by provenance | **Rejected** — measured null, §8.4 |

**The engine was re-patched mid-competition.** Opening quotes gained a floor and
`WIDTH_PREMIUM` started being charged differently. Every number from v1–v10 became meaningless
overnight, and the skew derivation in §4.2 only exists *because* of the patch. Re-pull the
repo, read the diff, re-derive anything from the old spec.

**The leaderboard breakdown was the single most valuable measurement.** When v6 scored I got a
per-opponent split against the 10 hidden bots: `raw_bid_sniper` +154.80 (bids unshaded, my
shade crushes it), `obligation_harvester` +91.23 (one of my *best*), then
`forced_fill_engineer` +76.27, `foresight_deflation` +74.27, `min_counter_squeeze` +68.93,
`shift_power_camper` +68.64. The four worst are all **forcing/width** archetypes; the one
quote-games archetype was among my strongest. My test pool then had exactly **one** forcing bot
in it — structurally blind to what was actually beating me. So I wrote five replicas from
nothing but their names (`test_opponents/`), and the whole v7/v8 rework came out of that. For
calibration, the shipped baselines score −32, −40 and −66 against those ten: negative is
normal, they're deliberately strong.

## 7. The method

If you take one thing from this file, take this section. The strategy is specific to Divided
Oracle. The method isn't.

**Derive parameters, don't grid-search them.** The record isn't subtle:

| Origin | Change | Result |
|---|---|---|
| Derived | v7 counter width + centre | +12.6 SUM, t = 14.3, beat prior version everywhere |
| Derived | v10 self-weight from an information bound | beat the fitted version on the honest column |
| Derived | v11 Maker skew from branch census | +10.5 SUM, optimum landed *on* the landmark |
| Derived | v11 parity / v12 Lagrangian pacing | +2.9 SUM free; shade cancels — **no free parameter** |
| **Grid-searched** | v2 TE-relative shade | rejected, no effect |
| **Grid-searched** | v5 power table | rejected, non-transitivity trap |
| **Grid-searched** | v9 flat self-weight | superseded, fitted to my own fixtures |

Every large, robust win came from reading `engine.py` / `game_config.py` and working out what
the rules imply. Every sweep found nothing, found noise, or found something fitted to fixtures
I'd invented. There's a practical reason on top of the philosophical one: **tournament
opponents are hidden.** A parameter tuned against bots you wrote is tuned against your own
imagination. A parameter derived from the settlement formula is true against *any* opponent,
because that formula is what everyone plays under.

**Split your pool into "real" and "mine".** Every report carried two columns: **REF-3**
(`naive_ev`, `rational`, `adaptive_bidder` — the only opponents whose behaviour isn't my guess)
and **REPLICA-5** (bots I wrote from the leaderboard's opponent names). *If a change lifts
REPLICA-5 while REF-3 stays flat, it's fitted to fiction.* That column exposed v9's constant
and made me turn down the bigger step in §5. Cheapest overfitting detector I know. Later I
added **FIELD8**, a hold-out of real entrant bots I never tuned against and only used to
confirm decisions already made — the moment you tune against a hold-out it stops being one.

**Run an inverted control on every derivation.** This saved me from shipping something wrong. I
had a "shrink-side" rule with a clean derivation *and* a monotone +5.03 REF-3 gain. Then I ran
it with the sign flipped — and the inverted version *also* beat the baseline. So the real
mechanism was "pin the counter to an edge", not "pin it to the *right* edge"; my derivation was
decoration on an effect it didn't explain. Without the control it would have shipped and I'd
have believed a false story about why my bot worked. Same control on v14's signal: inverting it
collapsed +181.94 to +139.26, strongly signed. That's the only reason I trusted it.

**Write the acceptance rule down before you look.** For v14 I fixed the gate first: *adopt only
if REF-3 and the hold-out both improve and no single opponent regresses by more than 1.0.*
That's what let me turn down `step = 1.0`, which scored +5.9 better. A rule decided after
seeing the numbers isn't a rule, it's a rationalisation.

**Be suspicious of identical numbers.** I once tested a channel across 10 settings and got
**bit-identical** results every time. I nearly logged it as "no effect" — it was a dead code
path behind a condition that could never be satisfied, so the variant had never run. Verify a
change altered behaviour before believing it made none.

**Gate against the last version with a real score.** If a candidate beats your last
leaderboard-scored version against *every* opponent individually, that proven score is a floor
and shipping is free. v10 passed that against v6 (margins +0.10 to +6.53).

## 8. What I got wrong

**8.1 The v5 trap — winning head-to-head means nothing.** v5 beat v4 head-to-head by
**+1.89/deal**. Convincing margin, big sample, nearly shipped it. Then I checked the three
reference bots: v5 summed **+21.75** against v4's **+26.04**. It was *worse* against everything
that mattered. Bot performance is **not transitive** — A beats B, B beats C, C beats A is
completely normal here. The tournament is a round robin against hidden opponents, so what you
maximise is your score against a *diverse field*, not against your own previous version.
Head-to-head is a diagnostic, never a decision criterion. v6 kept only the parts of v5 that
survived the field test.

**8.2 A proof that was wrong because I forgot the opponent moves.** I argued: with the range at
the floor, turn 6's options `{buy, sell, force}` strictly contain turn 2's `{buy, sell,
counter}`, so waiting is weakly dominant — never accept early. Clean dominance argument. It
measured **−2.77**, because the proof ignores that **the opponent acts on turns 3 and 5**:
waiting doesn't preserve my option set, it hands them two chances to accept on their own terms
first. A dominance argument over an interval is only valid if the other player has no move
inside it.

**8.3 Solving the wrong problem for four versions.** v7 through v11 were all negotiation work,
while the `game_config.py` comment in §2 said the auction axis was worth three times as much. I
ground on the smaller number because that's where my first idea happened to land.

**8.4 v15 — a correct derivation that measured nothing.** v15 refined `_self_weight` so the
discount was graded by how the information got out. The derivation was, as far as I can tell,
right. It measured a **null**: −0.033/deal head-to-head, pool +130.81 vs +131.90, hold-out
+49.38 vs +50.04. I kept v14 — not because v15 is wrong, but because shipping the version with
the better hold-out when the difference is inside noise is the conservative call. **A correct
argument is a reason to test something, not a reason to ship it.**

**8.5 Four things v14 could have had.** Each posted a better pool total than what I shipped.
Each has a control that killed it:

| idea | best number | why it died |
|---|---|---|
| Treat the side signal as information about `S` | +168.75 | Flat vs the +169.06 baseline, and it *subtracts* when combined with the pricing form |
| Count rounds *they* made the market | +167.52 | **Below baseline on its own.** An acceptance in their Maker round is a decision about a counter *I* priced — not evidence about them |
| Widen above the floor on detection | +185.61 | Hold-out fell, one adversary regressed −1.76 |
| Trap the price low against pure forcers | +187.18, REF-3 +35.70 | **Regresses `always_force` by −2.75** — loses to the exact archetype its derivation targets |

The last is clearest. Best pair of numbers I measured all round. But a mechanism that loses to
the archetype it was designed for isn't understood well enough to ship. The reason is visible
in the engine once you look: the obligation charges `p_w` for the width you *quoted* while
paying out only on an actual straddle, so a wide quote pushed off-centre pays `λ·p_w` with
almost no chance of collecting.

## 9. What the numbers do and don't prove

**Solid:** v14 beats v13 across 23 opponents, 8 seeds, n=250 mirrored, 21 improving, worst
regression −0.16. Self-mirror exactly +0.000000000, so no seat bias. `--isolate` bit-identical
to normal play, deal by deal. Zero warnings, clamps, time violations or forfeits over ~291,000
calls. 0.0049 ms average against a 2 ms budget, 0.36 ms worst against a 50 ms limit.
`--validate` ACCEPTED. One import: `random`.

**Not solid:**

- **13 of my 23 test opponents are bots I wrote.** They're my model of the field, not the field
  — which is why REF-3 and FIELD8 are reported separately, and why the headline pool number is
  the least trustworthy figure here. The real tournament opponents are hidden; I have exactly
  one honest datapoint about them, v6's per-opponent leaderboard split.
- Leaderboard scores are **per match** (20 deals); my local numbers are **per deal**. Don't
  compare directly — v14's ~+12.9/deal is roughly +258/match.
- I measured a ceiling: the best single fixed policy across my 23 opponents scores +175.76
  while a per-opponent oracle scores +296.96, so there's about **+121 of headroom** for any bot
  that can actually identify who it's playing. v14 captures roughly a tenth of it — the
  detector needs a completed Maker round before it fires, so it's live in at most 2 of 5
  rounds. That's the binding constraint.

## 10. What I'd try next

1. **Accept/decline history as inequality constraints.** v14's opponent model reads a *sign* —
  buy or sell, one bit per round — and throws away the price. A trade at price `p` implies
  their value crossed `p` by at least their own threshold, so every completed contract in
  `obs.contracts` is an inequality on their hand. Accumulate those and you have a posterior,
  not a sign. That's where most of the +121 is.
2. **Width against the FORESIGHT obligation edge.** `straddle_prob`'s docstring says the
  obligation always scores against the *default* `unseen`, so a Maker holding `FORESIGHT` has a
  true straddle rate higher than the `p_w` they're charged and the difference is free money. I
  collect it passively but never widen to collect more.
3. **Getting the detector live earlier.** Anything producing a usable read in round 1 or 2 is
  worth more than any refinement to the pricing.

## 11. Running it

Python 3.10+, no third-party packages ever. Submissions may import only `math`, `random`,
`statistics`, `collections`, `heapq`, `bisect`, `itertools`, `functools`, `typing`.

```bash
# duel; swap bot2 for rational.py / adaptive_bidder.py, or anything in test_opponents/
python backtester.py --bot1 strategies/qs_v14.py --bot2 strategies/naive_ev.py

# would it be accepted? does it behave identically under tournament isolation?
python backtester.py --validate strategies/qs_v14.py
python backtester.py --bot1 strategies/qs_v14.py --bot2 strategies/rational.py --isolate
```

The flag is `--n_deals`, not `--deals`. A different score under `--isolate` means you're
relying on something the tournament takes away — state carried between deals, a slow call, or a
module-level cache.

| Path | |
|---|---|
| `strategies/qs_v14.py` | **the submission** |
| `strategies/qs_v1.py … qs_v15.py` | full history, nothing deleted; every docstring explains its own change *and what it rejected* |
| `strategies/qs_v13.py` | the fallback — audited, submittable, performance-neutral to v12 |
| `test_opponents/` | 12 adversaries I wrote, 5 of them replicas of the leaderboard archetypes beating me |
| everything else | the organisers' harness, unmodified |

---

The most useful hour I spent on this was reading `engine.py` and `game_config.py` end to end,
comments included, with no intention of writing code. Every derivation in §3 and §4 came out of
that hour. The backtests only ever confirmed or refuted things I'd already worked out on paper
— they never found anything on their own.

Good luck.
