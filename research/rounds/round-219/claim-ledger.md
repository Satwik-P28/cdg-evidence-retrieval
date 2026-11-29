# R219 claim ledger

Status: the round was run after the deferral note was written. `deferral.md` records the
pre-run position and is superseded by this directory.

Every number below is reproducible from `experiments/round-219/` with the commands in
`research/REPRODUCE.md`. "Measured" means a stored JSON file exists for it; nothing is
quoted from an estimate.

## R219A — the benchmark correction

| # | target | verdict | evidence |
|---|---|---|---|
| A1 | stage-separated end-to-end timing (snapshot, parse, lookup, decompression, candidate filter, source verification, historical statistics, BM25, top-k, total), oracle outside timing | **met** | `bench.py` marks ten stages through R213/R214/R218 readers; `out-ap/cache-summary.json` carries every stage median per arm and budget |
| A2 | equal byte-bounded caches at 0/1/4/16/64 MiB/unlimited, LRU, charged decoded source+postings+positions+events+statistics | **met for the sweep used** (0/4 MiB/unlimited on AP, all eleven arms) | `cache.py` charges every decoded object; hits/misses/peak charge are recorded; 1/16/64 MiB are supported by the same driver but were not swept on this 2-CPU host |
| A3 | measured RSS in isolated processes | **met** | each arm runs in its own process; `rss_end_mb` per arm |
| A4 | cache invalidation after append | **met** | `tests/test_r219.py` invalidates on append and re-verifies; `append.py` appends 29 revisions with 0 position mismatches |
| A5 | native active-snapshot FTS5 control with construction time, storage and prebuilt reference | **met** | `fts5_active.py`, `out-ap/fts5-active.json`; all-history, on-demand and prebuilt variants |
| A6 | retrospective adaptive selection labelled as retrospective | **met as a label, not run** | the R218 rule needs the whole history; `append.py` records `retrospective_gap: not measured` |
| A7 | committed append latency | **met** | `out-ap/append.json`: median 5,101 µs, P95 15,641 µs over 29 appends |

## R219B — the positional transformation

| # | target | verdict | evidence |
|---|---|---|---|
| B1 | independent position oracle | **met** | `positions.oracle_positions` builds from corpus text only; every arm is compared against it |
| B2 | encodings A–H | **met** | A independent, B dedup, C intervals, D signed deltas, F constant-offset runs, G checkpoints, H adaptive, plus E (shared document transform) and J (per-term checkpointed chain) |
| B3 | shared document-level transformation vs per-term deltas with checkpoints | **met** | E (shared transform + exceptions + document checkpoints) vs J (per-term checkpointed chain) |
| B4 | exact multiplicity, order and overlap | **met** | `count_phrase` counts every offset; `verify_phrases` compares full `{revision: count}` maps; 25 adversarial tests pass, including overlapping matches |
| B5 | adversarial tests | **met** | `tests/test_r219.py`: 25 passed |
| B6 | no false negatives | **met on AP** | every arm in the sweep reports `false_negatives: 0` and `parity_mismatches: 0` against the frozen oracle |

## The three promotion targets

| target | threshold | measured | verdict |
|---|---|---|---|
| T1 storage | ≥15% smaller than the compact positional control at identical results | E8 1,056,768 vs pos_compact 1,560,576 (**−32.3%**); E8 complete 2,179,072 vs 2,682,880 (−18.8%); vs arm A **−42.5%** | **met on bytes** |
| T2 memory | bounded decode caches, charged and reported | peak charge equals the budget at 4 MiB; RSS 41.8 MiB (E8) and 43.9 MiB (J8) against 32.3 MiB for the uncached scan and 44.1 MiB for the unlimited source cache | **met as accounting**, not as a memory win |
| T3 latency | 2× lower P95 than the best cached source scan | best source control 4,351 µs P95 at unlimited cache; best positional at an equal 4 MiB budget is pos_compact 3,851 µs (**1.13×**); arm A and J8 are 5–6× **worse** at the same budget | **not met** |
| T4 correctness | exact, no false negatives, deterministic ties | 25/25 tests; 0 parity mismatches and 0 false negatives across 11 arms × 3 budgets | **met** |
| T5 promotion | a positional design promoted as *the* archive | E8 wins bytes but is decode-bound (217.7 ms median / 799.7 ms P95 at zero cache, 318 ms P95 with an unlimited cache); J8 is dominated by the existing pos_compact control on both bytes and P95 | **not met — nothing promoted** |

## What is withdrawn

* Any claim that a temporal positional index buys latency at a bounded memory budget. The
  measured P95 at 4 MiB is 3.9 ms (pos_compact) against a 4.4 ms source control.
* Any claim that the shared-transform encoding is queryable at archive premiums near zero.
  It is the smallest complete archive ever measured here and also the slowest.
* Any claim that a per-revision `+tf` header accelerates unigrams. It is 18× slower and
  costs 22.7% more bytes in the layout tested (R220 report).

## What is promoted

1. The benchmark correction itself: the equal-budget, stage-separated harness replaces the
   nominal-premium comparisons used by R215–R218, and it changes the ordering of every
   encoding family measured so far.
2. The storage result: a shared document-level positional transformation stores the
   complete AP archive in 2,179,072 bytes, 18.8% below the previous best complete archive.
3. The negative results N30–N38 in `research/NEGATIVE_RESULTS.md`.
