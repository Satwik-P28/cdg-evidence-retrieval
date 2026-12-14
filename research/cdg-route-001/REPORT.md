# CDG-ROUTE-001 — the cost of deciding a partial read, and why the route does not pay

Status: **negative, bounded.** The pre-declared stop condition E2 fired. Branch
`research/cdg-route-001`, base `d7392d8`, draft PR only. The protocol in
`PROTOCOL.md` was frozen at commit `fe258cf` (sha256
`b2fbdd50f01043da19dd1a0c575e717a7491c0535d98602358be573ecdc59c18`) before any
pilot ran and before any routing number existed. `PROTOCOL-AMENDMENT-1.md` was
committed at `713368e`, also before `router.py` ran.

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
oracle is **4,075 µs** warm and **4,002 µs** dropped, against **6,953 / 7,576**
for always-partial and **6,448,801 / 6,521,006** for always-full. So the
prediction works. What does not work is its price: deciding costs **2.83 µs per
query**, **3,093 µs** over the profile, which is **76%** of the 5,970 µs of gross
regret the route removes — it recovers 5,970 µs of cost and keeps 2,878 µs, just
**48%** of the benefit. And a two-line rule that reads only the in-process cache
flag reaches **1,909 µs** at 0.31 µs per decision: **2.1× better than the fitted
route at 1/18 of the decision cost**. The information that would give a route a
real edge, byte selectivity, costs **16.9 µs** of side-car entries per query —
**6× the whole cheap decision** — and routing on it is worse than always-partial
in both profiles. Stop condition E2 fired on its absolute clause: the cheap
route's net advantage over the best simple baseline (2,878 µs) is smaller than
what it spends deciding (3,093 µs). The line closes with a negative, and §8 says
which part of it is worth carrying forward.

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
3,092 µs to avoid 2,317 µs of always-partial's error. In the **resident** state
it is better than always-partial (3,743.7 against 10,970.5) and much worse than
always-full (456.2), because the quantity being decided is 1–4 µs and the decision
costs 2.85 µs. Its pooled advantage over always-partial in §6.1 is therefore an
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
always-partial error is 2,197 µs, and the decision bill for S1 is 216 × 2.83 =
611 µs against a much larger always-partial error elsewhere.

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

| id | condition | result |
|---|---|---|
| E1 | the best total net regret over the four routers is at least `always_full`'s | **not fired**: the best router is 4,075.3 against 6,448,801.2 |
| E2 | `min(always_full, always_partial, token_count_only)` ≤ 1.10× the route's regret | relative clause **not fired**: 6,952.8 vs 1.10 × 4,075.3 = 4,483.0 |
| E2 | the route's absolute advantage over that baseline must exceed its own decision spend | **FIRED**: 2,877.5 µs of advantage against 3,092.6 µs of decision cost |
| E3 | the mechanism is prior art | **true in advance** (`PRIOR-ART.md` §2); no novelty is claimed |
| E4 | a control failed or the data could not be loaded | not fired: five of five controls passed, 540 of 540 cells loaded |

**Label: `NEGATIVE-BASELINE`.** The frozen rule fires on its absolute clause, and
the work order forbids moving a criterion after seeing a result, so the label
stands. It is reported with the shape of the number that produced it: the route
is 41% better than the best simple baseline on pooled regret, and it is still a
negative because it spends 76% of what it recovers to recover it, and because a
two-line rule that spends 0.31 µs beats it outright.

## 8. Why it is a negative, in three parts

1. **The prediction works, and that was never the hard part.** The fitted route
   is right in 534 of 540 cold units. CDG-COST-002 already showed the crossover
   is two-dimensional; this record shows that two cheap features are enough to
   find it on cold cells.
2. **The decision costs about what the decisions are worth.** 2.83 µs per query
   against a per-query difference that is 5.5 µs on average across the cold units
   and 1–4 µs in the resident regime. A decision can only pay where the quantity
   decided is much larger than the decision; here it is roughly twice as large at
   best, and the ratio is fixed by the mechanism, not by the model.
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
   `4278weoguk`, which is faster (it reads a side-car and its entries in 16.9 µs
   where that record's per-query index call cost 43–84 µs). **The likely effect
   is to understate the decision cost**, which favours the routes under test. The
   negative survives an error in that direction; a positive would not have.
3. **Nothing about a real storage tier or an object store.** "dropped" is a
   page-cache profile on the same VM.
4. **Nothing about a per-query route in the merged engine.** `frame_read` is
   fixed when the engine is constructed, so a router today opens two engines, one
   per path, each with its own caches. That deployment cost is named and not
   measured, and it can only make routing dearer.
5. **Nothing about exact answers that is new.** Both paths are the ones
   CDG-COST-002 proved equivalent on 324 cells; the route selects between them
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
| `pilot_decisions.py` | the one pilot: the cost of deciding |
| `router.py` | the seven comparators on the 1,080 units |
| `results/decision-cost.json` | pilot output, controls, resources |
| `results/routing.json` | every comparator's regret, per profile, state and class |
| `HASHES.txt` | sha256 of every file this record creates except itself |

`HASHES.txt` lists every created file's digest; its own digest is recorded in the
commit message that adds it and in the draft PR, so nothing is self-referential.

```bash
python3 -m venv .venv-route && .venv-route/bin/pip install zstandard==0.25.0
.venv-route/bin/python research/cdg-route-001/pilot_decisions.py   # 22.7 s CPU
.venv-route/bin/python research/cdg-route-001/router.py            # no timing
```

Both scripts recompute the two frozen digests and exit non-zero if either file
differs; `router.py` also exits if the pilot's controls did not pass.

## 11. Disposition

**Bounded negative that closes the routing line at this store.** The question was
whether the route can be decided without paying most of the overhead it avoids.
It cannot: the decision costs 76% of the benefit on a fitted model, 100% of it in
the cold state against the baseline that wins there, and more than 100% of it in
the resident state, where the decision is worth 1–4 µs and costs 2.85 µs. The
informative feature is 6× dearer than the whole decision, and a two-line
cache-aware rule beats the fitted route by 2.1× at 1/18 of the cost.

What remains, and is not claimed as a result: a manifest that records frame bytes
would cut the decision to about 0.9 µs, which is the one measured-part inference
that could reopen the line. It would need its own frozen protocol, a second
machine, and a corpus with a different rank curve.

Independent review of this measurement, rather than of a new mechanism, is what a
reviewer could usefully do — but the record is a negative, and the line it closes
is the routing line, not the partial-read line, which CDG-COST-002 left standing.
