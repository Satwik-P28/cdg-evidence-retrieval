# Decision — CDG-RQ-003

**Decision: KILL — the campaign does not continue.** This is a negative result on the
amortized-cost question.

Three statuses are kept separate on purpose, because an earlier draft of this file blurred
them:

| status | value |
|---|---|
| G8 evidence collection | **INCOMPLETE** (one committed-text family, not two) |
| Overall positive hypothesis | **NOT ESTABLISHED** |
| Owner's research continuation decision | **KILL** |

The pre-registered rule in `protocol.json` requires G1 through G8 for PASS. G4 fails against
the selected control, G6 fails, and G8 is incomplete.

This file is the **corrected** record. The frozen run's numbers, the frozen CSV and the
frozen `results.json` are unchanged. The derived column that the frozen run got wrong is
recomputed in `corrected-analysis.json`; the mapping of every correction is in
`CORRECTIONS.md`.

## Pinned base

| item | value |
|---|---|
| commit | `1e2f829ebe1905972258d2da5fcac18565fe992c` |
| tree | `aa02cc53d1a3c3f5abc5ad3b91c022bbb0c8d094` |
| date | 2026-12-07T23:18:16-05:00 |
| branch of record | `research/cdg-rq-003-signed-boundary-cancellation` |

This checkout's HEAD is the merge of PR #159 into main. The local `refs/remotes/origin/main`
(`09a41f5`) is stale and is an ancestor of HEAD.

## Stage 0 verdict: provisional originality

Novelty statement, qualified: *SBC answers the difference contract by consolidating the
affected starts of a verified alignment into maximal intervals, storing each interval as one
token slice plus a signed tail pair so that offset validity is a subtraction, cancelling equal
blocks before any query, and exposing all phrase lengths 1..L through one weighted suffix
automaton over the correction text.*

That is a *provisional* distinction, not a proven novelty. Stage 0 found no published work
that provides a signed discrepancy-region structure for exact phrase *counts*, but the
absence of an identical published contract is not proof of algorithmic novelty. The
mechanism composes known parts: the alignment complement, subtractive tail counting, and
weighted suffix-link aggregation. `prior-art.md` records the six families and the closest
prior art. G1 is **PROVISIONAL**.

The residual risks recorded in Stage 0 were both realised: the radix-trie control is smaller
in bytes at small `L`, and a prefix structure does not pay for itself at 128 queries at these
document sizes.

## Stage 1: exhaustive correctness — supported by the proof and the recorded tests

| sweep | configuration | comparisons | mismatches |
|---|---|---:|---:|
| mandatory | sequences length 0..7 (255) x ordered pairs (65,025) x binary phrases length 1..4 (30), `L=4`, `difflib` alignment verified per region | 1,950,750 | 0 |
| supplementary | same pairs and phrases, **empty alignment** (cancellation disabled) | 1,950,750 | 0 |
| supplementary | same pairs and phrases, `L=8` (maximum length above every query length) | 1,950,750 | 0 |
| **API comparison calls, total** | | **5,852,250** | **0** |

The comparison total needs its accounting stated (corrections B6 and C1):

- **Distinct (pair, phrase) tests: 1,950,750.** That is the mandatory sweep, and it is the
  only part that adds new inputs.
- **API comparison calls: 3 x 1,950,750 = 5,852,250.** The two supplementary sweeps re-test
  the **same** 65,025 pairs and the **same** 30 phrases under a different alignment and a
  different `L`, so their 3,901,500 calls are repeat calls on already-covered inputs, not new
  coverage.
- **Source of the count.** Each of the three tests asserts its own 1,950,750 in
  `test_sbc.py`, so the aggregate is arithmetic over three author-reported assertions. The
  reviewer did not re-execute the tests. The count is therefore **author-reported**, not an
  independently executed test count. "5,852,250 comparisons, 0 mismatches" counts API calls
  and does not mean 5,852,250 distinct experiments.

Targeted tests (all passing): empty revisions both ways, identical revisions, repeated
tokens, adjacent edits, overlapping edit neighbourhoods, full replacement, moved content,
overlapping occurrences, zero-count phrases, phrases longer than either revision, edits at
position 0 and at the last token, truncated contexts, serialisation round trip, non-maximal
alignment, composition identity, size bound, and agreement of all seven arms with the
oracle.

**Log disclosure (correction B6).** The Stage 1 log was `exhaustive.log` (20 tests, OK,
22.6 s) and the Stage 2 log was `bench.log` (3,465 lines). Both are **not in this branch**:
`.gitignore` line 17 excludes `*.log`, so they were written locally and were never
committed. The README's file table said otherwise and is corrected. The numbers above come
from the test assertions and from `measurements.csv`; the reproduction commands below
regenerate the logs.

Execution was not independently repeated by the reviewer. The proof and the recorded tests
support exactness; this is not an independent replication. G2 is
**SUPPORTED_BY_PROOF_AND_RECORDED_TESTS**.

## Stage 2: the frozen falsifying experiment

480 synthetic instances and 12 committed-report runs, 3,444 arm-instance rows, 62,976
distinct phrase queries (440,832 arm answers, 7 arms x 62,976), **0 mismatches**.

**Time label (corrections B6 and C3).** The figure 2,004.3 seconds is the **original
author-reported execution record** of the frozen run, taken from the local `bench.log`, which
is not in this branch. The committed `results.json` contains **no** elapsed-time field: its
keys are `breakdown_by_L`, `breakdown_by_density`, `breakdown_by_edit_type`, `edit_type_note`,
`f_vs_control`, `families`, `gates_measured_here`, `git_family_status`, `rows`,
`strongest_control` and `synthetic_pooled`. The harness code writes a field it calls
`cpu_seconds` from `time.time()`, but that does not establish that the field survived into the
committed artifact, and it did not. So the only supported statement is that the **reported**
elapsed time was below two hours. Wall-clock time on a two-CPU host does not authenticate a
CPU-hours budget, and this record does not claim that the 2-hour CPU budget was independently
verified. No parameter, threshold or instance was changed after the run.

### Correction B1: the 128-fold query-batch multiplication

`query_median_s` in the CSV is the median wall time of **one full 128-phrase batch**, not
of one query. The frozen harness then multiplied it by 128 again when it formed `w128_s`:

```
recorded:  w128_s = alignment_s + build_s + 128 * query_median_s     # 128 batches
corrected: w128_s = alignment_s + build_s +       query_median_s     # one batch
```

Every recorded amortized cost was therefore inflated by 127 extra batches of query time.
The pooled inflation factor is 1.498x for the radix control (E2) and 1.161x for SBC. The
CSV keeps the erroneous column, byte for byte, as evidence;
`corrected-analysis.json` recomputes the quantity from the recorded components and records
the erroneous column explicitly.

One effect matters for the gates. The frozen control rule selects the arm with the smallest
pooled `W(128)`. Under the corrected arithmetic that arm is **E2**, not E. The gates are
therefore evaluated against E2.

### Synthetic family, pooled over 480 instances, corrected `W(128)`

| arm | correction bytes | recorded symbol counter | build + alignment s | one 128-query batch s | corrected `W(128)` s | speed vs E2 |
|---|---:|---:|---:|---:|---:|---:|
| A independent exact counting | 0 | 0 | 0.56 | 2.880 | **3.44** | 2.89x |
| B existing CDG temporal counting | 1,293,300 | 0 | 1.66 | 129.535 | 131.19 | 0.076x |
| C direct affected-window correction | 2,878,040 | 0 | 1.05 | 40.057 | 41.10 | 0.242x |
| D materialized signed n-gram dictionary | 41,138,632 | 30,995,992 | 4.82 | 58.625 | 63.44 | 0.157x |
| E conventional signed prefix trie | 136,510,448 | 30,995,992 | 12.44 | 0.015 | 12.45 | 0.799x |
| E2 path-compressed radix signed trie | 53,001,253 | 30,995,992 | 9.91 | 0.039 | **9.95 (selected control)** | **1.00x** |
| **F SBC (proposed)** | **61,927,505** | **5,283,578** | **19.45** | **0.025** | **19.48** | **0.511x** |

`W(128) = alignment + build + one 128-phrase batch`, summed over instances. All 480
instances recorded 0 mismatches for every arm.

Two readings of this table must be stated plainly.

1. **Arm A wins.** Arm A stores nothing and rescans both revisions at C speed; its corrected
   `W(128)` is 3.44 s, the smallest of all seven arms. SBC is 0.177x A. So the mechanism does
   not pay for itself against direct recomputation either, and it does not pay for itself
   against the structural control. Arm A was not in the frozen structural control set
   {C, D, E, E2}, so the gate is scored against E2, but hiding A's position would misreport
   the experiment.
2. **The construction comparison is not matched.** Two timing asymmetries are disclosed in
   full (correction B2):
   - *Verification.* F re-runs `verify_alignment` inside its timed constructor
     (`sbc.py:278-282`); no other arm repeats that check, because the harness already verified
     the regions. So F alone pays a second token-by-token verification of every aligned
     region.
   - *Serialization.* F builds its automaton and calls `encode()` inside its timed
     constructor (`sbc.py:351-357`). Arms C, D, E and E2 call `encode()` lazily inside
     `stats()`, outside their timed build. So F's construction time includes its
     serialization and theirs does not.
   - *Alignment charge.* Synthetic instances are charged only the cheap verification of the
     generator's edit script; committed instances are charged full `difflib` alignment
     construction (`benchmark.py:298-310`). The synthetic and committed pools are not
     comparable on this component.

   Both asymmetries work against F, and neither is quantified as a share of its 19.45 s.
   This revision makes **no claim of matched construction cost** and no claim about what a
   different implementation language would do to it.

### Per-query cost (derived)

Median per-query time, derived as the per-instance batch median divided by 128: 0.348 us for
SBC versus 0.187 us for the plain signed trie. The trie rejects most walks on the first
symbol; the automaton follows longer prefixes before failing. The radix trie is slower per
query than both and cheaper to build, which is why E2 wins on `W(128)`.

### Where the proposed arm wins and where it loses (synthetic, pooled, vs E2)

| slice | bytes vs E2 | recorded symbol counter vs E2 | `W(128)` speedup vs E2 |
|---|---:|---:|---:|
| `L=4` | +151.1% (larger) | -47.8% | 0.325x |
| `L=8` | +42.8% (larger) | -76.0% | 0.499x |
| `L=16` | -22.6% (smaller) | -89.5% | 0.670x |
| density 0.1% | +41.7% (larger) | -77.6% | 0.338x |
| density 1% | +50.9% (larger) | -77.2% | 0.374x |
| density 5% | +42.8% (larger) | -79.9% | 0.419x |
| density 20% | +0.2% (larger) | -85.4% | 0.602x |

E2 is the **globally selected control**: it has the smallest pooled `W(128)` over the whole
synthetic matrix, and it is held fixed for the slice comparisons so that the slices stay
comparable. It is **not** the fastest eligible arm inside every slice (correction C4). At
`L=4` the plain signed trie E is faster than E2 (1.323619 s against 1.905582 s), so in that
slice SBC is 0.325x against E2 and 0.226x against the fastest eligible structural control.
Every other slice has E2 as the fastest eligible arm. The proposed arm never beats the fixed
control on amortized cost, and the shortfall grows as `L` falls. Its closest approach is
`L=16` at 0.670x.

### Committed-text family `round42-reports` (4 revision pairs x 3 values of L = 12 runs)

| arm | correction bytes | recorded symbol counter | build + alignment s | one 128-query batch s | corrected `W(128)` s |
|---|---:|---:|---:|---:|---:|
| A independent counting | 0 | 0 | 0.173 | 0.00464 | **0.177** |
| B existing CDG temporal | 62,910 | 0 | 0.184 | 1.94501 | 2.129 |
| C direct affected-window | 46,096 | 0 | 0.177 | 0.76599 | 0.943 |
| D materialized dictionary | 799,741 | 428,768 | 0.257 | 1.08075 | 1.337 |
| E conventional signed prefix trie | 2,403,032 | 428,768 | 0.463 | 0.00103 | 0.463 |
| E2 radix signed trie (selected) | 1,024,742 | 428,768 | 0.359 | 0.00143 | 0.359 |
| **F SBC** | **502,333** | **46,496** | 0.334 | 0.00092 | **0.334** |

On committed prose the representation is 51.0% smaller than E2 and 1.074x faster on corrected
`W(128)`. Both are below or beside the gates: 1.074x is under the required 1.25x, and the
byte gate needs 20% *reduction against the selected control on the pooled matrix*, not on one
family. Arm A is still the fastest arm on this family at 0.177 s, and SBC is 0.53x A.

### Committed-text family `git-source`: not collectable

The frozen revision rule asks for the three most recent commits at or before the pinned base
that touch each of `cdg/temporal.py`, `cdg/model.py`, `cdg/oracle.py`, and consecutive pairs
among them. In this checkout every one of those paths has **exactly one commit**
(`e420d476`), so the rule yields zero consecutive pairs and zero instances. The paths were
**not** changed after the fact to manufacture a family. The family is recorded as
unavailable in `input-manifest.json` and `results.json`. G8 evidence collection is
**INCOMPLETE**.

## Corrected size proof (correction B4)

The frozen `correctness-proof.md` Lemma 5 was wrong by one. It said every interior affected
interval has length at least `L`. The true length is at least `L - 1`: two regions that touch
leave the interior interval `[re - L + 1, re)`, which holds `L - 1` starts, all affected
because their windows cross the region boundary. The derivation is repaired in
`correctness-proof.md`, and the standard bound survives:

```
mid intervals:  length >= L-1, so p_mid <= A / (L-1)
S = A + 2 * sum(tail_i) <= A + 2 * p_mid * (L-1) + 4(L-1) = 3A + 4(L-1)     (L >= 2)
```

`S <= 3A + 4(L-1)` is a **representation-size** bound. It is not a construction-time bound.
Construction time is not `O(S)`: the build also pays alignment verification, the
per-interval slice copies, hashing and sorting of the cancellation table, and the automaton
construction over `S + 2q` symbols including separators. `algorithm.md` states the separate
complexities. The bound is silent about the per-symbol constant that decides `W(128)`, and
that constant — not the bound — is what failed G6.

## Gate table

Statuses follow the independent review, with the correction made in this revision.

| gate | criterion | status | evidence |
|---|---|---|---|
| G1 | explicit defensible algorithmic distinction | **PROVISIONAL** | `algorithm.md` "provisional originality", `prior-art.md`; no identical published contract found, which is not proof of novelty |
| G2 | zero unresolved correctness mismatches | **SUPPORTED_BY_PROOF_AND_RECORDED_TESTS** | proof plus recorded tests: 1,950,750 distinct tests, 5,852,250 API calls (author-reported), 0 mismatches; execution not independently repeated |
| G3 | proven construction or representation property | **PASS AFTER PROOF REPAIR** | repaired Lemma 5: `S <= 3A + 4(L-1)`; a size bound, not a time bound |
| G4 | >= 20% pooled reduction in serialized size vs the strongest comparable control | **FAIL** | +16.8% *larger* than the corrected selected control E2; it is 54.6% smaller than E only |
| G5 | >= 25% fewer materialized context tokens | **NARROWER METRIC SUPPORTED, ACCOUNTING CORRECTED** | 83.0% lower on the recorded counters, which are not a common work measure |
| G6 | >= 1.25x median amortized speedup at Q=128 | **FAIL** | 0.511x pooled and 0.389x median vs E2, 0.177x vs direct counting A; no slice reaches 1.25x |
| G7 | exact fallback or documented complexity bound under adversarial input | **SUPPORTED, COMPLEXITY QUALIFIED** | no approximation path; no-region input gives one interval per side; the size bound does not imply linear total construction time |
| G8 | advantage shown on both committed-text families | **INCOMPLETE** | reports family only; `git-source` produced zero pairs at the pinned commit |

## Why this is a real negative result and not a weak experiment

- The strongest controls were built to be strong, and the proposed arm loses to them after
  the arithmetic is corrected. E2 was added specifically because a path-compressed trie is
  the fair strong control, and it is smaller than SBC at `L=4` and `L=8`, and faster on
  `W(128)` at every slice.
- Direct recomputation also wins. Arm A, which stores nothing, has the smallest corrected
  `W(128)` on both families. The mechanism does not pay for itself at 128 queries on
  documents of at most 16,384 tokens, whatever structure it is compared with.
- The failure is monotone and explainable: SBC's advantage grows with `L` and with edit
  density, and the measurement follows that ordering (0.325x at `L=4`, 0.499x at `L=8`,
  0.670x at `L=16`; 0.338x at 0.1% density versus 0.602x at 20%). There is no unexplained
  regime.
- No threshold, instance, metric definition, corpus or arm was changed after the run. The
  only arithmetic change is the removal of the extra 128x, which makes the result worse, not
  better.
- The counters are qualified where they are not comparable (correction B5). `sbc.py`
  counts symbols in surviving correction blocks and their tails, after cancellation, and
  excludes earlier verification, slice materialization, hashing and sorting. `baselines.py`
  counts compared symbols plus copied suffix labels for E2, and `A*L` per-context copies for
  D and E. The 83.0% figure is correct for the recorded counters and is not an 83.0%
  reduction in all construction work.

## What survives

1. An exactness result supported by a written proof and by recorded exhaustive tests, with
   no observed mismatch: 1,950,750 distinct tests, 5,852,250 API comparison calls
   (author-reported), and 62,976 distinct Stage 2 phrase queries.
2. A representation-size property: the signed discrepancy support is representable in
   `S <= 3A + 4(L-1)` symbols, measured at 1.84 symbols per affected start against 10.82 for
   the per-context arms.
3. A negative boundary: at 128 queries and these document sizes, the compact representation
   does not beat either the radix-trie control or direct counting on amortized cost, on the
   synthetic matrix it was designed for. On one committed-prose family it is 1.074x faster
   than the radix trie and still slower than direct counting.

## Permitted negative-result wording

This is the only wording this campaign permits for its result:

> We investigated an alignment-aware signed correction representation for exact
> bounded-length phrase-count differences between document revisions. The implementation
> consolidates affected starts into intervals and uses subtractive tail contributions and
> weighted suffix-automaton aggregation to answer overlapping occurrence-count differences.
> On a frozen matrix of 480 synthetic instances, the recorded correction-symbol counter was
> 83.0% lower than those of the signed-trie controls. However, the serialized representation
> was 16.8% larger than the path-compressed radix-trie control, and corrected amortized
> execution cost at 128 queries yielded 0.511x pooled and 0.389x median speedup relative to
> that control. On four committed report pairs evaluated at three phrase-length settings, the
> representation was 51.0% smaller and achieved a 1.074x pooled speedup relative to the radix
> trie. The implementation's recorded correctness tests reported no mismatches. The second
> planned committed-text family was unavailable. Differences in construction accounting and
> serialization formats limit broader algorithmic performance conclusions. The proposed
> mechanism did not satisfy the preregistered acceptance criteria and was terminated.

## What is needed from the owner

1. **Confirm the closure.** The research continuation decision is KILL. The mechanism is
   exact and compact, but it does not pay for itself at 128 queries on documents of at most
   16,384 tokens, and it loses to direct counting on both families. Any compiled
   reimplementation is a separate engineering question outside this campaign; this campaign
   makes no claim about it.
2. **Decide whether a second committed-text family is worth collecting.** The preregistered
   Git paths are too young in this checkout. Collecting another family would need a new
   campaign with a new frozen protocol; it cannot be attached to this one, and G8 stays
   INCOMPLETE.
3. **Review the correction revision.** Review should focus on `corrected_analysis.py` (the
   recomputation), `sbc.py` (interval consolidation, tail-pair identity, weight
   propagation), `baselines.py` (arm fairness, especially E2 and B), and the per-arm
   encoders, because the serialized-byte comparison depends on them.
4. **Historical-evidence boundary.** Nothing under `cdg/`, `tests/`, `experiments/` or any
   other `research/` directory was modified. `cdg.temporal` is imported read-only by arm B.
   The co-access layout line, CDG-RQ-002 stage 0, learned selectors, deduplication, extra
   codecs and repetitions of historical experiments were not reopened.
