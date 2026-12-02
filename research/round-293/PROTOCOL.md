# R293 protocol: accounting-aware promotion gate for sparse temporal traversal

Parent `18cf902` on `research/round-286-292-cate`. This protocol and the gate
constants in `experiments/round-293/promotion.py` were written **before** any R293
measurement was taken. Deviations are recorded in `REPORT.md`, not edited back into
this file.

## Question

Does an occupied-slab posting kernel — positions stored as occupied fixed-width
slabs with intra-slab bitmasks, aggregated into runs of adjacent slabs — beat the
strongest exact traversal kernels R251 already measured, **once every byte it
retains is charged and query latency is measured end to end**?

## Budget

1,800 CPU-seconds, two worker processes, at most 100 candidate configurations,
25% of the budget reserved for independent verification. The driver records
`time.process_time()` per stage in `research/round-293/raw/budget.json` and refuses
to promote anything if verification consumed less than 25% of the CPU actually used.

## Candidate kernel (occupied-slab aggregation)

For term `t`, for every content id containing `t`:

* positions are partitioned into slabs of `W` token positions (`W ∈ {32, 64, 128}`);
* a slab is **occupied** if it holds at least one position of `t`, and its
  `W/8`-byte mask records exactly the occupied offsets in that slab;
* empty slabs are never stored;
* `agg=run` aggregates maximal runs of adjacent occupied slabs (`gap, length`) so a
  dense region pays one index entry instead of one per slab; masks stay per slab;
* masks are `AND`-ed across terms in-slab (shifted), and only starts whose phrase
  crosses a slab boundary fall back to explicit bit lookups, so the answer is exact
  rather than approximate.

Twelve candidates: `W × agg × compress` = {32, 64, 128} × {plain, run} ×
{zstd, raw}. No candidate is tuned after seeing the result; all twelve are run.

## Baselines (unchanged R251 arms, reused verbatim)

`gap-comp`, `gap-dict` (trained dictionary), `gap-dedup`, `signed` (R165 one-hop
signed corrections), `r173-blocked-best-zstd`, `fts5-history`. R251 measured these
on AP; they are rebuilt here on the same corpus as the candidates, with identical
source archive and head-revision df index, so only the positional representation
differs.

## Workloads

* **Primary (temporal):** this repository's own commit history, sampled
  `max_commits=240`, suffixes `.py/.md/.json`, three files per commit. Content ids
  are content-addressed and revisions form chains, exactly as R251 Phase C/D.
* **Secondary (generalisation):** CPython stdlib blocks of 256 tokens. It is a
  different family with no revision chains; it tests whether a conclusion survives
  a corpus change, and is reported separately, never pooled.

The AP cohort is **not available in this workspace** (gitignored 425 MB
`corpora/ap/ap.db`). R251's AP measurements are therefore *recovered from the
committed raw artifacts*, not re-measured, and are labelled as such everywhere.

## Measurements

1. **Storage.** Every arm is serialised to a directory and the file sizes summed:
   postings payload, directory, lexicon, head-revision df index, dictionary,
   archive manifest, and the identical source archive. Complete-archive =
   index-only + source. Auxiliary structure sizes are recomputed independently from
   the arm's in-memory objects and compared with the declared total; a difference is
   an **uncharged storage** failure. FTS5 is charged its page count, with freelist
   slack reported.
2. **Latency.** End-to-end per query: lexicon lookup + directory read + block
   decompression + phrase counting + result assembly, nothing cached between
   queries in the cold pass and nothing cached between repetitions in the warm
   pass. Process startup is excluded and reported separately.
3. **Paired randomised trials.** For every repetition the arm order is shuffled
   with a seeded RNG; every arm answers the identical query in the same repetition.
   `REPS = 32` (protocol minimum 30). Two worker processes each measure a disjoint
   half of the query set; pairing is preserved because the halves are fixed and
   both arms and queries are measured in the same worker.
4. **Confidence intervals.** 10,000-resample bootstrap over queries (paired:
   the same query under baseline and candidate), seed 293, on the median
   baseline/candidate per-query latency ratio and on the median difference.
5. **Correctness.** An independent destination scanner (written for R293, it does
   not share code with `transport._count_lists`) counts every occurrence by
   scanning the destination token stream. Every query, every arm, both workloads
   must match exactly. The query plan adds explicit slab-boundary-crossing phrases,
   overlapping repeats, non-adjacent tuples, repeated terms, absent phrases, and a
   head-revision activity filter, so a kernel that silently changes semantics is
   caught. A mutation control corrupts serialised candidate archives and requires
   the checker to detect every corruption.
6. **Resident memory.** Each arm is built in its own process; peak RSS (`VmHWM`)
   is read after build, so the resident-memory frontier is per arm and not a
   sequential delta.

## Promotion gate (pre-registered)

A candidate is promoted only if **all** hold:

| # | rule | rejection reason |
|---|---|---|
| G1 | zero query mismatches on both workloads, verified by the independent scanner | `correctness_mismatch` |
| G2 | recomputed storage equals declared storage, every component charged | `uncharged_storage` |
| G3 | identical contract: same active set, same counts, same phrase semantics (overlap, repeats, boundary) | `mismatched_semantics` |
| G4 | paired bootstrap 95% CI of the median ratio excludes 1.0 **and** median relative gain ≥ 3%, on **both** the cold and the warm pass | `within_measurement_noise` |
| G5 | the mutation control detects every injected corruption | `verifier_blind` |

Everything else is reported as a rejected candidate and kept in
`raw/promotion.json`; no rejected measurement is deleted.

## Protected files

`research/round-251/**` (recovered, never rewritten), the R268 evaluator and theorem
checker, `.github/workflows/**`, `research/round-291/bench/**` and the sealed
holdout, `main`, and `publication/acmse-2027`. R293 writes only under
`experiments/round-293/` and `research/round-293/`.
