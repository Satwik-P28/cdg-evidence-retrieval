# CDG-ROUTE-001 — the cost of deciding a partial read, and why the route does not pay

Status: **negative, bounded.** The pre-declared stop condition E2 fires in the
warm profile and does not fire in the dropped profile; the frozen rule needs one
profile, so the label is `NEGATIVE-BASELINE`. Branch `research/cdg-route-001`,
base `d7392d8`, draft PR #182, which stays draft and does not bypass PR #181's
open acceptance gate. The protocol in `PROTOCOL.md` was frozen at commit
`fe258cf` (sha256
`b2fbdd50f01043da19dd1a0c575e717a7491c0535d98602358be573ecdc59c18`) before any
pilot ran and before any routing number existed. `PROTOCOL-AMENDMENT-1.md` was
committed at `713368e`, also before `router.py` ran, and
`PROTOCOL-AMENDMENT-2.md` at `9dd4db5`, before the corrected run.

This is revision 2, after review rv182. Three corrections and one withdrawal are
recorded in §1a rather than applied silently.

Markers: **LOCAL** = measured on this machine during this task. **PUBLISHED** =
read from CDG-COST-002's committed results and never regenerated. **FITTED** =
ordinary least squares or a scalar threshold fitted on training folds.
**EXPLORATORY** = a retrospective fit, not independent confirmation.

No product code, default, test or manuscript text changed. Nothing is merged.

## 1. Result in one paragraph

**No.** At this store the route cannot be decided cheaply enough to pay. On the
540 published cells as **1,080 decision units**, a fitted cheap route — `F`,
`S`, `k`, the mean token id and the in-process cache flag — chooses correctly in
**534 of 540 cold units** (6 wrong) and its total regret against an unattainable
oracle is **4,075.3 µs** warm and **4,002.2 µs** dropped, against **6,952.8 /
7,575.6** for always-partial and **6,448,801.2 / 6,521,006.4** for always-full.
So the prediction works. What does not work is its price. Deciding costs
**2.84 µs per unit at the median and 5.73 µs at the mean** (§6.1a), **3,092.6 µs**
over the warm profile, and that is **51.8% of the 5,970.1 µs of gross saving** the
route makes against always-partial: it keeps 2,877.5 µs, 48.2% of the saving.
(The same 3,092.6 µs is **75.9%** of the route's own final regret of 4,075.3 µs.
The two shares have different denominators and §6.1a says which is which.) A
two-line rule that reads only the in-process cache flag reaches **1,909.3 µs** at
0.31 µs per decision: **2.1× better than the fitted route at 1/18 of the decision
cost**. The information that would give a route a real edge, byte selectivity,
costs **16.9 µs** of side-car entries per query — **6× the whole cheap decision**
— and routing on it is worse than always-partial in both profiles.

Stop condition E2 fires **in the warm profile only**. There the route's net
advantage over the best simple baseline is 2,877.5 µs against 3,092.6 µs of
decision cost. In the dropped profile the advantage is 3,573.4 µs against
3,210.8 µs of cost, so E2 does not fire there. The frozen rule needs one profile
to trigger, so the label is `NEGATIVE-BASELINE`; **the result is a warm-profile
negative, not a negative in both profiles**, and the margin is thin (§7a). The
line closes with a negative, and §8 says which part of it is worth carrying
forward.

## 1a. Corrections at this revision (review rv182)

The consultant inspected head `52c6103` and ruled CHANGES REQUIRED. Three
corrections and one withdrawal, recorded here rather than applied silently:

| finding | what was wrong | what this revision does |
|---|---|---|
| S-B1 | `router.py` computed the E2 absolute clause as route regret minus baseline regret, which inverted its sign and made the clause fire for the wrong reason | the sign is corrected to baseline minus route, and the verdict is recomputed from the committed evidence and reported per profile (§7). The frozen rule is unchanged: this was a code defect, not a rule change |
| S-B2 | the record said the decision cost consumes 76% of the benefit | 76% is the decision cost's share of the route's **final regret**; its share of the **gross saving** is 51.8%. Both are now stated with their denominators (§6.1a) |
| S-B3 | a 2.83 µs per-query median sat beside a 3,092.6 µs total with no arithmetic between them, and the record repeated CDG-COST-002's "324 cells" | §6.1a reconciles median, mean and total; the cell count is 540 wherever this record refers to the cells it read (§9.5) |
| withdrawal | the record asserted that mixing two machines "likely understates the decision cost, which favours the routes under test" | withdrawn: the direction is plausible and unverified. The machine mixing stays a limit (§9.2), and a sensitivity to the decision cost replaces the assertion (§7a) |

`PROTOCOL-AMENDMENT-2.md`, commit `9dd4db5`, records these before the corrected
run. No stop condition, comparator, charge, cell, fold or endpoint changed.

One place still carries the old count: `PROTOCOL.md` §9.5 says "324 cells". That
file is frozen, its digest is enforced, and it is not edited; the correction is
recorded here and in §9.5 of this report, and the frozen digest still verifies.

## 2. What was asked, and what was measured

The work order asks whether CDG can predict whether authenticated partial-frame
access is profitable from cheap information available **before side-car
traversal**, keeping exact answers and the existing integrity contracts — "can it
decide the route without paying most of the overhead the decision avoids".

| stage | what this record does |
|---|---|
| A, prior art | records the consultant's screen and its ruling; does not redo it (`PRIOR-ART.md`) |
| B, maths | defines the routing regret, with `C_decision` complete, and separates pre-selection features from post-execution quantities (§3) |
| C, comparators | six comparators plus the route under test, on every unit, with the same regret (§4) |
| D, development | consumes the 540 published cells; runs **one** bounded pilot, 22.7 s of CPU, for the decision cost the record does not hold (§5) |
| E, stop | applies the frozen conditions once, and reports the negative (§7) |

No fresh confirmation experiment was run, no production code was touched, and no
new paired timing of the two read paths exists in this record.

## 3. Stage B — the regret, and what a decision may look at

### 3.1 The regret

For one decision `q`, in microseconds:

```
R(q) = C_decision(q) + C_selected(q) - min(C_full(q), C_partial(q))          (1)
```

`C_full` and `C_partial` are CDG-COST-002's measured per-query costs for that
cell and cache state. `R` therefore decomposes exactly into what the decision
costs plus what a wrong choice costs:

```
R(q) = C_decision(q) + |C_full - C_partial| . 1[wrong(q)]                    (2)
```

and the oracle — which knows both outcomes, so it must have run both — has
`R = 0`. `router.py` computes (2) implicitly and checks it against (1).

**`C_partial` is the per-query cost.** The per-frame preprocessing cost `A` that
CDG-COST-002 measured is not inside `R`: it is paid once per frame, both arms of (1)
are per query, and no route can avoid it. §6.5 reports `A/ρ` as a separate view.

### 3.2 `C_decision`, complete

Everything a decision may pay, measured (LOCAL, this machine, medians over 180
frame-level units and 200 repetitions for the cheap variant):

| component | what it does | cold state | resident state |
|---|---|---:|---:|
| metadata access | one `os.stat` on the frame path (`F`), two manifest lookups (`S`, the side-car entry), one record field (`n_tokens`) | 1.96 µs | 1.97 µs |
| token inspection | distinct-id count and id sum over the query tuple | 0.34 µs | 0.35 µs |
| cache-state check | membership of the frame digest in the parsed-index cache, and of `(digest, token id)` in the decoded-postings cache | 0.29 µs | 0.31 µs |
| **the whole cheap decision** | the three above | **2.83 µs** | **2.85 µs** |
| side-car entries | header plus every 44-byte entry: `n_blocks`, `n_distinct`, `e`, `θ` | 16.9 µs | 16.6 µs |
| side-car traversal | `_frame_index` (read the whole side-car, hash it, parse) plus `read_tokens` (one search per token id, one region per touched block) | 1,159 µs | 1,094 µs |

The timer's own floor, measured the same way around a call that does nothing, is
**0.07 µs**. The traversal median is 43× to 397× the cheap decision, by class.

### 3.3 Pre-selection features, kept separate from post-execution ones

**Cheap, and used by the route under test:** `F` (frame bytes, from `stat`), `S`
(side-car bytes, from the manifest map), `k` (distinct token ids), the query's
token ids and their mean, `ρ` (reuse, a caller counter, not measured here), and
the **in-process** cache state (two dictionary membership tests).

**Not knowable before side-car traversal, and therefore used by no cheap route:**
`θ` byte selectivity; `e` fetched blocks; the mean bytes of the fetched regions;
`n_blocks` and `n_distinct`; this query's `v_S` (side-car read, digest, header
parse); `κ·k`, the per-token binary search; the over-read `e·B − k`; the OS
page-cache residency of the frame and of the side-car — `mincore` is a syscall
that is itself a cost and `fadvise` cannot report, so a router cannot see a
dropped page cache the way it sees an in-process cache; and `A`, the per-frame
preprocessing cost, which the merged manifest does not record.

The last one matters: `F` is **not** in the merged manifest, so the cheap route
pays a `stat` for it. That `stat` is **69%** of the whole decision. This record
does not change the manifest; it measures the cost of the format as it is.

## 4. Stage C — comparators, on the same cells, with the same treatment

| id | rule | inputs | charge under rule A | charge under rule B |
|---|---|---|---|---|
| `always_full` | the full read | none | 0 | 0 |
| `always_partial` | the partial read | none | 0 | 0 |
| `selectivity_only` | partial iff `θ ≤ θ*` | `θ` (post-traversal) | 0 if partial, else entries | entries, always |
| `token_count_only` | partial iff `k ≤ k*` | `k` (cheap) | token inspection | token inspection |
| `conventional_cost_model` | argmin of CDG-COST-002 eq. (1)–(2), refitted per fold | `F`, `k`, `e` and `θ` | 0 if partial, else entries | entries, always |
| `oracle` | argmin of the measured costs | both outcomes | 0 | 0 |
| `cdg_cheap_route` | argmin of two fitted log-linear arms | `F`, `S`, `k`, mean id | the whole cheap decision | the same |

Rule A is the **reuse-aware** rule and is primary: a router that has traversed
the side-car to decide gets the parsed index back when it selects the partial
path, so that traversal is charged only when it selects the full path — the
favourable accounting for the information-bearing routers, chosen in advance.
Rule B charges it every time. Amendment 1 corrected one charge: the token-count
baseline pays the token inspection it actually performs (`PROTOCOL-AMENDMENT-1.md`),
which makes that baseline cheaper, not dearer.

Every comparator is scored on all 1,080 units. `always_full`, `always_partial`,
`selectivity_only`, `token_count_only` need no fit beyond a scalar threshold;
`conventional_cost_model` and `cdg_cheap_route` are fitted by leave-one-class-out
across the five frame-size classes, so every unit is decided by a model that never
saw its class. **This is EXPLORATORY:** the coefficients are fitted on the same
published measurements they are scored against, and the fold split removes only
same-class leakage.

## 5. Stage D — the data, and the one pilot

### 5.1 Published input (PUBLISHED, not regenerated)

Six files, `research/cdg-cost-002/results/cost-r{1,2,3}-{warm,dropped}.json`:
**540 cells**, every one `equivalent: true`, each carrying its token ids, its cold
and resident medians, its `θ`, its fetched-block count, its frame bytes and its
side-car bytes. `router.py` refuses to run if the count or any equivalence flag
differs.

### 5.2 The pilot (LOCAL): the cost of deciding

CDG-COST-002 measured `v_S` and `κ` but not a metadata lookup, a token
inspection, a cache-membership test or an entries-only read — the cells this
record needs. The pilot measures those and nothing else:

1. it rebuilds the same five-class, three-document, fifteen-frame store from the
   same generator and seed, and gets **the same 30 frame files: identical
   digests and identical byte sizes in all five classes**, so every token set and
   every frame is the published one;
2. it times the three decision variants per (class, document, level, profile,
   cache state): 180 units, 200 repetitions for the cheap variant and 5 for the
   two side-car variants;
3. it checks that the entries variant computes **the same decision**: it
   reproduces the published `blocks_fetched` on **360 of 360** units exactly, and
   `θ` within **0.0134** absolute (median deviation 0.0009; the residual is the
   frame header span, which the published `θ` includes and the entry spans do
   not).

### 5.3 Controls, all five passed

| control | condition | result |
|---|---|---|
| determinism | the same unit decides the same way twice | pass, 360/360 |
| non-vacuity, spent | the cheap median is above 0 in every unit | pass, median 2.84 µs |
| non-vacuity, positive | the traversal is at least 10× the cheap decision in every class | pass, 43× (S2) to 397× (S4) |
| null | two back-to-back cheap measurements agree within 25% | pass on every unit |
| decision identity | the entries variant reproduces the published blocks and `θ` | pass, 360/360 blocks, `θ` within 0.0134 |

### 5.4 Resources (against the 30-minute cap)

| quantity | value |
|---|---:|
| wall | 22.8 s |
| user CPU | 22.34 s |
| system CPU | 0.33 s |
| **total CPU** | **22.7 s of the 30-minute cap** |
| peak RSS (`VmHWM`) | 52.1 MB |
| bytes read (`rchar`) | 44.2 MB |

Two earlier invocations of the same script also ran during development: one
smoke test with 5 repetitions (24.7 s CPU, which included the first store build)
and one full run whose work directory was then deleted so the recorded run could
include a fresh store build. **Total CPU for every pilot invocation in this task
is about 70 s**, still far below the 30-minute cap. The recorded run is the one
whose numbers this report uses, and it executed once.

Machine: Linux `4278weoguk`, kernel `7.0.0-38-generic`, x86_64, 2 vCPUs, CPython
3.12.3, `zstandard==0.25.0`. **This is not CDG-COST-002's machine** (`lqjlb0zijj`),
so the decision costs here are combined with path costs measured elsewhere; §9.2
says what that does to the result.

## 6. Stage F — the results

### 6.1 Total regret against the oracle, per profile, 540 units each

Rule A. Below 1.0 means worse than none.

| comparator | warm, µs | warm wrong | dropped, µs | dropped wrong | decision cost, warm µs |
|---|---:|---:|---:|---:|---:|
| `always_full` | 6,448,801.2 | 287/540 | 6,521,006.4 | 284/540 | 0 |
| `always_partial` | 6,952.8 | 253/540 | 7,575.6 | 256/540 | 0 |
| `selectivity_only` | 8,097.4 | 241/540 | 8,890.8 | 244/540 | 876.6 |
| `token_count_only` | 457,484.5 | 176/540 | 461,124.9 | 179/540 | 1,676.6 |
| `conventional_cost_model` | 84,184.4 | 208/540 | 83,356.5 | 211/540 | 30,201.2 |
| `cdg_cheap_route` | **4,075.3** | 143/540 | **4,002.2** | 142/540 | 3,092.6 |
| `oracle` | 0.0 | 0/540 | 0.0 | 0/540 | 0 |

The cheap route has the lowest regret of any comparator that decides, recovering
99.94% of the gap that always-full leaves. It is also the comparator with the
largest decision bill: 3,092.6 of its own 4,075.3 µs is the cost of deciding.

### 6.1a From the per-query median to the profile total

The charge is per decision unit and it is not constant: the token inspection is
linear in the number of token ids, so a 1-token query and a 1,997-token query do
not cost the same to inspect. The arithmetic, warm profile, 540 units:

| quantity | value |
|---|---:|
| units | 540 |
| total of the 540 measured charges | **3,092.595 µs** |
| mean = 3,092.595 / 540 | **5.727 µs** |
| median of the 540 charges | **2.84 µs** |
| minimum / maximum | 2.53 / 37.865 µs |
| total if every unit cost the median (540 × 2.84) | 1,533.6 µs |
| share of the total from units with `k >= 100` | **58.9%** |

So the median and the total are both right and they are not the same statistic.
540 × 2.84 = 1,533.6 µs is what the profile would cost if every query were a
small one; the remaining 1,559.0 µs is the large-`k` tail, and **58.9% of the
bill comes from the units that name 100 or more token ids**. Dropped profile:
total 3,210.768 µs, mean 5.946 µs, median 2.84 µs, maximum 48.92 µs, `k >= 100`
share 59.8%.

The two shares of §1a S-B2, with their denominators:

| share | warm | dropped |
|---|---:|---:|
| decision cost / gross saving against always-partial | **51.8%** (3,092.595 / 5,970.101) | **47.3%** (3,210.768 / 6,784.204) |
| decision cost / the route's own final regret | **75.9%** (3,092.595 / 4,075.265) | **80.2%** (3,210.768 / 4,002.180) |

The first says how much of the benefit the decision eats. The second says how
much of the route's remaining cost is bookkeeping. The record previously quoted
the second and called it the first.

Under rule B, which charges a traversal every time, `selectivity_only` rises to
**51,608.3 µs** (warm) and `conventional_cost_model` to **98,370.7 µs**;
`cdg_cheap_route` is unchanged at 4,075.3, because rule B is the same as rule A
for a router that never traverses.

### 6.2 The two cache states are two different problems

540 units each. The choice each state rewards is the opposite one:

| comparator | cold, µs | cold wrong | resident, µs | resident wrong |
|---|---:|---:|---:|---:|
| `always_full` | 12,969,351.4 | 504/540 | **456.2** | 67/540 |
| `always_partial` | **3,557.9** | 36/540 | 10,970.5 | 473/540 |
| `selectivity_only` | 5,375.0 | 36/540 | 11,613.2 | 449/540 |
| `token_count_only` | 916,214.5 | 54/540 | 2,395.0 | 301/540 |
| `conventional_cost_model` | 128,589.9 | 36/540 | 38,951.1 | 383/540 |
| `cdg_cheap_route` | 4,333.8 | **6/540** | 3,743.7 | 279/540 |

Read this table twice, because it decides the record. In the **cold** state the
route is *worse than a one-line baseline*: 4,333.8 against always-partial's
3,557.9. It makes almost no mistakes (6 of 540) and still loses, because it pays
**3,170.1 µs** of decision cost in this state to avoid **2,394.3 µs** of
always-partial's error. In the **resident** state it is better than always-partial
(3,743.7 against 10,970.5) and much worse than always-full (456.2), because the
quantity being decided is 1–4 µs and the decision costs 5.80 µs at the mean in
this state (2.84 µs at the median). Its pooled advantage over always-partial in
§6.1 is therefore an
advantage over a baseline that is wrong to use in one of the two states; against
the state-appropriate trivial choice it never wins.

### 6.3 Per frame-size class (both states, both profiles, 216 units each)

| class | `cdg_cheap_route` | `always_partial` | `always_full` |
|---|---:|---:|---:|
| S1, 1.2 KB frames | 828.0 | 2,196.8 | 28,427.4 |
| S2, 4.3 KB | 897.1 | 2,849.2 | 151,554.2 |
| S3, 16.0 KB | 2,329.3 | 2,125.3 | 592,032.5 |
| S4, 59.8 KB | 1,737.0 | 3,637.8 | 2,352,262.5 |
| S5, 230.9 KB | 2,286.0 | 3,719.2 | 9,845,531.0 |

The route loses to always-partial on the 16 KB class and wins on the other four.
The decision cost is charged on all 216 units of a class whether they were easy
or not, which is why the small frames barely show a win: the whole of S1's
always-partial error is 2,197 µs, and at the profile mean charge S1's 216 units
cost about 1,240 µs to decide (216 × 5.73, an approximation from the profile mean
and not a per-class measurement).

### 6.4 Round 1 only, and the fitted thresholds

Round 1 only, warm profile, rule A: route **1,397.2**; always-partial **2,216.1**;
`selectivity_only` **2,609.1**; `conventional_cost_model` **28,212.7**;
`token_count_only` **151,860.1**; always-full **2,165,926.4**. The ranking is the
same as §6.1, so nothing rests on round drift.

`θ*` came out at **0.530–0.547** in every cold fold across both profiles: the
fitted threshold sits between the winning cells and the losing cells and is
almost pinned by them — in this family the losing cells (`S1/all` at `θ = 0.537`,
`S2/all` at 0.527) lie within 0.01 of a winning one (`S1/rand16` at 0.534), so no
threshold on `θ` alone can separate them. `k*` came out at the top of the training
range in four of the five cold folds (1,997) and at 1,719 — the largest training
count — in the fifth, which sends every training query to the partial path and
the held-out class's largest query to the full path; that single mis-route is
most of `token_count_only`'s 457,484 µs.

### 6.5 The per-frame term (`A/ρ`), as a separate view and not as `R`

`A` from CDG-COST-002's `results/setup.json`, added to the partial cost at a
stated reuse rate. A view, not the regret of §6.1:

| ρ | `always_full` warm, µs | `always_partial` warm, µs | `always_full` dropped, µs | `always_partial` dropped, µs |
|---|---:|---:|---:|---:|
| 1 | **0.0** | 30,182,562.9 | **0.0** | 30,110,980.4 |
| 10 | 4,906,867.4 | 2,127,460.1 | 4,986,164.2 | 2,135,174.5 |

At one use per frame, publishing a side-car never pays and the full read is
optimal by 30.1 s over the profile, so there is no route to decide. The routed
comparators are not scored here: their models were fitted on per-query costs and
carry no `A` term, so a number would score a model on a quantity it cannot see.
The regret in §6.1 is therefore a statement about frames that are already
published and reused at the rate CDG-COST-002 measured (about 5 or more uses at
16 KB and above, §7.2 there), and nothing more.

### 6.6 A post-hoc diagnostic, not one of the frozen comparators

The two trivial baselines each win one cache state. The obvious cheap rule is
therefore a cache-aware one — **read fully when the frame's parsed index is in
the in-process cache, otherwise read partially** — with a measured charge of the
cache-membership part only (0.31 µs):

| rule | warm, µs | warm wrong | dropped, µs | dropped wrong | decision cost, warm µs |
|---|---:|---:|---:|---:|---:|
| cache-aware two-line rule | **1,909.3** | 53/540 | **2,448.1** | 50/540 | 170.5 |
| `cdg_cheap_route` (fitted) | 4,075.3 | 143/540 | 4,002.2 | 142/540 | 3,092.6 |

The two-line rule is **2.1× better warm and 1.6× better dropped than the fitted
route, at 1/18 of the decision cost**. It was written after the frozen comparison
was scored, it enters no stop condition, and the label in §7 does not depend on
it. It is reported because it answers the work order's second question — whether
a simple baseline matches the predictive route — with a number rather than an
opinion: here a simple baseline beats it.

## 7. Stage E — the stop conditions, applied once

| id | condition | warm | dropped |
|---|---|---|---|
| E1 | the best total net regret over the four routers is at least `always_full`'s | not fired: 4,075.3 against 6,448,801.2 | not fired: 4,002.2 against 6,521,006.4 |
| E2, relative clause | `min(always_full, always_partial, token_count_only)` ≤ 1.10× the route's regret | not fired: 6,952.8 against 4,483.0 | not fired: 7,575.6 against 4,402.4 |
| E2, absolute clause | the route's advantage over that baseline must exceed its own decision spend | **FIRED**: 2,877.5 µs of advantage against 3,092.6 µs of cost | not fired: 3,573.4 µs of advantage against 3,210.8 µs of cost |
| E2, overall | either clause | **fires** | does not fire |
| E3 | the mechanism is prior art | true in advance (`PRIOR-ART.md` §2); no novelty is claimed | the same |
| E4 | a control failed or the data could not be loaded | not fired: five of five controls passed, 540 of 540 cells loaded | the same |

**Label: `NEGATIVE-BASELINE`.** E2 fires in one profile, and the frozen rule needs
one, so the label stands; the work order forbids moving a criterion after seeing a
result. **It is a warm-profile negative.** In the dropped profile the route's
advantage over the best simple baseline (3,573.4 µs) exceeds its decision cost
(3,210.8 µs), so E2 does not fire there, and this record does not describe the
result as a negative in both profiles.

### 7a. Sensitivity to the decision cost

The warm margin is small, so the verdict is reported as a function of a
multiplicative factor on the whole decision cost. Factor 1.00 is the measured
value; nothing else is measured here.

| factor on the decision cost | warm route regret, µs | warm E2 | dropped route regret, µs | dropped E2 |
|---|---:|---|---:|---|
| 0.90 | 3,766.0 | no | 3,681.1 | no |
| 0.95 | 3,920.6 | no | 3,841.6 | no |
| **1.00** | **4,075.3** | **yes** | **4,002.2** | **no** |
| 1.05 | 4,229.9 | yes | 4,162.7 | no |
| 1.10 | 4,384.5 | yes | 4,323.3 | yes |
| 1.25 | 4,848.4 | yes | 4,804.9 | yes |
| 1.50 | 5,621.6 | yes | 5,607.6 | yes |
| 1.75 | 6,394.7 | yes | 6,410.3 | yes |

Exact break-even factors: the warm absolute clause stops firing below **0.9652**
(a decision cost 3.5% lower would leave the label undecided rather than negative),
and the warm relative clause fires only above 1.7261. The dropped absolute clause
starts firing above **1.0565** (5.7% higher) and its relative clause above 1.8985.

So the negative is thin on the E2 test, and this record says so. What does not
depend on that margin is the comparison with the two-line cache-aware rule of
§6.6: at factor 0.90 the fitted route is still 3,766.0 µs against that rule's
1,909.3 µs, so a cheaper decision does not make the fitted model competitive with
a simpler baseline.

## 8. Why it is a negative, in three parts

1. **The prediction works, and that was never the hard part.** The fitted route
   is right in 534 of 540 cold units. CDG-COST-002 already showed the crossover
   is two-dimensional; this record shows that two cheap features are enough to
   find it on cold cells.
2. **The decision costs about what the decisions are worth.** The mean charge is
   5.73 µs per unit and the median 2.84 µs (§6.1a), against an average gross
   saving of 11.06 µs per unit in the warm profile — a ratio of about 1:1.9 — and
   against a difference of 1–4 µs in the resident state. A decision can only pay
   where the quantity decided is much larger than the decision; here it is about
   twice as large at best, and the ratio is fixed by the mechanism, not by the
   model.
3. **The expensive feature is the informative one, and it costs 6× the decision.**
   `θ` needs the side-car's entries: 16.9 µs, against 2.83 µs for the whole cheap
   decision, and against a 241 µs per-token side-car search for large `k` that
   CDG-COST-002 already isolated. Byte selectivity also fails to separate the
   cells at all: the fitted threshold sits inside a 0.01-wide band that contains
   both a winning and a losing level.

One design consequence, reported and **not** measured here: `F` is 69% of the
decision cost because the merged manifest does not record frame bytes, so the
route pays a `stat`. A manifest that carried `F` would take the decision to about
0.9 µs, and at 0.9 µs the route's regret would be about 1,000 µs — below the
two-line rule's 1,909. That is an inference from measured parts, not a
measurement, it is not one of the frozen endpoints, and it does not change the
label. It is the one thing in this record worth a later test.

## 9. What this record cannot say

1. **Nothing about an authentic corpus.** The family is CDG-COST-002's synthetic
   one: 2,000 words, one rank curve, one tokenizer, one block size (B = 32), one
   store layout.
2. **The costs are combined across two machines.** The path costs are
   CDG-COST-002's, from `lqjlb0zijj`; the decision costs are LOCAL, from
   `4278weoguk`. That this machine is faster is visible in the numbers (it reads
   a side-car and its entries in 16.9 µs where that record's per-query index call
   cost 43–84 µs), but **the direction of the resulting bias is not established
   and is not claimed**. What is reported instead is the sensitivity of the
   verdict to the decision cost (§7a): the warm margin is 3.5% of that cost, so a
   decision cost 3.5% lower would leave the label undecided rather than negative.
3. **Nothing about a real storage tier or an object store.** "dropped" is a
   page-cache profile on the same VM.
4. **Nothing about a per-query route in the merged engine.** `frame_read` is
   fixed when the engine is constructed, so a router today opens two engines, one
   per path, each with its own caches. That deployment cost is named and not
   measured, and it can only make routing dearer.
5. **Nothing about exact answers that is new.** Both paths are the ones
   CDG-COST-002 proved equivalent on **540 cells** — that record's report says
   "324" in several places, its committed files hold 540, and 540 is the count
   this record uses and asserts. The route selects between them
   and touches neither, so exactness and the two integrity contracts — the full
   path's whole-frame verification and the partial path's narrower contract —
   are exactly as that record left them. No equivalence run was repeated and none
   is claimed.
6. **Nothing that generalises across `ρ`.** The regret is per query; `A` is
   outside it (§6.5), and at `ρ = 1` the full read is optimal for every unit.
7. **No novelty.** By `PRIOR-ART.md` §2, cost-based routing and adaptive
   access-path selection are prior art and no claim is made for either.

## 10. Artifacts, commands, and hashes

| file | role |
|---|---|
| `PROTOCOL.md` | frozen before the pilot, commit `fe258cf` |
| `PRIOR-ART.md` | the Stage A record, frozen with the protocol |
| `FROZEN.json` | the two frozen digests, enforced by both scripts |
| `PROTOCOL-AMENDMENT-1.md` | one charge corrected before `router.py` ran, commit `713368e` |
| `PROTOCOL-AMENDMENT-2.md` | the E2 sign, the two report items and the corrected cell count, before the corrected run, commit `9dd4db5` |
| `pilot_decisions.py` | the one pilot: the cost of deciding |
| `router.py` | the seven comparators on the 1,080 units |
| `results/decision-cost.json` | pilot output, controls, resources |
| `results/routing.json` | every comparator's regret, per profile, state and class |
| `HASHES.txt` | sha256 of every file this record creates except itself |

`HASHES.txt` lists every created file's digest; its own digest is recorded in the
commit message that adds it and in the draft PR, so nothing is self-referential.
`results/routing.json` carries no timestamp and no wall time, so it is
byte-reproducible: two runs at this head give the same digest.

```bash
python3 -m venv .venv-route && .venv-route/bin/pip install zstandard==0.25.0
.venv-route/bin/python research/cdg-route-001/pilot_decisions.py   # 22.7 s CPU
.venv-route/bin/python research/cdg-route-001/router.py            # no timing
```

Both scripts recompute the two frozen digests and exit non-zero if either file
differs; `router.py` also exits if the pilot's controls did not pass.

## 11. Disposition

**Bounded negative that stops this investigation at this store.** The question
was whether the route can be decided without paying most of the overhead it
avoids. It cannot: the decision costs 51.8% of the gross saving on a fitted model,
more than the saving in the cold state against the baseline that wins there, and
more than the saving in the resident state, where the decision is worth 1–4 µs
and costs 2.84 µs at the median. The informative feature is 6× dearer than the
whole decision, and a two-line cache-aware rule beats the fitted route by 2.1× at
1/18 of the cost. The E2 test that closes it fires in the warm profile only, and
its margin is 3.5% of the decision cost (§7a).

**Scope of the conclusion.** This record stops the routing investigation at this
store, on this synthetic family, with these measured costs. It does **not** claim
that routing cannot pay under other conditions. A manifest that recorded frame
bytes, a cheaper metadata access, a different rank curve, a different block size
or a different storage tier are all untested here, and none of them is ruled out
by this record.

What remains, and is not claimed as a result: a manifest that records frame bytes
would cut the decision to about 0.9 µs, which is the one measured-part inference
that would be worth testing first if the line were ever reopened. It would need
its own frozen protocol, a second machine, and a corpus with a different rank
curve.

**Ready for independent review?** The head is offered for review of the
measurement and of these three corrections, not as a candidate mechanism. What a
reviewer should check is the arithmetic of §6.1a and §7a, the sign of the E2 test
in `router.py`, and whether the two-line rule of §6.6 is charged fairly. The
record is a negative, and the line it closes is the routing line, not the
partial-read line, which CDG-COST-002 left standing. PR #182 stays draft and does
not bypass PR #181's open acceptance gate.
