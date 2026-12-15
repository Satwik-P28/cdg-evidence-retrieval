# CDG-ROUTE-001 — protocol amendment 3, before the corrected run

Status: **amendment, timestamped, retained.** `PROTOCOL.md` (sha256
`b2fbdd50f01043da19dd1a0c575e717a7491c0535d98602358be573ecdc59c18`),
`PROTOCOL-AMENDMENT-1.md` and `PROTOCOL-AMENDMENT-2.md` are unchanged and still
govern everything this file does not amend.

Written and committed **before** `router.py` is run again at this revision. At
this commit `results/routing.json` holds the numbers of head `d679f29` and the
corrected run has not happened.

## 1. What the review found

The independent review of PR #182 at `d679f29`
(`research/cdg-route-001/REVIEW-rv182-route-001.md`, draft PR #183) reproduced
every comparator total, the unit count, the decision cost, both shares, the
sensitivity grid and the corrected E2 sign with its own verifier. It raised one
blocker:

**B1.** The record describes the route's inputs as `F`, `S`, `k`, `mean_id` and
the cache flag. `fit_cheap` fits only `F`, `k` and `mean_id`. `S` is never used,
and the flag is constant inside every per-state fit, so it cannot enter. The
charge, however, still includes the cache-membership part: 170.5 µs, 5.5% of the
bill and larger than the 3.5% margin the record's own sensitivity reports. At
that minimal charge neither profile fires E2.

The review is right on both counts. The description and the charge disagree with
the code, and the disagreement is what carries the label.

## 2. What this amendment changes

### 2.1 The route's declared features

`cdg_cheap_route` fits and decides on **`F`, `k` and `mean_id` only**. It does
not read `S` and it does not read the cache flag. `PROTOCOL.md` §4.1 lists `S`
and `resident` among its inputs; that text is frozen, is superseded by this
amendment, and is not edited. No fit that uses `S` or the flag is invented here:
the implemented model is the model that is scored.

### 2.2 The route's charge

The route pays for the information it reads and for nothing else, which is the
rule Amendment 1 applied to `token_count_only`:

| charge | what it covers | status |
|---|---|---|
| **minimal (primary)** | metadata access and token inspection | the route's charge from this amendment on |
| charged (secondary) | the whole cheap decision, including the cache-membership test the route never performs | kept and reported beside it |

The cache-membership part is 170.5 µs warm and 172.7 µs dropped over 540 units
each. It is not part of this route's cost.

### 2.3 The label is re-derived, and the disposition is not

The label is computed again from the frozen rule at the corrected charge. The
disposition is not a function of that label: it rests on the comparisons in
§6.2 and §6.6 of the report, which do not use the E2 test.

## 3. What does not change

The seven comparators; the cells; the 1,080 decision units; the leave-one-class-out
folds; charging rules A and B; stop conditions E1, E3 and E4; the label rule
itself; and the caps. No number in `PROTOCOL.md` §6 is edited.

## 4. What the run is expected to show, stated before it runs

Computed by hand from the committed numbers at `d679f29`, to be confirmed by the
run and not to be adjusted afterwards:

| quantity | warm | dropped |
|---|---:|---:|
| route gross regret | 982.7 | 791.4 |
| minimal decision cost (3,092.595 − 170.5 / 3,210.768 − 172.7) | 2,922.1 | 3,038.0 |
| route regret at the minimal charge | 3,904.8 | 3,829.4 |
| advantage over `always_partial` | 3,048.0 | 3,746.2 |
| E2 absolute clause (advantage < cost) | does not fire | does not fire |
| E2 relative clause | does not fire | does not fire |
| **frozen label** | **`CANDIDATE_FOR_INDEPENDENT_REVIEW`** | the same |

The disposition stays a bounded negative, on the evidence the review also
confirmed: at the minimal charge the route still loses to the state-appropriate
trivial choice in both cache states, and the two-line rule of §6.6 still beats it
by more than 2×.
