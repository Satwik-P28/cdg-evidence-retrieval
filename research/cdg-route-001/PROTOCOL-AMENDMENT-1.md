# CDG-ROUTE-001 — protocol amendment 1, before any routing number exists

Status: **amendment, timestamped, retained.** `PROTOCOL.md` is unchanged and
still governs everything this file does not amend. That file stays frozen at
sha256 `b2fbdd50f01043da19dd1a0c575e717a7491c0535d98602358be573ecdc59c18`,
committed at `fe258cf`, and the digest check still runs.

Written and committed **before** any routing number exists. At this commit
`results/decision-cost.json` exists (the pilot) and `results/routing.json` does
not, and `router.py` has never been run.

## 1. What happened

The pilot measured the decision variants as separate timed calls, and it now
reports their parts (`results/decision-cost.json`, `units[state].cheap_parts_us`).
On this machine the median parts are:

| part | median, cold state | median, resident state |
|---|---:|---:|
| metadata access (one `stat`, two manifest lookups, one record read) | 1.96 µs | 1.97 µs |
| token inspection (distinct count, id sum) | 0.34 µs | 0.35 µs |
| cache-state check (two membership tests) | 0.29 µs | 0.31 µs |
| the whole cheap decision | 2.83 µs | 2.85 µs |

So the metadata access is 69% of the cheap decision and the token inspection is
12% of it.

`PROTOCOL.md` §4.1 charges `token_count_only` the whole cheap variant. That was
written before these parts were known, and it charges that comparator about
2.3 µs per decision for a `stat` and two manifest lookups it never performs.

## 2. What this amendment changes

Only one row of §4.1. Nothing else changes: not the comparators, not the cells,
not the regret formula, not the charging rules A and B, not the folds, not the
endpoints, and not one number in §6's stop conditions.

| comparator | charge under `PROTOCOL.md` §4.1 | charge under this amendment |
|---|---|---|
| `token_count_only` | the cheap variant (2.83 µs) | **the token-inspection part only (0.34 µs)** |

Every other charge is unchanged: `always_full`, `always_partial` and `oracle`
pay 0; `selectivity_only` and `conventional_cost_model` pay the entries variant;
`cdg_cheap_route` pays the whole cheap variant, which is what its features cost.

## 3. Why this is a correction and not a concession

A comparator must pay for the information it reads and for nothing else. The
amended charge makes the baseline **cheaper**, so it can only make the proposal
under test look worse. That is the direction a pre-declared change should move:
it cannot manufacture a favourable result.

## 4. Consequence for the claim

The stop conditions in `PROTOCOL.md` §6 are untouched. E2 compares the proposal
against `min(always_full, always_partial, token_count_only)`; that minimum is now
computed with a smaller charge to the baseline, so E2 is easier to trigger, not
harder.
