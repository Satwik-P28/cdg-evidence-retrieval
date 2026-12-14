# Independent review rv182-b — CDG-ROUTE-001, bounded negative

Second review of PR #182, branch `research/cdg-route-001`, head
`d679f29b0412095f9429fe14e475d7038e45b70f`, base `main` at
`f3c89b8942f1388f56de2e194100db8167218462`. The first review of this PR is the
one the record calls review rv182; this file is the follow-up, so it is labelled
rv182-b.

**Verdict: ACCEPT WITH CHANGES.** One blocker (B1) remains. The bounded negative
may be retained, but the `NEGATIVE-BASELINE` label at this head is decided by a
charge the fitted route does not need, and the record must say so or refit.

Status of this review: independent and read-only. I did not write to the branch,
I did not edit the author's files, I did not merge or force-push, and I spent
nothing. I ran no measurement and no paid API. I recomputed the record's
arithmetic from the committed evidence with my own verifier and I replayed the
author's `router.py` in a scratch copy. Neither scratch file is part of this PR.

## 1. The head, and what is in the diff

| item | value |
|---|---|
| head SHA | `d679f29b0412095f9429fe14e475d7038e45b70f` |
| head branch | `research/cdg-route-001` |
| PR | #182, open, **draft**, base `main` |
| commits on the branch | 5 route commits on base `d7392d8` |
| files in `research/cdg-route-001/` | 11 added, 0 modified, 0 deleted (+12,639) |
| whole PR diff | 38 files: these 11, plus 27 from the stacked CDG-COST-002 branch |
| repair commits | `9dd4db5` (amendment 2), `d679f29` (corrected result) |

This review covers only `research/cdg-route-001/`. I did not review PR #181's
record, and I do not treat its open gate as passed. The branch modifies nothing
outside `research/cdg-route-001/`: `git diff d7392d8..d679f29` lists exactly the
11 files below.

| file | git blob | sha256 (from `HASHES.txt`, re-checked) |
|---|---|---|
| `FROZEN.json` | `e5e1fd2` | `f23c968d…e1e1` |
| `PRIOR-ART.md` | `d16ca54` | `d9f4eff4…f6cdb` |
| `PROTOCOL.md` | `d900302` | `b2fbdd50…9c18` |
| `PROTOCOL-AMENDMENT-1.md` | `6bf69b0` | `45498e47…68d1` |
| `PROTOCOL-AMENDMENT-2.md` | `eeba8e8` | `8a86ea61…9f5b` |
| `REPORT.md` | `ba193d5` | `b7ea9fe8…1ee0` |
| `pilot_decisions.py` | `cad4288` | `833c4716…d4eb` |
| `router.py` | `ff059ce` | `c6b10734…682c` |
| `results/decision-cost.json` | `eaea84c` | `373ce009…1b9f` |
| `results/routing.json` | `02d3f08` | `da6d71f8…b3b9` |
| `HASHES.txt` | `7d594d4` | `ddcb46d8…f2fe` (in the commit message) |

## 2. What I did

* I extracted the head to a scratch tree and ran `sha256sum -c HASHES.txt`:
  **10 of 10 files OK**, exit 0. `HASHES.txt`'s own digest matches the message of
  `d679f29` (`ddcb46d8a2a6…17f2fe`), so nothing is self-referential.
* I wrote an independent verifier (`verify.py`, not committed) that reads only
  the six published `cost-r*.json` files and the pilot file. It rebuilds all
  1,080 decision units, re-implements the seven comparators, the two charging
  rules, the leave-one-class-out fits and the two report items **without
  importing or calling the author's code**, and prints every number against
  `results/routing.json` and against the tables in `REPORT.md`. It reports
  **no mismatch**.
* I replayed `python3 research/cdg-route-001/router.py` twice in a clean
  extraction of the head. Both runs exited 0 and wrote a `routing.json` with
  sha256 `da6d71f8e324…b3b9` — byte-identical to each other and to the committed
  file. `router.py` performs no timing, so this is a replay, not a new
  measurement.
* I checked the frozen digests against `FROZEN.json`, the git blob identity of
  every frozen file across the five commits, and the commit order of the two
  repair commits.
* I checked the lineage of the evidence: the branch's base `d7392d8` is an
  ancestor of PR #181's current head `6dc8125`, and the six `cost-r*.json` files
  and `setup.json` are byte-identical at both. `cost-model.json` did change
  there, but `router.py` does not read it. So PR #181 moving on does not
  invalidate these numbers. (This is a lineage check, not a review of #181.)
* I read the product code for two factual claims the record makes: that the
  merged manifest does not record frame bytes, and that `frame_read` is fixed at
  engine construction. Both hold (`cdg/engine.py:1516-1521` writes a frame-index
  entry of format, digest, bytes and block records only; `frame_read` is a
  constructor argument at `:236`/`:304`).
* I did **not** run the pilot, take any new timing, or open any paid API.

## 3. Recomputed: regret for the seven comparators, both profiles

Rule A, oracle reference, 540 units per profile. My independent computation is
shown beside the committed file and the report.

| profile | comparator | my total µs | record µs | units | wrong (mine/record) | decision cost µs |
|---|---|---:|---:|---:|---|---:|
| warm | `always_full` | 6,448,801.159 | 6,448,801.2 | 540 | 287/287 | 0 |
| warm | `always_partial` | 6,952.771 | 6,952.8 | 540 | 253/253 | 0 |
| warm | `selectivity_only` | 8,097.391 | 8,097.4 | 540 | 241/241 | 876.600 |
| warm | `token_count_only` | 457,484.550 | 457,484.5 | 540 | 176/176 | 1,676.580 |
| warm | `conventional_cost_model` | 84,184.447 | 84,184.4 | 540 | 208/208 | 30,201.225 |
| warm | `cdg_cheap_route` | 4,075.264 | 4,075.3 | 540 | 143/143 | 3,092.595 |
| warm | `oracle` | 0.000 | 0.0 | 540 | 0/0 | 0 |
| dropped | `always_full` | 6,521,006.428 | 6,521,006.4 | 540 | 284/284 | 0 |
| dropped | `always_partial` | 7,575.615 | 7,575.6 | 540 | 256/256 | 0 |
| dropped | `selectivity_only` | 8,890.788 | 8,890.8 | 540 | 244/244 | 1,191.990 |
| dropped | `token_count_only` | 461,124.862 | 461,124.9 | 540 | 179/179 | 1,757.535 |
| dropped | `conventional_cost_model` | 83,356.473 | 83,356.5 | 540 | 211/211 | 31,564.299 |
| dropped | `cdg_cheap_route` | 4,002.179 | 4,002.2 | 540 | 142/142 | 3,210.768 |
| dropped | `oracle` | 0.000 | 0.0 | 540 | 0/0 | 0 |

* Unit counts: 540 per profile, 1,080 in total, 270 per profile per cache state,
  216 per class. Every unit is decided exactly once per comparator.
* Arithmetic: I checked the decomposition `R = C_decision + Δ·1[wrong]` on every
  unit of every comparator. Maximum deviation from the closed form:
  **7.3 × 10⁻¹² µs**.
* Rule B reproduces too: warm `selectivity_only` 51,608.3,
  `conventional_cost_model` 98,370.7, `cdg_cheap_route` 4,075.3; dropped
  54,025.2 / 98,118.6 / 4,002.2.
* State and class splits reproduce: cold `always_partial` 3,557.9 vs route
  4,333.8; resident `always_full` 456.2 vs route 3,743.7; per-class S1…S5
  828.0 / 897.1 / 2,329.3 / 1,737.0 / 2,286.0 for the route, all equal to
  §6.3. Round-1-only reproduces §6.4 exactly (1,397.2 / 2,216.1 / 2,609.1 /
  28,212.7 / 151,860.1 / 2,165,926.4).
* The claim "best comparator that decides" holds among the frozen comparators in
  both profiles. The §6.6 rule is faster and is correctly excluded from the
  frozen set.

## 4. The E2 verdict, with both clauses and both signs

| profile | best simple baseline | baseline µs | route µs | cost µs | relative clause | absolute clause (correct sign) |
|---|---|---:|---:|---:|---|---|
| warm | `always_partial` | 6,952.771 | 4,075.264 | 3,092.595 | 6,952.8 ≤ 1.10 × 4,075.3 = **4,482.79** → **no** | gap = 6,952.771 − 4,075.264 = **2,877.507** < 3,092.595 → **FIRES** (margin −215.088) |
| dropped | `always_partial` | 7,575.615 | 4,002.179 | 3,210.768 | 7,575.6 ≤ 1.10 × 4,002.2 = **4,402.40** → **no** | gap = 7,575.615 − 4,002.179 = **3,573.436** > 3,210.768 → **does not fire** (margin +362.668) |

**The corrected sign is right.** `router.py` now computes
`absolute_gap = baseline − router` and fires when that gap is smaller than the
route's own decision cost. The inverted form, `router − baseline`, gives
**−2,877.507** and **−3,573.436**; both are smaller than the decision cost, so
the old code fired the clause in **both** profiles. The committed
`routing.json` at the earlier head `52c6103` shows exactly that
(`cheap_route_advantage_over_baseline_us`: −2,877.506 and −3,573.435, both
`E2_baseline_advantage_smaller_than_router_cost: true`). The repair is real and
it changes the scope of the negative from "both profiles" to "warm only",
which is what the equivalently corrected report now says.

The rule's meaning is also worth stating plainly, because it is what decides the
label: the absolute clause fires when the decision cost exceeds half the gross
saving (it is `gross saving = baseline − gross error`, so `baseline − route <
cost` ⇔ `cost > saving / 2`). The warm share is 51.8%, just over the line.

One arithmetic slip: the relative clause's warm threshold is printed as
"4,483.0" in §7. `1.10 × 4,075.264 = 4,482.79`, so 4,482.8. Cosmetic, and the
clause's answer is unaffected.

## 5. The decision-cost accounting

| quantity | warm (540 units) | dropped (540 units) | record |
|---|---:|---:|---|
| total | **3,092.595** | 3,210.768 | same |
| mean | **5.727** | 5.946 | same |
| median | **2.840** | 2.840 | same |
| min / max | 2.530 / 37.865 | 2.535 / 48.920 | same |
| 540 × median | 1,533.600 | 1,533.600 | same |
| bill from units with `k ≥ 100` | **58.92%** | 59.83% | 58.9 / 59.8% |
| cost / gross saving vs `always_partial` | **51.80%** (3,092.595 / 5,970.101) | 47.33% (3,210.768 / 6,784.203) | 51.8 / 47.3% |
| cost / the route's own final regret | **75.89%** (3,092.595 / 4,075.264) | 80.23% (3,210.768 / 4,002.179) | 75.9 / 80.2% |

The two shares are separated correctly and each denominator is stated. The
reconciliation of median, mean and total in §6.1a is arithmetically sound: the
mean is 3.4× the median because the token inspection is linear in `k`, and
58.9% of the bill comes from the 100-token-and-up tail. §6.2's state split also
reconciles: cold 3,170.145 (mean 5.87) + resident 3,133.218 (mean 5.80) =
6,303.363, which is 3,092.595 + 3,210.768.

Two precision points, neither affecting a conclusion:

* §6.1a calls the total "the total of the 540 measured charges". The pilot
  measured 180 frame-level units; the 90 (class, document, level, profile,
  state) values per profile are each applied to the three rounds of their cell,
  so the 540 charges carry 180 distinct measurements (87 distinct values in
  warm, 94 in dropped after rounding-level ties). Say "the 540 charges, each a
  measured value applied to the three rounds of its cell".
* §6.2 describes the resident state as deciding a quantity of "1–4 µs". That is
  the typical case: over the 540 resident units the median `|full − partial|` is
  1.49 µs, but the 90th percentile is 103.5 µs and the maximum is 230.3 µs, and
  75.0% of units are at or below 4 µs. The sentence should say "typically 1–4 µs".

## 6. The sensitivity table at §7a

Every row reproduces, and both break-even factors are exact:

| factor | warm route µs | warm E2 | dropped route µs | dropped E2 |
|---|---:|---|---:|---|
| 0.90 | 3,766.0 | no | 3,681.1 | no |
| 0.95 | 3,920.6 | no | 3,841.6 | no |
| 1.00 | 4,075.3 | **yes** | 4,002.2 | no |
| 1.05 | 4,229.9 | yes | 4,162.7 | no |
| 1.10 | 4,384.5 | yes | 4,323.3 | yes |
| 1.25 | 4,848.4 | yes | 4,804.9 | yes |
| 1.50 | 5,621.6 | yes | 5,607.6 | yes |
| 1.75 | 6,394.7 | yes | 6,410.3 | yes |

Warm absolute break-even **0.9652**; warm relative **1.7261**; dropped absolute
**1.0565**; dropped relative **1.8985**. The warm margin is 3.48% of the
decision cost, stated as 3.5% in §7a and, correctly, again in §9.2. The record
says plainly that a decision cost 3.5% lower would leave the label not negative.
It does have one wording defect: it calls the result "undecided", but under
`PROTOCOL.md` §6 the non-firing label is `CANDIDATE_FOR_INDEPENDENT_REVIEW`, not
"undecided". The record should name that label, because a reader will act on it.

## 7. Is the two-line rule of §6.6 charged fairly?

Mostly yes, and one thing must be said aloud.

* It is charged **0.31 µs per decision, 170.5 µs over 540 warm units**
  (dropped 172.7), and nothing else. That is the measured cache-membership part
  alone, taken as its own timed call, above the pilot's 0.07 µs timer floor. The
  rule never traverses, so rule A and rule B do not differ for it. Its regret
  reproduces exactly: **1,909.3 warm / 2,448.1 dropped**, 53 and 50 wrong,
  ratios 2.134× and 1.635× the fitted route at 18.1× and 18.6× less charge.
* What the record should say: in this pilot the in-process parsed-index flag is
  **exactly** the cache state — false in all 540 cold units, true in all 540
  resident units. So the "two-line cache-aware rule" is the state-appropriate
  trivial choice, and its 1,909.3 µs is the score of *knowing the state for
  0.31 µs*. §6.2 already says the route "never wins against the state-appropriate
  trivial choice"; §6.6 should repeat that rather than present the rule as an
  independent cheap signal. The negative does not rest on §6.6, so this is a
  clarity defect, not a correctness one.
* The rule's advantage is not assumed. The fitted route would beat 1,909.3 µs
  only if its whole charge fell below **0.2997 of the measured value**
  (≈1.72 µs per unit); §8's "a manifest that carried `F`" inference is the
  hypothetical that would do it.

## 8. Fold isolation

Isolated. I re-implemented the split independently and asserted it.

* 20 fitted buckets (5 held-out classes × 2 profiles × 2 cache states). In every
  bucket the training rows come from the four other classes and the test rows
  from the held-out class; the intersection of their class sets is empty.
* Every one of the 1,080 units is decided **exactly once** per comparator, by a
  model that never saw its class. Counts: 1,080 keys, 1,080 distinct keys, for
  each of the seven comparators.
* The thresholds `θ*` and `k*` and both OLS fits are computed from the training
  bucket only. The committed folds show the fitted values per bucket, and my
  fits reproduce them (`θ*` cold 0.5239–0.5469; `k*` cold 1,997 in four folds and
  1,719 in the S5 fold).
* The decision charges are measurements, not fits, and each
  (class, document, level, profile, state) has one measured charge that serves
  the three rounds of its cell. That is not a leak, but the record should say it.
* The exploratory status is stated: `REPORT.md` §4 and `PROTOCOL.md` §4.4 both
  say the coefficients are fitted on the same published measurements they are
  scored on, and that the fold split removes only same-class leakage. I agree
  with that description, and my own verifier is subject to the same limit.

## 9. Scope of the conclusion

Bounded correctly. §11 opens "Bounded negative that stops this investigation at
this store" and then states: "It does **not** claim that routing cannot pay under
other conditions", followed by a named list — a manifest that recorded frame
bytes, a cheaper metadata access, a different rank curve, a different block size,
a different storage tier. §9 adds the authentic corpus, the two machines, the
object store, `ρ`, the two-engine deployment and novelty. I found no claim that
routing cannot pay in general, and §1, §6.6 and §8 all bound their sentences to
this store and these comparators.

One omission from the list: a **differently fitted cheap route** — one that used
the cache flag, or a wider cheap feature set — is the most obvious untested
alternative, and §6.6 measures a part of it without listing it as an open
condition. It belongs in §11's list.

## 10. Findings

### BLOCKER B1 — the fitted route is charged for inputs it does not read, and that decides the label

The record says the route's inputs are `F`, `S`, `k`, the mean token id and the
in-process cache flag (§1), and §4's comparator table and §3.3's feature list say
the same. `router.py:fit_cheap` fits:

```python
rows_full   = [1.0, log(F)]
rows_partial = [1.0, log(F), log(1 + k), mean_id / 1000]
```

`S` is never used. The cache flag is never used, and it could not be used: the
fits are per `(profile, state)`, so the flag is constant inside every bucket and
is collinear with the intercept. `PROTOCOL-AMENDMENT-1.md` §2 justifies the
charge with "the whole cheap variant, which is what its features cost". As
fitted, that sentence is not true.

The measured consequence, on committed evidence only:

| quantity | warm | dropped |
|---|---:|---:|
| cache-membership part inside the route's bill | 170.520 µs | 172.740 µs |
| as a share of the route's decision cost | **5.51%** | 5.38% |
| route's decision cost minus that part | 2,922.075 | 3,038.028 |
| route's gross error | 982.669 | 791.411 |
| route regret at that charge | 3,904.744 | 3,829.439 |
| E2 absolute gap at that charge | 3,048.027 | 3,746.176 |
| absolute clause | 3,048.0 > 2,922.1 → **does not fire** | does not fire |
| relative clause | 6,952.8 > 1.10 × 3,904.7 = 4,295.2 → does not fire | does not fire |

So 5.5% of the bill — **more than the record's own 3.5% margin** — is spent on a
test the fitted model cannot read, and removing it would leave **neither profile
firing** and the label `CANDIDATE_FOR_INDEPENDENT_REVIEW` rather than
`NEGATIVE-BASELINE`. I am not proposing that the frozen charge be changed after
the fact; I am reporting that the label at this head is decided by a bookkeeping
component that the record's own description of its mechanism rules out.

This does **not** overturn the negative. At the reduced charge the route still
loses in both states against the state-appropriate trivial choice (cold:
4,168.0 µs against `always_partial`'s 3,557.9; resident: 1,163.622 + 2,955.708 =
3,566.2 µs against `always_full`'s 456.2), and §6.6 still beats it by more than
2×. What changes is
the label the frozen rule produces and the sentence "the line closes on E2".

To clear B1, do one of these and say which:

1. **Refit the declared inputs** (a refit on committed data, not a new
   measurement), including `S`, and state that the cache flag cannot enter a
   per-state fit; re-apply E2 and restate the label. Or
2. **Keep the three-feature fit**, state that the frozen charge is a
   pre-declared **upper bound** that covers the flag it does not read, report the
   minimal-charge E2 result above as a third report item beside §7a, and stop
   claiming that the features need the whole cheap variant.

Either way, §1, §3.3, §4 and `PROTOCOL-AMENDMENT-1.md` §2 must stop listing `S`
and the cache flag as inputs of the fitted route, and the disposition must say
whether the line closes on E2 or on the state-level comparison and §6.6.

### Minor M1 — §8's "about 1,000 µs" does not reconcile

§8 says a manifest carrying `F` would take the decision to about 0.9 µs and "the
route's regret would be about 1,000 µs". With a warm gross error of 982.669 µs:
0.9 µs × 540 = 486 µs of charge gives a regret of **1,468.7**; removing only the
credited non-`stat` share (31% of 3,092.595 = 958.7) gives **1,941.4**; scaling
the whole charge by 0.9/5.727 gives **1,351.5**. None is 1,000. All three are
below the two-line rule's 1,909.3, so the inference survives; the number should
be replaced by the arithmetic it uses. This is explicitly an inference, and it
is the one item the record says is worth testing later, so it should be right.

### Minor M2 — "undecided" is not a label in the frozen protocol

§7a and §9.2 say the label would be "undecided" if the cost were 3.5% lower.
`PROTOCOL.md` §6 defines the non-firing label as
`CANDIDATE_FOR_INDEPENDENT_REVIEW`. Name it.

### Minor M3 — §6.6 must say the flag equals the cache state

As in §7 above: 540/540 false in cold, 540/540 true in resident. §6.6 presents
the rule as "reads only the in-process cache flag" without saying that in this
pilot the flag is the cache state, so the rule is the state-appropriate trivial
choice. §6.2 already says this; §6.6 should.

### Minor M4 — `θ*` range in §6.4

Committed folds give cold `θ*` of 0.5239, 0.5299 and 0.5469; §6.4 says
"0.530–0.547". The lower bound is 0.524. No conclusion depends on it.

### Minor M5 — "the total of the 540 measured charges"

See §5 above: 180 measurements, applied to 540 charges across three rounds.

### Minor M6 — resident difference "1–4 µs"

See §5 above: 75% of resident units, not all.

### Minor M7 — the relative clause's warm threshold in §7

4,482.8, not 4,483.0. Cosmetic.

### Confirmed, and worth stating

* `PROTOCOL.md` (blob `d900302`) and `PRIOR-ART.md` (blob `d16ca54`) are
  byte-identical from the freeze commit `fe258cf` to the head; so are
  `FROZEN.json` and, from their own commits, the two amendments. Nothing was
  edited after the freeze.
* `PROTOCOL-AMENDMENT-2.md` was **committed before the corrected result**:
  amendment at `9dd4db5` (21:06:54), corrected run at `d679f29` (21:08:41), and
  at `9dd4db5` `routing.json` still holds the pre-correction numbers. Its sha256
  is in `HASHES.txt` and `sha256sum -c` passes on every hashed file.
* Two runs of `router.py` at this head agree byte for byte, and both reproduce
  the committed digest.
* `HASHES.txt`'s own digest is in the commit message, not in the file.
* The record discloses that frozen `PROTOCOL.md` §9.6 still says "324 cells"
  while the committed files hold 540, and this record uses 540 everywhere in
  `REPORT.md`. I confirmed both readings.

## 11. Verdict

**ACCEPT WITH CHANGES**, for head `d679f29b0412095f9429fe14e475d7038e45b70f`.

* The measurement, the seven comparators, the two charging rules, the E2 sign,
  the cost accounting, the two shares, the sensitivity grid and the fold split
  all reproduce from the committed evidence, much of it independently of the
  author's code. The three defects the earlier review found are really fixed:
  the sign is baseline minus route, the 51.8% names the gross saving and the
  75.9% names the route's own final regret, and the median, mean and total now
  reconcile.
* One blocker remains (B1). The route is charged for an input its own fitted
  model cannot read, worth 5.5% of the bill, and that component alone decides
  whether the warm absolute clause fires. The record must either refit the
  declared inputs or declare the charge a pre-registered upper bound, report the
  minimal-charge E2 result, and stop claiming that the features cost the whole
  cheap variant. Minors M1–M7 should be fixed in the same pass.

**May the record be retained as a bounded negative? Yes — on my judgement, with
B1 cleared.** The substance of the negative does not depend on the charge: on
this store, on this synthetic family, with these measured costs, the fitted
cheap route loses to the state-appropriate trivial choice in both cache states
even when its decision is charged at the minimum its inputs require, and a
two-line rule that reads the cache flag alone beats it by more than 2× at 1/18 of
the cost. What must not survive B1 is the specific claim that the frozen rule
gives `NEGATIVE-BASELINE` on a mechanism result, when a bookkeeping component
larger than the record's own stated margin is what makes it fire. Corrected that
way, the bounded negative stands and the line at this store can close.

Not checked, and not claimed: the pilot's own timings (I did not re-measure
them), anything about an authentic corpus, and anything about PR #181's record.
