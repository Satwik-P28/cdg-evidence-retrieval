# CDG-ROUTE-001 — the cost of deciding a partial read, and why the route does not pay

Status: **bounded negative, with a corrected label.** The fitted route reads
`F`, `k` and `mean_id` only, so its charge is metadata access plus token
inspection (§1b, Amendment 3). At that charge neither profile fires E2 and the
frozen label is **`CANDIDATE_FOR_INDEPENDENT_REVIEW`**; at the wider charge used
in revision 2 it was `NEGATIVE-BASELINE`. The disposition is a bounded negative
either way, on the state-by-state comparison of §6.2 and the two-line rule of
§6.6, which do not use the E2 test. Branch `research/cdg-route-001`, base
`d7392d8`, draft PR #182, which stays draft and does not bypass PR #181's open
acceptance gate. The protocol in `PROTOCOL.md` was frozen at commit `fe258cf`
(sha256
`b2fbdd50f01043da19dd1a0c575e717a7491c0535d98602358be573ecdc59c18`) before any
pilot ran and before any routing number existed. `PROTOCOL-AMENDMENT-1.md` was
committed at `713368e`, also before `router.py` ran,
`PROTOCOL-AMENDMENT-2.md` at `9dd4db5`, and `PROTOCOL-AMENDMENT-3.md` at
`154b547`, each before the run it precedes.

This is revision 3, after review rv182-route-001. Its blocker and four
non-blocking items are recorded in §1b rather than applied silently; revision 2's
corrections are in §1a.

Markers: **LOCAL** = measured on this machine during this task. **PUBLISHED** =
read from CDG-COST-002's committed results and never regenerated. **FITTED** =
ordinary least squares or a scalar threshold fitted on training folds.
**EXPLORATORY** = a retrospective fit, not independent confirmation.

No product code, default, test or manuscript text changed. Nothing is merged.

## 1. Result in one paragraph

**No.** At this store the route cannot be decided cheaply enough to pay. On the
540 published cells as **1,080 decision units**, a fitted cheap route — `F`,
`k` and `mean_id` (it reads neither `S` nor the cache flag; §1b) — chooses
correctly in **534 of 540 cold units** (6 wrong) and its total regret against an
unattainable oracle is **3,904.7 µs** warm and **3,829.4 µs** dropped, against
**6,952.8 / 7,575.6** for always-partial and **6,448,801.2 / 6,521,006.4** for
always-full. So the prediction works. What does not work is its price. Deciding
on its own inputs costs **2.54 µs per unit at the median and 5.41 µs at the
mean** (§6.1a), **2,922.1 µs** over the warm profile, and that is **49.0% of the
5,970.1 µs of gross saving** the route makes against always-partial: it keeps
3,048.0 µs, 51.0% of the saving. (The same 2,922.1 µs is **74.8%** of the route's
own final regret of 3,904.7 µs. The two shares have different denominators and
§6.1a says which is which.) A two-line rule that reads only the in-process cache
flag reaches **1,909.3 µs** at 0.31 µs per decision: **2.0× better than the fitted
route at 1/17 of the decision cost**. The information that would give a route a
real edge, byte selectivity, costs **16.9 µs** of side-car entries per query —
**6× the whole cheap decision** — and routing on it is worse than always-partial
in both profiles.

**The label is `CANDIDATE_FOR_INDEPENDENT_REVIEW`, and the negative does not rest
on it.** At the route's own charge (Amendment 3) E2 fires in neither profile:
warm, advantage 3,048.0 µs against 2,922.1 µs of cost; dropped, 3,746.2 µs
against 3,038.0 µs. The frozen rule then yields the candidate label, not
`NEGATIVE-BASELINE`. The disposition is still to stop the investigation, on the
comparison the pooled E2 test hides: in each cache state the route loses to the
trivial choice that is right for that state — cold **4,168.0 against 3,557.9**,
resident **3,566.2 against 456.2** — so the overhead still eats the benefit where
the decision is actually made, and a two-line rule beats it by 2.0×. §8 and §11
say what is carried forward.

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

## 1b. Corrections at this revision (review rv182-route-001)

The independent review of `d679f29` reproduced every comparator total, the unit
count, the decision cost, both shares, the sensitivity grid and the corrected E2
sign with its own verifier. It raised one blocker and four non-blocking items.

**B1, the route's inputs and its charge.** The record described the route's
inputs as `F`, `S`, `k`, `mean_id` and the cache flag. `fit_cheap` fits `F`, `k`
and `mean_id`; `S` is never read, and the flag is constant inside every per-state
fit. The charge still included the cache-membership test — 170.5 µs, 5.5% of the
bill — which the route never performs. Amendment 3 (`154b547`) declares the
minimal charge primary and records the fitted features in
`results/routing.json`. At that charge neither profile fires E2, so the frozen
label is `CANDIDATE_FOR_INDEPENDENT_REVIEW`; the revision-2 label
`NEGATIVE-BASELINE` is reported beside it as the verdict at the wider charge.
The disposition stays a bounded negative, on the state comparison of §6.2 and the
two-line rule of §6.6, and no fit that uses `S` or the flag was invented.

| item | what this revision does |
|---|---|
| B1 | the route's features are `F`, `k`, `mean_id`; the charge is metadata plus token inspection; the label is re-derived at that charge (§3.3, §4, §6.1, §7) |
| §7a | "undecided" is replaced by the protocol's term, `CANDIDATE_FOR_INDEPENDENT_REVIEW` (§7a) |
| §6.6 | records that the cache flag equals the cache state in all 1,080 units, so the two-line rule is the state-appropriate trivial choice and not a predictor (§6.6) |
| §8 | "about 1,000 µs" is corrected to 1,468.7 µs, with its arithmetic (§8) |
| scope | adds a differently fitted cheap route to the list of things this record does not rule out (§9, §11) |

`PROTOCOL.md` §4.1 still lists `S` and the cache flag among the route's inputs.
That file is frozen, its digest is enforced, and it is not edited; Amendment 3
supersedes the list, and the frozen digest still verifies.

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

**Cheap, and available to a route:** `F` (frame bytes, from `stat`), `S`
(side-car bytes, from the manifest map), `k` (distinct token ids), the query's
token ids and their mean, `ρ` (reuse, a caller counter, not measured here), and
the **in-process** cache state (two dictionary membership tests).

**What the fitted route actually reads:** `F`, `k` and `mean_id` — nothing else.
It does not read `S`, and it does not read the cache flag, so its charge excludes
the cache-membership test (§1b, Amendment 3). The other cheap quantities are
available to it and unused.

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
| `cdg_cheap_route` | argmin of two fitted log-linear arms | `F`, `k`, mean id | metadata + token inspection (Amendment 3; the whole cheap decision was the revision-2 charge) | the same |

Rule A is the **reuse-aware** rule and is primary: a router that has traversed
the side-car to decide gets the parsed index back when it selects the partial
path, so that traversal is charged only when it selects the full path — the
favourable accounting for the information-bearing routers, chosen in advance.
Rule B charges it every time. Amendment 1 corrected one charge: the token-count
baseline pays the token inspection it actually performs (`PROTOCOL-AMENDMENT-1.md`),
which makes that baseline cheaper, not dearer. Amendment 3 corrected a second on
the same principle: the cheap route pays for the features it reads, not for the
cache-membership test it never performs (`PROTOCOL-AMENDMENT-3.md`).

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
| `cdg_cheap_route`, its own inputs only (Amendment 3, primary) | **3,904.7** | 143/540 | **3,829.4** | 142/540 | **2,922.1** |
| `cdg_cheap_route`, whole cheap decision charged (revision 2) | 4,075.3 | 143/540 | 4,002.2 | 142/540 | 3,092.6 |
| `oracle` | 0.0 | 0/540 | 0.0 | 0/540 | 0 |

The cheap route has the lowest regret of any comparator that decides, recovering
99.94% of the gap that always-full leaves. It is also the comparator with the
largest decision bill: 2,922.1 of its own 3,904.7 µs is the cost of deciding, or
3,092.6 of 4,075.3 if the cache-membership test it does not perform is charged to
it. The two rows differ only in that charge; the choices and the wrong counts are
the same.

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
| the route's own charge (Amendment 3), total | **2,922.075 µs** |
| mean / median / min / max of the route's own charge | **5.411 / 2.54 / 2.24 / 37.575 µs** |
| share of the route's own charge from units with `k >= 100` | **61.4%** |

So the median and the total are both right and they are not the same statistic.
540 × 2.84 = 1,533.6 µs is what the profile would cost if every query were a
small one; the remaining 1,559.0 µs is the large-`k` tail, and **58.9% of the
bill comes from the units that name 100 or more token ids**. Dropped profile:
total 3,210.768 µs, mean 5.946 µs, median 2.84 µs, maximum 48.92 µs, `k >= 100`
share 59.8%. On the route's own charge (Amendment 3) the warm total is 2,922.075
µs and the dropped total 3,038.028 µs; the large-`k` tail is a larger share of it,
61.4% and 62.3%.

The two shares of §1a S-B2, with their denominators:

| share | warm | dropped |
|---|---:|---:|
| decision cost / gross saving, route's own charge (Amendment 3) | **49.0%** (2,922.075 / 5,970.101) | **44.8%** (3,038.028 / 6,784.204) |
| decision cost / the route's own final regret, route's own charge | **74.8%** (2,922.075 / 3,904.745) | **79.3%** (3,038.028 / 3,829.439) |
| decision cost / gross saving, whole cheap decision (revision 2) | 51.8% (3,092.595 / 5,970.101) | 47.3% (3,210.768 / 6,784.204) |
| decision cost / final regret, whole cheap decision (revision 2) | 75.9% (3,092.595 / 4,075.265) | 80.2% (3,210.768 / 4,002.180) |

The first says how much of the benefit the decision eats. The second says how
much of the route's remaining cost is bookkeeping. Revision 2 quoted the fourth
and called it the first; revision 3 reports both pairs, with the route's own
charge as the primary one. The cache-membership part is 170.52 µs warm and
172.74 µs dropped, and it is the difference between the two pairs.

Under rule B, which charges a traversal every time, `selectivity_only` rises to
**51,608.3 µs** (warm) and `conventional_cost_model` to **98,370.7 µs**;
`cdg_cheap_route` is unchanged at 3,904.7 on its own charge (4,075.3 on the
revision-2 charge), because rule B is the same as rule A for a router that never
traverses.

### 6.2 The two cache states are two different problems

540 units each. The choice each state rewards is the opposite one:

| comparator | cold, µs | cold wrong | resident, µs | resident wrong |
|---|---:|---:|---:|---:|
| `always_full` | 12,969,351.4 | 504/540 | **456.2** | 67/540 |
| `always_partial` | **3,557.9** | 36/540 | 10,970.5 | 473/540 |
| `selectivity_only` | 5,375.0 | 36/540 | 11,613.2 | 449/540 |
| `token_count_only` | 916,214.5 | 54/540 | 2,395.0 | 301/540 |
| `conventional_cost_model` | 128,589.9 | 36/540 | 38,951.1 | 383/540 |
| `cdg_cheap_route`, own charge (Amendment 3) | 4,168.0 | **6/540** | 3,566.2 | 279/540 |
| `cdg_cheap_route`, whole cheap decision (revision 2) | 4,333.8 | 6/540 | 3,743.7 | 279/540 |

Read this table twice, because it decides the record. In the **cold** state the
route is *worse than a one-line baseline*: 4,168.0 on its own charge against
always-partial's 3,557.9. It makes almost no mistakes (6 of 540) and still loses,
because it pays **3,004.4 µs** of its own charge in this state to avoid
**2,394.3 µs** of always-partial's error. In the **resident** state it is better
than always-partial (3,566.2 against 10,970.5) and much worse than always-full
(456.2), because the quantity being decided is 1–4 µs and its own charge is
5.47 µs at the mean in this state. Its pooled advantage over always-partial in
§6.1 is therefore an advantage over a baseline that is wrong to use in one of
the two states; against the state-appropriate trivial choice it never wins, at
either charge.

### 6.3 Per frame-size class (both states, both profiles, 216 units each)

| class | `cdg_cheap_route`, own charge (Amendment 3) | `cdg_cheap_route`, whole cheap decision (revision 2) | `always_partial` | `always_full` |
|---|---:|---:|---:|---:|
| S1, 1.2 KB frames | 750.0 | 828.0 | 2,196.8 | 28,427.4 |
| S2, 4.3 KB | 830.1 | 897.1 | 2,849.2 | 151,554.2 |
| S3, 16.0 KB | 2,263.0 | 2,329.3 | 2,125.3 | 592,032.5 |
| S4, 59.8 KB | 1,670.6 | 1,737.0 | 3,637.8 | 2,352,262.5 |
| S5, 230.9 KB | 2,220.5 | 2,286.0 | 3,719.2 | 9,845,531.0 |

The route's two columns differ only in the charge; the other two comparators are
unaffected by Amendment 3. It loses to always-partial on the 16 KB class at
either charge (2,263.0 against 2,125.3 on its own charge) and wins on the other
four.
The decision cost is charged on all 216 units of a class whether they were easy
or not, which is why the small frames barely show a win: the whole of S1's
always-partial error is 2,197 µs, and at the profile mean charge S1's 216 units
cost about 1,169 µs to decide on its own charge (216 × 5.41, an approximation
from the profile mean and not a per-class measurement).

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
| `cdg_cheap_route` (fitted), own charge | 3,904.7 | 143/540 | 3,829.4 | 142/540 | 2,922.1 |
| `cdg_cheap_route` (fitted), whole cheap decision | 4,075.3 | 143/540 | 4,002.2 | 142/540 | 3,092.6 |

The two-line rule is **2.0× better warm and 1.6× better dropped than the fitted
route on its own charge, at 1/17 of the decision cost** (2.1× and 1/18 against
the revision-2 charge). It was written after the frozen comparison was scored, it
enters no stop condition, and the label in §7 does not depend on it. It is
reported because it answers the work order's second question — whether a simple
baseline matches the predictive route — with a number rather than an opinion: here
a simple baseline beats it.

**What the two-line rule is.** The cache flag is not a predictor: in the pilot it
equals the cache state in all 1,080 units. The rule is therefore the
state-appropriate trivial choice — partial when cold, full when resident — with a
0.31 µs read of the flag to learn what it already is. It is reported as that, and
not as a learned or predictive rule.

## 7. Stage E — the stop conditions, applied once

| id | condition | warm | dropped |
|---|---|---|---|
| E1 | the best total net regret over the four routers is at least `always_full`'s | not fired: 3,904.7 against 6,448,801.2 | not fired: 3,829.4 against 6,521,006.4 |
| E2, relative clause | `min(always_full, always_partial, token_count_only)` ≤ 1.10× the route's regret | not fired: 6,952.8 against 4,295.2 | not fired: 7,575.6 against 4,212.4 |
| E2, absolute clause | the route's advantage over that baseline must exceed its own decision spend | not fired: 3,048.0 µs of advantage against 2,922.1 µs of cost | not fired: 3,746.2 µs of advantage against 3,038.0 µs of cost |
| E2, overall at the route's own charge (Amendment 3, primary) | either clause | **does not fire** | does not fire |
| E2, overall at the whole cheap decision (revision 2) | either clause | fired: 2,877.5 against 3,092.6 | does not fire |
| E3 | the mechanism is prior art | true in advance (`PRIOR-ART.md` §2); no novelty is claimed | the same |
| E4 | a control failed or the data could not be loaded | not fired: five of five controls passed, 540 of 540 cells loaded | the same |

**Label: `CANDIDATE_FOR_INDEPENDENT_REVIEW`.** At the route's own charge E2 fires
in neither profile, so the frozen rule yields the candidate label. The revision-2
label `NEGATIVE-BASELINE` was the verdict with the cache-membership test charged
to a route that never performs it; it is kept beside it and it is not the label
of this record. No rule was moved: the charge was corrected to match the
features, and the label followed.

**Disposition: bounded negative.** The E2 test pools the two cache states against
one baseline, always-partial, which is the wrong choice in one of the two states
(§6.2). State by state the route loses to the trivial choice that is right for
that state — cold 4,168.0 against always-partial's 3,557.9, resident 3,566.2
against always-full's 456.2 — and a two-line rule beats it by 2.0× at 1/17 of its
cost (§6.6). Stage E asks for a negative when the overhead eats the benefit; it
does, in both states where the decision is made. The label says the frozen
numeric test did not find that on its own, and §11 says what a reviewer should
decide.

### 7a. Sensitivity to the decision cost

The measured charge sits close to the E2 boundary, so the verdict is reported as
a function of a multiplicative factor on the route's own charge. Factor 1.00 is
the measured value; nothing else is measured here.

| factor on the route's own charge | warm route regret, µs | warm E2 | dropped route regret, µs | dropped E2 |
|---|---:|---|---:|---|
| 0.90 | 3,612.5 | no | 3,525.6 | no |
| 0.95 | 3,758.6 | no | 3,677.5 | no |
| **1.00** | **3,904.7** | **no** | **3,829.4** | **no** |
| 1.05 | 4,050.8 | yes | 3,981.3 | no |
| 1.10 | 4,197.0 | yes | 4,133.2 | no |
| 1.25 | 4,635.3 | yes | 4,588.9 | yes |
| 1.50 | 5,365.8 | yes | 5,348.5 | yes |
| 1.75 | 6,096.3 | yes | 6,108.0 | yes |

Exact break-even factors at the route's own charge: the warm absolute clause
fires above **1.0216** (a charge 2.2% higher than measured) and the warm relative
clause above 1.8268. The dropped absolute clause fires above **1.1165** (11.7%
higher) and its relative clause above 2.0064. On the revision-2 charge the
break-even factors were 0.9652 and 1.0565 absolute, 1.7261 and 1.8985 relative.

So the verdict `CANDIDATE_FOR_INDEPENDENT_REVIEW` sits 2.2% below the warm E2
boundary: a charge 2.2% higher would fire E2 in the warm profile and give the
label `NEGATIVE-BASELINE`. This record reports the boundary and does not use it;
no criterion is moved either way. What does not depend on the margin is the
comparison with the two-line rule of §6.6: at factor 0.90 the fitted route is
still 3,612.5 µs against that rule's 1,909.3 µs, so a cheaper decision does not
make the fitted model competitive with a simpler baseline.

## 8. Why it is a negative, in three parts

1. **The prediction works, and that was never the hard part.** The fitted route
   is right in 534 of 540 cold units. CDG-COST-002 already showed the crossover
   is two-dimensional; this record shows that two cheap features are enough to
   find it on cold cells.
2. **The decision costs about what the decisions are worth.** On its own charge
   the mean is 5.41 µs per unit and the median 2.54 µs (5.73 and 2.84 with the
   whole cheap decision charged, §6.1a), against an average gross saving of
   11.06 µs per unit in the warm profile — a ratio of about 1:2.0 — and against a
   difference of 1–4 µs in the resident state. A decision can only pay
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
0.9 µs, and at 0.9 µs the route's regret would be **1,468.7 µs** — 540 × 0.9 =
486.0 µs of decision cost plus 982.7 µs of gross regret — below the two-line
rule's 1,909.3 µs. That is an inference from measured parts, not a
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
   verdict to the decision cost (§7a): the measured warm charge sits 2.2% below
   the E2 boundary, so a charge 2.2% higher would fire E2 in the warm profile.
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
8. **Nothing about a differently fitted cheap route.** The route under test is
   one OLS fit on `F`, `k` and `mean_id`, with a scalar threshold on `F` in the
   full arm. Another feature set, another functional form, a tree or a non-linear
   fit, or another fitting procedure was not tested, and none of them is ruled
   out by this record.

## 10. Artifacts, commands, and hashes

| file | role |
|---|---|
| `PROTOCOL.md` | frozen before the pilot, commit `fe258cf` |
| `PRIOR-ART.md` | the Stage A record, frozen with the protocol |
| `FROZEN.json` | the two frozen digests, enforced by both scripts |
| `PROTOCOL-AMENDMENT-1.md` | one charge corrected before `router.py` ran, commit `713368e` |
| `PROTOCOL-AMENDMENT-2.md` | the E2 sign, the two report items and the corrected cell count, before the corrected run, commit `9dd4db5` |
| `PROTOCOL-AMENDMENT-3.md` | the route's features and charge, before the corrected run, commit `154b547` |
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
avoids. It cannot: on its own inputs the decision costs 49.0% of the gross saving
in the warm profile, more than the saving in the cold state against the baseline
that wins there (4,168.0 against 3,557.9), and more than the saving in the
resident state, where the decision is worth 1–4 µs and costs 5.47 µs at the mean.
The informative feature is 6× dearer than the whole decision, and a two-line
cache-aware rule beats the fitted route by 2.0× at 1/17 of the cost.

The frozen label at the route's own charge is `CANDIDATE_FOR_INDEPENDENT_REVIEW`,
because E2 fires in neither profile there (§7). The negative rests on the
state-by-state comparison of §6.2 and on the two-line rule, not on E2; the two
are reported side by side and the label is not adjusted to fit the disposition.

**Scope of the conclusion.** This record stops the routing investigation at this
store, on this synthetic family, with these measured costs. It does **not** claim
that routing cannot pay under other conditions. A manifest that recorded frame
bytes, a cheaper metadata access, a different rank curve, a different block size,
a different storage tier or a differently fitted cheap route are all untested
here, and none of them is ruled out by this record.

What remains, and is not claimed as a result: a manifest that records frame bytes
would cut the decision to about 0.9 µs, which is the one measured-part inference
that would be worth testing first if the line were ever reopened. It would need
its own frozen protocol, a second machine, and a corpus with a different rank
curve.

**Ready for independent review?** The head is offered for review of the
measurement and of these corrections, not as a candidate mechanism. What a
reviewer should check is the arithmetic of §6.1a and §7a, the feature list and
charge of the route in §3.3 and §4, and whether the two-line rule of §6.6 is
charged fairly. One question is left open for the reviewer: whether the
state-by-state comparison of §6.2 is a sound basis for a negative when the frozen
E2 test does not fire. This record says it is, and it does not change the label to
say so. The line it closes is the routing line, not the partial-read line, which
CDG-COST-002 left standing. PR #182 stays draft and does not bypass PR #181's
open acceptance gate.
