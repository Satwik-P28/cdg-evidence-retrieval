# CDG-FB-003-R2 — documentation consistency closure

Status: **documentation-only revision. Provisional negative result retained.**
Base: `d101bb9` (R1). Evidence revision: `c74eb25`. No benchmark, test,
adaptive selection, confirmation workload, corpus process or upstream clone was
run. No measurement artifact, production file, policy, threshold,
representation or acceptance criterion was changed. Arithmetic recomputation
from retained JSON is the only execution, and it wrote no artifact.

This document closes R1-B1 to R1-B7 from the independent review of `d101bb9`.
The negative result does not change: **the joint target of 1.25x active-scope
phrase-count speed and 20% lower durable storage against native FTS5 on the
frozen `bips` cohort was not achieved.** The observed figures are 1.137x and
3.52% lower durable storage.

## 1. Artifact identity is unchanged

Every measurement artifact in the campaign directory has the same Git blob at
this revision as at `c74eb25`. Git blob identifiers are content addresses, so
equal identifiers mean equal bytes.

| artifact | blob at `c74eb25` and at the R2 head |
|---|---|
| `adaptive-confirm.json` | `c243558845c841c752e09c6e13a1e01688e95268` |
| `adaptive-select.json` | `30aa5efea4c55303a67f46177a800188a59336b5` |
| `cohort.json` | `63212c1b02a2a9a796eb1bd2396436e77f6dc36c` |
| `equiv-bips-zstd.json` | `466e455c3933e239202b461b1aafc529937c46dc` |
| `equiv-bips.json` | `0c76f1756feab480da9e193deabaca64b9b8eb8a` |
| `isolated-bips-cold.json` | `001f89f507b44b8ec6a0364c706f8141f91e7752` |
| `isolated.json` | `d454ab60bd9fa72338417a45ffbd5778f98857be` |
| `paired-ci.json` | `92d43c4579143c67a294088b927952c92f7e0673` |
| `pareto.json` | `82d5eff632aaac1e4765d3c3d12f50b83b753e14` |
| `randomized.json` | `c3355e07158bed0c24547ebebc3b765df8ecfcba` |
| `shared-bench.json` | `cf16d75865d321d8583322c8dde965f54bb93270` |
| `span-bench.json` | `a0aa3c2ffa498a4640f906554e527bbce3e841b4` |

The `counterexamples/boundary-candidate/` witness files are also unchanged;
`git diff --name-only c74eb25..HEAD` lists no file under them. `results.md` is a
report, not a measurement artifact, and its prose changed by design.

Verification commands, run at the R2 head:

```bash
git diff --name-only c74eb25..HEAD -- 'research/campaigns/freebuff-cdg-003/*.json'
git ls-tree -r c74eb25 -- research/campaigns/freebuff-cdg-003
git rev-parse c74eb25:research/campaigns/freebuff-cdg-003/<artifact>
git rev-parse HEAD:research/campaigns/freebuff-cdg-003/<artifact>
```

The first command prints nothing. The last two print the same identifier for
every artifact above.

## 2. Blocker closure

| blocker | required action | closure | location |
|---|---|---|---|
| R1-B1 | correct the FTS5 storage percentage denominator | Closed. Both tables now say FTS5 is **3.64% larger** than CDG. The correct 3.52% figure (CDG 3.52% smaller than FTS5) is kept and labelled separately. | `results.md` equivalent-baseline table and text; `reconciliation-addendum.md` section 2 table and section 3 row |
| R1-B2 | remove the unsupported noise-floor inference and the RFCS/BIPs conflation | Closed. The PEPS text now says the interval cannot be read as a representation effect, that configuration effects are not isolated from measurement variation, and that no calibrated noise floor is established. The five-block limit is stated as a limit of this experiment, not a universal rule. The BIPs mean is attributed to its own second FTS5 block ratio (2.16576), not to the RFCS positional outlier. | `results.md` out-of-family paragraph and block-total paragraph; `reconciliation-addendum.md` section 5 items 2-3; `paired_ci.py` docstring |
| R1-B3 | correct the RFCS representation identity claim | Closed. Separate counts are stated: PEPS 13 compact / 4 full for all three policies; RFCS 96/4 for `selected` and `all_compact`, 51/49 for `fixed`. Aggregate identity is described as observed; exact revision-level identity is labelled an inference, not a retained trace. | `results.md` out-of-family paragraph; `reconciliation-addendum.md` section 5 item 3 |
| R1-B4 | narrow the migration failure guarantee | Closed. Text now says the test injects a failure **before** publication and checks the previous manifest; failures during or after replacement, concurrent migration and power loss are not established. Deleted records are skipped. | `results.md` "What changed"; `reconciliation-addendum.md` section 9 |
| R1-B5 | correct the stale adaptive table measurements | Closed. PEPS positional p95/p99 are 0.0386/0.0836; RFCS positional p95/p99 are 0.0354/0.0793; RFCS fixed p50 ratio is 3.24x. The Pareto point is described as an observed frontier with a four-byte gap, not a stable underlying trade-off. | `results.md` out-of-family table and Pareto paragraph |
| R1-B6 | remove residual feature-equivalence, pairing, chronology and scope overstatements | Closed. Title, migration wording, common-operation baseline wording, sequential-block wording, confirmation wording, interval wording, target wording, the three benchmark docstrings and the chronology paragraph are corrected. | `results.md`; `cohort_equiv.py`; `adaptive_bench.py`; `paired_ci.py`; `reconciliation-addendum.md` section 4 |
| R1-B7 | reconcile the register wording and configuration-cost terminology | Closed. The three required register phrases are in place. The 10,582 ms subtotal is described as builds across 11 evaluated configurations including two controls, and as a sum of reported durations, not a complete search wall-clock cost. | `research/campaign-register.md`; `results.md` cost paragraph; `reconciliation-addendum.md` section 8; `adaptive_bench.py` docstring |

No R1 blocker remains open in the documents listed above. Nothing here is a new measurement or
an acceptance decision.

## 3. Correction ledger

Every correction records the original statement, the replacement, the artifact
that decides the number, the JSON field, the configuration, the denominator and
the applicable limitation. Field paths are relative to
`research/campaigns/freebuff-cdg-003/`.

| # | original statement | corrected statement | artifact | JSON field | configuration | denominator | limitation |
|---|---|---|---|---|---|---|---|
| 1 | FTS5 is "3.52% larger" than CDG | FTS5 is "3.64% larger" than CDG | `equiv-bips-zstd.json` | `families.bips.storage.fts5.durable_bytes`, `...cdg.durable_bytes` | native FTS5 with `zstd_varint` spans vs CDG positional, `bips`, 5 blocks | 588,290 / 567,606 - 1 = 3.6441% | durability accounting of each arm; FTS5 `historical: false`, `receipts: false`; common-operation comparison only |
| 2 | CDG is "3.5% smaller" than FTS5 (unchanged) | CDG is 3.52% smaller than FTS5; added explicit 3.64% inverse | same | same | same | 1 - 567,606 / 588,290 = 3.5160% | as row 1; the two percentages use different denominators |
| 3 | "CDG is 3.5% smaller" in the register (unchanged) | Kept: "approximately 1.14x count speedup and 3.5% lower durable storage" | same | same | same | same | register wording rounds down; it is correct |
| 4 | PEPS positional p95 = 0.0334 ms | 0.038645 ms, printed 0.0386 | `adaptive-confirm.json` | `families.peps.evaluations.positional.count_p95_ms` | positional, PEPS 17 revisions, 61 queries, 5 blocks | p95 over 305 observations (61 x 5); artifact keeps only the percentile | individual query timings are unavailable, so the percentile cannot be re-derived from the artifact |
| 5 | PEPS positional p99 = 0.0791 ms | 0.083578 ms, printed 0.0836 | same | `...positional.count_p99_ms` | same | same | same |
| 6 | RFCS positional p95 = 0.0337 ms | 0.035437 ms, printed 0.0354 | `adaptive-confirm.json` | `families.rfcs.evaluations.positional.count_p95_ms` | positional, RFCS 100 revisions, 61 queries, 5 blocks | p95 over 305 observations | same |
| 7 | RFCS positional p99 = 0.0746 ms | 0.079333 ms, printed 0.0793 | same | `...positional.count_p99_ms` | same | same | same |
| 8 | RFCS fixed p50 ratio = 3.25x | 3.244602x, printed 3.24x | same | `families.rfcs.evaluations.fixed.latency_ratio_vs_positional` | fixed threshold 0.10, RFCS, 5 blocks | fixed p50 0.060859 / positional p50 0.018757 | point estimate only; five sequential blocks, no calibrated interval |
| 9 | "`fixed`, `selected` and `all_compact` compacted the identical subset on every out-of-family revision: 13/17 on peps and 96/100 on rfcs" | On PEPS all three recorded 13 compact / 4 full. On RFCS `selected` and `all_compact` recorded 96/4; `fixed` recorded 51/49. Exact revision-level identity is an inference, not a retained trace. | `adaptive-confirm.json` | `families.*.evaluations.*.representations` | PEPS and RFCS, four policy arms each | 17 and 100 revisions; eligible compact revisions exclude one reference per document | aggregate counts only; no per-revision decision record retained |
| 10 | PEPS difference "marks the noise floor of a five-block, sequentially executed run" | The interval cannot be read as a representation effect; configuration effects are not isolated from measurement variation and no calibrated noise floor is established | `adaptive-confirm.json`, `paired-ci.json` | `families.peps.evaluations.*.count_p50_ms`, `...block_totals_ms`; `adaptive_latency_ratio` | three policies with matching aggregate counts, PEPS | p50 over 305 observations; block ratios over 5 blocks | the experiment did not measure a true noise floor; PEPS p50 spread is 6.0% |
| 11 | "No interval based on five blocks can establish a small superiority claim" | This experiment's five blocks and uncontrolled arm order do not support a small superiority or equivalence claim; not a universal rule | `paired-ci.json` | `method`, `adaptive_latency_ratio` | all 8 comparisons | 5 block totals per arm | limitation of replication and execution control, not of bootstrap mathematics |
| 12 | "the first block of RFCS positional (18.26 ms ...) ... inflates the FTS5/CDG mean" | The PEPS interval and the BIPs FTS5/CDG mean are separate experiments; the BIPs mean is sensitive to its unusually slow second FTS5 block (ratio 2.16576) | `equiv-bips-zstd.json`, `paired-ci.json` | `families.bips.timings.fts5.block_totals_ms`; `equiv_latency_ratio.fts5_vs_cdg` | FTS5 vs CDG, `bips`, 5 blocks | block 2 ratio 2.506028 / 1.157111 = 2.16576 | single-block sensitivity; median 1.2037 is not affected in the same way |
| 13 | "a genuine latency/storage trade-off point" | An observed frontier; `analytic` and `fixed` differ by four durable bytes, so one run does not show a stable frontier | `adaptive-select.json`, `pareto.json` | `validation_evaluations.{analytic,fixed}.durable_bytes`; `pareto.json.frontier` | validation `bips`, 32 revisions, 28 targets | 781,383 vs 781,379 bytes | no replication; frontier is descriptive for this run |
| 14 | "Five randomized paired blocks" | Five sequentially executed blocks per arm, randomized query order within blocks; arm order not randomized or interleaved; block-index ratios are descriptive | `isolated.json`, `cohort_equiv.py` | `blocks`, `seed`; `cohort_equiv.run` / worker loop | isolated and equivalent-baseline harnesses | 5 blocks per arm | no controlled pairing of machine conditions; `paired` means index-matched ratios only |
| 15 | "Feature-equivalent bips: 180 active-scope arm/query checks" | Common-operation `bips` baseline: 180 arm/query cases (3 x 60), each checking counts and exact byte spans; not 180 scalar assertions | `equiv-bips-zstd.json` | `families.bips.validation.checked`, `.failures` | CDG, native FTS5 and R300 gap on `bips` | 3 arms x 60 queries | per-query check records are unavailable; only the count and empty failure list are retained |
| 16 | Title: "integration, independent verification and adaptive selection" | "integration, author-reported verification and adaptive selection" | `results.md` | n/a | n/a | n/a | no independent execution occurred |
| 17 | "Added safe migration" | Migration publishes applicable bindings through atomic manifest replacement; tested conditions named; later-stage failure, concurrency and power loss not established | `cdg/engine.py`, `test_compressed_store.py` | n/a (code and tests, read statically) | compressed source mappings to `source_map_sha256` | eligible non-deleted compressed-source records | retained test injects failure before publication |
| 18 | "A failed publish leaves the previous manifest" | The retained interruption test injects failure before publication and checks the previous manifest; failures during or after `os.replace` are not established | same | same | same | same | documentation only; no implementation change |
| 19 | "confirmation is the test of that" (generalization) | Generalization is addressed only by repeated out-of-family evaluation, which is not prospective confirmation | `adaptive-confirm.json`, git history | `families.*`; commits `cd58149`, `3b2ae7a`, `812ec6a` | PEPS and RFCS | 17 and 100 revisions | families evaluated at least three times; twice before the final policy |
| 20 | "Neither estimate reaches 1.25x at the lower end of a defensible interval" | Observed p50 ratio 1.14x; descriptive block mean 1.40x (95% CI [1.20, 1.79]) and median 1.20x; p50 and median below 1.25x, mean above it; no calibrated interval claimed | `equiv-bips-zstd.json`, `paired-ci.json` | `...timings.*.p50_ms`; `equiv_latency_ratio.fts5_vs_cdg` | FTS5 vs CDG, `bips`, 5 blocks | 300 observations for p50; 5 block ratios for CI | sequential arms, five blocks, one slow FTS5 block |
| 21 | "1.25x retrieval speed" | "1.25x active-scope phrase-count speed" | `cohort_equiv.py` | timed call is `arm.count(phrase, tokens)` | `bips` | 60 queries x 5 blocks | span delivery, historical retrieval, updates and receipts are not timed |
| 22 | "the selection file was written before the confirmation command was run" | The confirmation implementation consumes an existing selection file; final artifacts agree; exact execution chronology is not independently established | `adaptive_bench.py`, `adaptive-confirm.json`, `adaptive-select.json` | `confirm()` reads `selection_path`; `selection.selected` | final PEPS/RFCS pair | n/a | commit history does not record execution chronology |
| 23 | "11-candidate configuration search (10,582 ms of builds)" | Candidate search over 11 evaluated configurations including two controls; 10,582 ms is the sum of reported build durations, not a complete search wall-clock cost | `adaptive-select.json` | `validation_evaluations.*.build_ms` | validation `bips`, 11 configurations | sum over 11 = 10,582.009311 ms | target construction, policy update overhead and orchestration are not charged |
| 24 | Register: "did not establish a necessary advantage" | "did not demonstrate a reproducible advantage over the constant all-compact control under the reported measurement conditions" | `adaptive-confirm.json` | `families.*.evaluations.*` | PEPS and RFCS | 17 and 100 revisions | provisional entry; no independent reproduction |
| 25 | Register: "incomplete retained query-level timing observations" | "unavailable query-level timing and successful oracle-check records for the BIPs baseline comparison" | `equiv-bips-zstd.json` | `families.bips.validation`, `...timings.*` | `bips` equivalent baseline | 5 block totals; 180 checked | per-query rows and per-check records do not exist |
| 26 | Register: "There is no hosted CI run" | "No hosted CI run has been independently verified for this evidence revision" | `.github/workflows/cdg-integrated-experiment.yml` | n/a | GitHub Actions | n/a | failure to observe a run is not proof that none exists |
| 27 | `cohort_equiv.py`: "Feature-equivalent arms" | "Common-operation arms on a frozen cohort family" | `cohort_equiv.py` | docstring line 2 | `bips` | n/a | only `arm.count()` is timed |
| 28 | `adaptive_bench.py`: "A selector never changes retrieval semantics: every policy's counts are checked..." | Before timing, each policy's active-scope and all-history per-revision counts are checked against the oracle; spans are not checked here | `adaptive_bench.py` | `_evaluate_policy` | all policies | all queries in the family | counts only; no span check in this harness |
| 29 | `adaptive_bench.py`: "exact compact/full byte ratio ... exact ... latency ratio" | "measured" byte ratio (a byte-accounting estimate) and "measured" count-latency ratio | `adaptive_bench.py`, `adaptive-select.json` | `bytes_ratio`, `latency_ratio` | development targets | 9 development rows | ratios are estimates from one-document active scopes |
| 30 | `paired_ci.py`: intervals are descriptive because three arms "stored the same thing" | The three arms recorded the same aggregate counts; an interval can exclude 1.0 without a representation difference; no calibrated noise floor; intervals are descriptive | `paired_ci.py`, `adaptive-confirm.json` | `families.peps.evaluations.*.representations` | PEPS | 13/4 per policy; 5 block ratios | aggregate counts only; no per-revision trace |
| 31 | "the other learned policies 2.025x-2.686x" | The other **storage-reducing** learned policies span 2.025x-2.686x; `lagrangian_4` is excluded because it compacted nothing and reduced durable bytes by -0.7% | `adaptive-select.json` | `validation_evaluations.lagrangian_4.latency_ratio_vs_positional`, `...storage_reduction_vs_positional` | validation `bips`, 11 configurations | positional p50; 32 revisions, 28 targets | `lagrangian_4` is a non-compacting configuration, not a storage-reducing competitor |

## 4. Static verification of every quantitative table

| table or claim | source | what was checked | result |
|---|---|---|---|
| Exactness: 174 tests | test suite | not executed in R1 or R2 | author-reported; unchanged |
| Exactness: 100,000 comparisons, 0 mismatches | `randomized.json` | `requested_comparisons` 100,000, `total_comparisons` 100,000, `mismatches` 0, `negative_controls_all_detected` true | match |
| Exactness: 180 checks, 0 failures | `equiv-bips-zstd.json` | `validation.checked` 180, `validation.failures` empty | match (arm/query cases, not scalar assertions) |
| Span-codec table (5 codecs) | `span-bench.json` | `families.bips.runs.*.durable_bytes`, `reduction_vs_varint`, `reopen_decode_p50_ms` | match: 290,836 / 229,399 / 520,213 / 950,294 / 159,769 B; 21.12% and 45.06% lower; decode 3.358 / 1.020 / 0.412 / 0.555 / 3.243 ms |
| Isolated retrieval table (4 rows) | `isolated.json` | compact and positional arms on `dev_docs` and `bips`: p50/p95/p99, durable bytes, reduction | match |
| Cache-ablation table (3 rows) | `isolated.json`, `isolated-bips-cold.json`, `shared-bench.json` | warm 0.0370 / 2.05x; cold 0.0371 / 2.03x; query cache 0.01317 / 0.57x at 209,076 B | match; the query-cache row is a different engine configuration |
| Validation Pareto table (3 rows) | `adaptive-select.json`, `pareto.json` | latency ratio and storage reduction for `lagrangian_2`, `analytic`, `fixed` | match: 1.905x/31.17%, 2.048x/31.45%, 2.434x/31.45% |
| Out-of-family table (8 rows) | `adaptive-confirm.json` | p50 ratio, p95, p99, storage reduction, representation counts | 5 values corrected (rows 4-8 above); all other cells match |
| Cost accounting | `adaptive-select.json` | update p50 31.109/15.790 ms; ridge fit 0.18722 ms; GBDT fit 0.478796 ms; inference 0.037454/0.036161 ms; model 848/3,247 B; build sum 10,582.009311 ms over 11 configurations | match; terminology corrected |
| Equivalent baseline (3 rows) | `equiv-bips-zstd.json` | p50, durable bytes, ratios | p50 and bytes match; storage percentage corrected (row 1) |
| Storage figures | `isolated.json`, `adaptive-select.json`, `freebuff-cdg-002/shared.json` | 31.45% (1,139,870 -> 781,380); 82.86% (432,666 -> 74,178); 63.17% (567,472 -> 208,982) | match; the 63.2% figure is CDG-002, a different workload and denominator |
| Cohort | `cohort.json` | 13/32/17/100 revisions; 13/32/17/100 unique digests; 68,549/110,808/136,210/459,557 tokens; 0 shared digests across six pairs | match |
| Bootstrap | `paired-ci.json`, `adaptive-confirm.json`, `equiv-bips-zstd.json` | 8 comparisons re-derived from block totals with seed 20261203 and 20,000 resamples | 8 of 8 match |
| Span-bench weaker run quoted in prose | `equiv-bips.json` | CDG 0.01866 ms / 567,606 B; FTS5 0.01942 / 657,920; gap 0.03272 / 601,322 | match |

The only stale numbers in the reviewed prose were the four positional
percentiles and one RFCS p50 ratio. Two prose summaries also needed
qualification: the sentence that put the FTS5/CDG mean below 1.25x, and the
learned-policy range that omitted the non-compacting `lagrangian_4`. No other
table cell contradicted its artifact.

## 5. Wording that did not change, and why

- **The repository-disjoint, repeatedly evaluated out-of-family
  classification is kept.** It is the accurate description of PEPS and RFCS:
  they were never used to fit or select the policy, and they were evaluated at
  least three times, twice before the final policy existed.
- **The failure to demonstrate superiority is kept.** No equivalence margin was
  set or tested, so the result is not a proof of equivalence.
- **The gap trade-off is kept.** CDG is 1.587x faster and 6.75% larger than the
  gap arm; the gap arm is 6.33% smaller and slower. Neither dominates.
- **The 63.2% figure is kept only as a labelled CDG-002 number.** It is not a
  CDG-003 measurement.

## 6. What remains blocked

These prevent stronger certification, not a bounded provisional negative
result:

1. Independent execution of the 174 tests, the 100,000-comparison randomized
   campaign and the 180 oracle checks.
2. Hosted CI verification for the evidence revision; no run has been observed.
3. Unavailable query-level timings and per-check oracle records for the `bips`
   baseline comparison.
4. An untouched prospective confirmation family.
5. Interleaved, order-randomised, replicated measurements with a calibrated
   noise estimate.
6. Complete adaptive cost accounting: selected-policy update overhead, target
   construction and the full search cost.
7. Concurrent migration and power-loss testing.
8. Reconstruction of cohort digests against the pinned upstream clones.
9. Prior-art investigation and independent implementation review.

No merge and no claim of reproduction is made here. The independent review of
`68470bf` accepted the bounded negative result; see `independent-review-r2.md`.

## 7. Commands used

```bash
git rev-parse HEAD
git log --oneline -6
git ls-tree -r c74eb25 -- research/campaigns/freebuff-cdg-003
git diff --stat c74eb25..HEAD -- 'research/campaigns/freebuff-cdg-003/*.json'
git diff --check
python3 -m py_compile benchmarks/integrated/paired_ci.py \
  benchmarks/integrated/cohort_equiv.py benchmarks/integrated/adaptive_bench.py
```

The arithmetic checks read the committed JSON with `json.load` and recomputed
the ratios, sums and percentages listed above. They wrote no file.
