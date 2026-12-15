# CDG-ROUTE-001 — protocol, frozen before any pilot runs

Status: **frozen.** This file is committed before any pilot runs and before any
routing number exists. The commit that adds it is the freeze point; its sha256 is
recorded in `FROZEN.json` and in `REPORT.md`, and the scripts that follow refuse
to run if the file on disk does not match that digest.

Work order: CDG-ROUTE-001. Zero spend, no paid API, no paid data, no production
change, no default change, no automatic merge, no manuscript. Local CPU for the
one exploratory pilot is capped at 30 minutes.

## 0. What this task is, and what it is not

It asks one question: **can CDG predict whether authenticated partial-frame
access is profitable, using cheap information available before side-car
traversal, while keeping exact answers and the existing integrity contracts?**
Phrased as the work order phrases it: can it decide the route without paying
most of the overhead the decision avoids?

It does **not**:

* re-measure CDG-COST-002. Its 540 published cells are the measurement this task
  consumes; they are read, never regenerated;
* run a fresh confirmation experiment. There is no new timing comparison of the
  two read paths. The only new measurement is the cost of the decision itself,
  which CDG-COST-002 does not hold;
* change product code, a default, a test, or the manuscript;
* claim novelty for crossover discovery, cost-based routing or adaptive
  access-path selection. See §2.

## 1. Hypotheses and the null

* **H1 (cheap separation).** The pre-traversal features `F` (frame bytes), `S`
  (side-car bytes), `k` (distinct token ids in the query), the token ids
  themselves, the reuse count and the in-process cache state separate the cells
  where the partial path wins from the cells where it loses, on the published
  measurements.
* **H2 (decision cost is small).** The cost of computing those features is small
  against the per-query difference it decides, including in the resident-cache
  regime where the difference is a few microseconds.
* **H3 (information ceiling).** A router that reads the side-car to learn the
  exact byte selectivity pays a side-car access that the cheap router avoids, so
  its regret is higher than the cheap router's in the regimes where the
  traversal is expensive.

**Null for every comparison:** every comparator's total regret equals the
oracle's total regret, i.e. routing makes no difference beyond noise. A
difference is reported only when it exceeds the decision-cost term that
separates the two comparators (§4.3).

## 2. Stage A — prior art, already ruled on, recorded and not redone

`PRIOR-ART.md` records the screen exactly as the consultant ruled it:
Kester et al. 2017; Zeng et al. 2023 (extended, section 5.6.2 and Figure 13);
Smooth Scan 2018; Tolosa and Mallia 2023; SIMD Compression and the Intersection
of Sorted Integers 2016; Faghih et al. 2026.

**The ruling, recorded as a binding constraint on this protocol:** no novelty
claim is permitted for crossover discovery, cost-based routing or adaptive
access-path selection. This record may therefore report a measured regret for
such a mechanism at this store, and nothing more. If the outcome is favourable,
the label is a candidate for review **of the measurement**, not of a new
mechanism.

## 3. Stage B — the maths

### 3.1 Regret

For one decision `q`, with all costs in microseconds:

```
R(q) = C_decision(q) + C_selected(q) - min(C_full(q), C_partial(q))          (1)
```

`C_selected` is `C_partial` when the router selects the partial path and
`C_full` when it selects the full path. `C_full` and `C_partial` are the
measured per-query costs CDG-COST-002 published for that cell and cache state.

Two consequences, used as checkable identities by `router.py`:

* `R(q) = C_decision(q) + Δ(q)·1[wrong(q)]`, where `Δ(q) = |C_full - C_partial|`
  and `wrong(q)` is true when the router picked the more expensive path;
* `R(q) >= C_decision(q) >= 0`, and the oracle's regret is 0 because it needs no
  decision. The oracle is an unattainable reference: it knows both outcomes, so
  it would have had to run both paths.

`C_partial` here is the **per-query** cost. The per-frame preprocessing cost `A`
that CDG-COST-002 measured is not inside `R`: `A` is paid once per frame, both
arms of the comparison are per query, and routing cannot avoid it. The reuse
break-even is inherited from that record's §7.2 and is reported beside the regret
as a separate view, never folded into `R`.

### 3.2 `C_decision`, complete, by component

A decision may pay, and the pilot measures, exactly these:

| component | what it does | how it is measured |
|---|---|---|
| metadata access | resolve the record, read `F` with one `os.stat` on the frame path, read `S` from the manifest map, read `n_tokens` from the record | timed as one call |
| token inspection | count distinct ids and compute the sum of the ids over the query tuple | timed as one call |
| cache-state check | membership of the frame digest in the parsed-index cache; membership of `(digest, token id)` in the decoded-postings cache | timed as one call |
| side-car entry read (information-bearing routers only) | open the side-car, read its header and every 44-byte entry, derive `n_blocks`, `n_distinct`, the touched blocks and their byte spans | timed as one call, variant `entries` |
| side-car full traversal (the merged engine's own path) | `_frame_index` (read the whole side-car, hash it against the manifest entry, parse the header) plus `read_tokens` (one search per token id, one region read and decode per touched block) | timed as one call, variant `traverse` |

### 3.3 Pre-selection features, and the ones that cannot be known before traversal

**Available before any side-car traversal (cheap):**

| feature | source | note |
|---|---|---|
| `F` frame bytes | `os.stat(frame_path).st_size` | one syscall; the manifest does not carry it |
| `S` side-car bytes | manifest `frame_indexes[digest]["bytes"]` | in-memory lookup |
| `k` distinct token ids | the query itself | counting the request |
| `mean_id` of the token ids | the query itself | token ids are ordered by first appearance, so the id carries rank information |
| `rho` reuse count | a caller-side counter | not measured here; sensitivity only |
| `resident` in-process cache state | membership tests on the engine's own caches | a dictionary lookup, and the only cache state that is cheap to establish |

**Cannot be known before side-car traversal, and are therefore excluded from
every cheap router's input:**

1. `theta`, the byte selectivity of the query (frame bytes fetched / frame
   bytes) — needs the entry spans;
2. `e`, the number of blocks fetched — needs the entry search;
3. `R_bar_sel`, the mean bytes of the fetched regions;
4. `n_blocks` and `n_distinct` — in the side-car header;
5. `v_S`, this query's side-car read, digest and header-parse time — it is paid
   by the traversal itself;
6. `kappa·k`, the per-token binary search — paid during the traversal;
7. the over-read `e·B - k`;
8. the OS page-cache residency of the frame and of the side-car. `mincore` is a
   syscall that is itself a cost and is not a portable answer, and `fadvise`
   cannot report. This record therefore never uses it as a feature, and it names
   the omission: a router cannot see the dropped-page-cache state the way it can
   see the in-process cache state;
9. the per-frame preprocessing cost `A`. The merged manifest does not record it.
   A publisher could record it, and this protocol treats that as a design change
   outside this task, so `A` is not used as a feature at all.

## 4. Stage C — comparators, on the same cells, with the same treatment

### 4.1 The six required comparators, plus the proposal under test

| id | rule | inputs | decision cost charged |
|---|---|---|---|
| `always_full` | always the full read | none | 0 |
| `always_partial` | always the partial read | none | 0 |
| `selectivity_only` | partial iff `theta <= theta_star` | `theta` (post-traversal) | `entries` variant |
| `token_count_only` | partial iff `k <= k_star` | `k`, `F` (cheap) | cheap variant |
| `conventional_cost_model` | argmin of the CDG-COST-002 equation (1)–(2), coefficients refit per fold | `F`, `S`, `k`, `e`, `theta` | `entries` variant |
| `oracle` | argmin of the two measured costs | both outcomes | 0 (unattainable) |
| `cdg_cheap_route` | argmin of two fitted log-linear cost arms | `F`, `S`, `k`, `mean_id`, `resident` | cheap variant |

Every comparator is evaluated on **every** decision unit, in every fold, with the
same regret formula (1). No comparator is given a cell another does not get.

### 4.2 Decision-unit definition

A decision unit is one published cell in one cache state:

```
(class, level, document, round, profile, cache_state)                       (2)
```

`cache_state` has two values. `cold` uses the published paired cold medians
(`t_full_us_median`, `t_partial_us_median`); `resident` uses the published
resident medians (`warm_full_us_median`, `warm_partial_us_median`). The three
rounds are kept as separate units and are declared to be repeated measurements
of one cell, not independent samples; a round-1-only variant is reported as a
secondary result so a reader can see that nothing depends on round drift.

### 4.3 Charging rules for decision cost, both fixed in advance

* **Rule A (primary, reuse-aware).** A traversal-charged router pays its
  traversal only when it selects the full path. When it selects the partial
  path, the traversal is the work that path would have done anyway and the
  parsed index is reused, so it is already inside `C_partial`. This is the
  favourable accounting for the information-bearing routers and is the primary
  rule on purpose.
* **Rule B (secondary, always-charged).** A traversal-charged router pays its
  traversal on every decision, including the ones where the index it parsed is
  then used.

`always_full`, `always_partial` and `oracle` pay nothing under either rule. The
cheap-variant routers pay their measured cheap cost under both rules.

### 4.4 Fitting, and what it is worth

Both modelled comparators, and `token_count_only`'s threshold and
`selectivity_only`'s threshold, are fitted **per profile and per cache state**,
because a cold decision and a resident decision are different cost problems.

Evaluation is **leave-one-class-out**: fit on four frame-size classes, decide on
the fifth, five folds, every unit decided exactly once by a model that never saw
its class. `theta_star` and `k_star` are single scalars chosen on the training
folds to minimise training net regret.

**This is a retrospective fit and it is exploratory.** It is not independent
confirmation: the costs it is scored against are the same published measurements
the coefficients were fitted on, and the only thing the fold split removes is
same-class leakage. Every table that reports it says so.

## 5. Stage D — data, and the one pilot

### 5.1 Published data (no new measurement)

`research/cdg-cost-002/results/cost-r{1,2,3}-{warm,dropped}.json`, six files,
read-only. Each cell carries its token ids, its measured cold medians, its
measured resident medians, its byte selectivity, its fetched-block count, its
frame bytes and its side-car bytes. The loader asserts the cell count and the
equivalence flags it needs, and refuses to proceed if a cell is missing a field
this protocol names.

### 5.2 The one pilot: the cost of deciding

Justification: CDG-COST-002 measured `v_S` (43–84 µs per cold side-car call) and
`kappa` (2.0–5.6 µs per token), and it did not measure a metadata lookup, a token
inspection, a cache-membership test, or an entries-only side-car read. Those are
the cells this task needs and the published record does not hold, so one bounded
pilot measures them.

The pilot:

1. rebuilds the same five-class, three-document, fifteen-frame synthetic store
   from the same generator and seed as CDG-COST-002, and asserts that every
   active frame's byte size equals the size that record published;
2. uses the same token sets as the published cells, by the same seeding rule;
3. times the three decision variants — cheap, entries, traverse — per
   (class, document, level, profile, cache state), at 200 repetitions for the
   cheap variant and 5 for the two side-car variants;
4. **validates that the entries variant is the same decision**: its touched
   blocks and its byte selectivity must match the published `blocks_fetched` and
   `theta_bytes` for every unit, within the stated tolerance. This is the
   control that makes the decision cost meaningful rather than a generic
   syscall benchmark.

The pilot times the decision and nothing else. It produces no new paired
measurement of the two read paths, so it cannot move a published cost.

### 5.3 Primary and secondary endpoints, fixed before the run

* **Primary.** Total net regret `sum_q R(q)` under rule A, per profile, pooled
  over the five held-out folds, for each of the seven comparators.
* **Secondary.** The same under rule B; the per-class breakdown; the route
  accuracy (share of units where the comparator's choice equals the oracle's);
  the round-1-only variant; `rho = 1` and `rho = 10` profitability views with
  `A` from CDG-COST-002's `results/setup.json`, labelled as a view and not as
  `R`; the distribution of `C_decision`.
* Regret is reported in microseconds per decision and in total, and as a share
  of the oracle gap that the best trivial comparator leaves on the table.

## 6. Stage E — stop conditions, fixed before the run

These are evaluated once, on the primary endpoint, and are not moved afterwards.

| id | condition | label |
|---|---|---|
| E1 | the best total net regret over `{selectivity_only, token_count_only, conventional_cost_model, cdg_cheap_route}` is at least the total net regret of `always_full` | `NEGATIVE-OVERHEAD` |
| E2 | `min(always_full, always_partial, token_count_only)` total net regret is at most 1.10× the `cdg_cheap_route` total net regret | `NEGATIVE-BASELINE` |
| E3 | the mechanism is prior art (§2) | `NOVELTY-UNAVAILABLE` — already true; the record may not claim a new mechanism |
| E4 | the pilot fails a control in §7, or the published data cannot be loaded as §5.1 requires | `BLOCKED` |

If E1 or E2 fires, the outcome is a negative that closes the routing line at this
store and is reported as such, with the number that closes it. If neither fires,
the outcome is `CANDIDATE_FOR_INDEPENDENT_REVIEW` — which, given E3, means the
measurement is worth an independent look, not that the mechanism is new.

E2's margin is a relative 10% plus the requirement that the absolute gap exceed
the router's own total decision cost: a predictive route whose advantage over a
one-line baseline is smaller than what it spends deciding has not earned its
machinery, and that is the condition the work order calls "a simple baseline
matches the predictive route".

## 7. Controls, run inside the pilot before any routing number is computed

| control | pass condition | what it rules out |
|---|---|---|
| determinism | the route the cheap router returns is identical when the same unit is decided twice | a decision that depends on measurement noise |
| non-vacuity, positive | `traverse` median is at least 10× the `cheap` median in every class | a "cheap" router that is not cheap, or a traversal that is not expensive |
| non-vacuity, spent | the `cheap` median is greater than 0 in every unit | a decision cost that was silently not measured |
| null | two back-to-back measurements of the same `cheap` decision have medians within 25% of each other | a timing path that cannot reproduce itself |
| decision identity | `entries` reproduces the published `blocks_fetched` exactly and `theta_bytes` within 0.02 absolute on every unit | a decision-cost probe that computes a different decision from the one the record is about |

A failed control is reported and blocks the routing numbers. It is not fixed by
widening a band.

## 8. Caps and resource logging

| item | cap | action if hit |
|---|---:|---|
| pilot CPU | 30 min | stop, record what finished |
| pilot wall | 30 min | the same |
| work directory | 200 MB | the same |

Wall, user CPU, system CPU, `VmHWM` and `rchar` are written into the pilot's
result file, and CPU is read from `/proc/self/stat` for this process only.

## 9. What this protocol cannot establish

1. Anything about an authentic corpus: the family is the synthetic one
   CDG-COST-002 generated, with its one vocabulary and one rank curve.
2. Anything about a second machine, a second filesystem, a real storage tier or
   an object store. The dropped profile is a page-cache profile on the same VM.
3. Anything about a block size other than B = 32, or a store layout other than
   the merged one.
4. Anything about a per-query route in the merged engine: `frame_read` is fixed at
   engine construction, so a router would today open two engines, one per path,
   and inherits each engine's own caches. That deployment cost is named, not
   measured.
5. Anything about a router whose features include side-car contents: the "cheap"
   claim here is a claim about the named features only.
6. Anything about exact answers beyond the argument in `REPORT.md` §4: both paths
   are the ones CDG-COST-002 already proved equivalent on 324 cells, and routing
   selects between them without touching either. No new equivalence run is
   performed, and none is claimed.

## 10. Amendments

None yet. An amendment, if one becomes necessary, is a separate timestamped file
committed before the run it affects, and `PROTOCOL.md` is not edited.
