# R294-R300 pre-registered protocol

Written **before** any R294 measurement. Experiment identifiers are `R294-*`
inside the integrated branch `research/round-294-300-integration`; imported
records keep their own identifiers (`R293`, `R290`, `R292-FTS5`, `R292`).

## Contracts

Two query contracts are measured separately and never mixed:

* **all-history** — `run_phrase(q, None)`, every content id in the archive is a
  candidate. This is the full historical retrieval semantics.
* **active-set** — `run_phrase(q, head_active_set)`, the head-revision document
  set. R293's promotions are valid only under this contract.

Correctness is defined by an independent destination scan
(`archive294.brute_counts` / `promotion.Scanner`), which shares no code with any
index under test.

## Budget (hard)

| item | value |
| --- | --- |
| total campaign CPU | 3,600 s |
| workers | 2 |
| expensive configurations | ≤ 60 |
| verification reserve | ≥ 30% (1,080 s) |

Upper-level allocations: recovery/calibration 10%, baseline tests 20%, candidate
screening 25%, finalist measurement 15%, verification 30%. These are ceilings,
not entitlements. A configuration whose calibrated estimate does not fit
`remaining − reserve` is rejected **before launch** and recorded as
`rejected_before_launch`. Every launched attempt is charged, including failed
and killed ones; no attempt may be restarted for free.

## Staged design

* **Stage A** — correctness on both contracts plus complete retained-byte
  accounting (payload, headers, directory, lexicon, DF index, manifest, source).
* **Stage B** — operation-count screening and a short wall-clock trial; no
  promotion decisions are taken here.
* **Stage C** — paired randomised timing of at most 8 finalists, 30 repetitions,
  arm order reshuffled per repetition. Stateless (cache cleared per query) and
  repeated-query passes are reported separately. `stateless` is **not** called
  cold storage: no storage cache is controlled.
* **Stage D** — independent falsification: a separately frozen query salt
  (`CDG-R294-final-v1|`), independent scanner, zero-mismatch requirement, rebuild
  digest equality, and a payload mutation control.

## Promotion gates

A candidate may be promoted only if all hold:

1. **P1 exact parity** — zero mismatches on both contracts on the dev plan and on
   the frozen falsification plan.
2. **P2 complete accounting** — declared bytes equal audited bytes; every
   retained structure charged once.
3. **P3 reproducible serialisation** — identical digest across independent
   rebuilds.
4. **P4 matched baseline functionality** — same tokenizer, sources, version
   domain and query set as the baseline it is compared to.
5. **P5 no known correctness failures** and no holdout leakage (no tuning against
   any disclosed holdout).
6. **P6 report-to-artifact consistency** — every number in `REPORT.md` is read
   from a raw file.

## Advancement categories (kept separate)

* **S1 storage** — ≥10% lower complete archive bytes with no material latency
  regression (paired ratio CI upper bound ≤ 1.10).
* **S2 latency** — ≥15% lower end-to-end latency (paired ratio CI upper bound
  ≤ 0.85) with no material storage regression (≤ +10% complete bytes).
* **S3 new Pareto point** — strictly better on one axis and not worse on the
  other than every measured point.

A new Pareto point is **not** automatically a dominant algorithm.

## Reporting rules

* Percentages: `speedup = 1/ratio` and `latency_reduction = 1 − ratio` are always
  both stated. A 1.55× speedup is a 35.5% latency reduction.
* Configurations that are not timed are reported as
  `not_timed_budget_screened`. They are never described as dominated.
* Complete-archive bytes and index-only bytes are separate columns.
* Aborted CPU is reported from the controller ledger, not estimated.
* Warm-path (repeated-query) regressions are reported next to stateless medians.

## Statistics

Per query, the paired ratio is `median_candidate / median_baseline` over the 30
repetitions. The summary statistic is the median of those ratios; the 95%
interval is a 10,000-resample bootstrap over queries. A performance claim needs
the interval to exclude the stated threshold.

## Declared limits

* AP corpus is absent; no AP number is measured here and no AP claim is made.
* No Lean toolchain: proofs are paper/computational only.
* The partition oracle is exact only for additive costs; the shared-vector
  counterexample records where the objective is not additive.
* Continuous execution is unavailable in this environment; a separately reviewed
  operational proposal is added to the lab proposal queue instead of a workflow.
