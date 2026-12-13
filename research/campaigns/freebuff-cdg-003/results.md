# CDG-FB-003 — integration, author-reported verification and adaptive selection

Status: **negative on the 1.25x / 20% target; exactness, storage and migration
results are author-reported, not independently reproduced.** This report records
what was measured, not what was hoped for. Claims about confirmation, statistics
and cost accounting are downgraded in `reconciliation-addendum.md`
(CDG-FB-003-R1); read that addendum first.

This text is at CDG-FB-003-R2. The R2 change is documentation only: no
measurement artifact, production file, policy, threshold or acceptance
criterion changed. The static reconciliation and the R1 blocker closure are in
`reconciliation-r2.md`.

Starting evidence commit: `44c86326af2a8c2fea1b73f6a412e041bc7c8d86`.

## What changed

- Merged `origin/main` (17 commits) into the Freebuff branch without rewriting
  or deleting historical campaign evidence. The merge commit is `4ccc95b`.
- Replaced unsupported Actions arithmetic (`${{ 20261202 + matrix.runner }}`)
  with explicit matrix `seed` values. `actionlint` 1.7.7 exits 0.
- Native FTS5 is mandatory in CI and in `test_baseline_contract.py`; it is built
  from the pinned SQLite amalgamation and can no longer silently skip. The only
  development escape is the explicit `CDG_ALLOW_MISSING_NATIVE=1`.
- Added a frozen, repository-split cohort (manifest `cohort.json`): development
  `dev_docs` (13 revisions, 68,549 tokens), validation `bips` (32, 110,808),
  confirmation `peps` (17, 136,210) and `rfcs` (100, 459,557). Source hashes do
  not overlap across families; every revision digest is checked on load.
- Added lossless span codecs (`varint`, `bitpacked`, `delta16`, `packed32`,
  `zstd_varint`) with corruption rejection; `bitpacked` is the persisted default.
- Added constrained representation policies: fixed threshold, analytic cost,
  ridge, small GBDT and Lagrangian selection, with persisted models and explicit
  training/inference/model-byte accounting.
- Added an isolated per-arm subprocess harness recording build, reopen, update,
  peak/steady RSS, sampled peak temporary disk, durable bytes, p50/p95/p99,
  warm/cold (`posix_fadvise`) runs, cache accounting and exactness checks.
- Added migration of legacy compressed source mappings to
  `source_map_sha256`. It publishes applicable bindings for eligible non-deleted
  compressed-source records through atomic manifest replacement. The retained
  interruption test injects a failure before publication and checks that the
  previous manifest remains unchanged; failures during or after replacement,
  concurrent migration and power loss are not established.
- Retained minimized counterexamples from the rejected boundary-candidate
  shortcut; one is a regression test.

## Exactness

- Full suite: **174 tests, OK**.
- Randomized differential campaign: **100,000 comparisons, 0 mismatches**, all
  false-candidate negative controls detected (`randomized.json`).
- The equivalent-baseline harness (`cohort_equiv.py`) checks each arm on the
  active scope only: counts and exact byte spans against `cdg.oracle`. The
  all-history checks quoted here come from the adaptive harness, not from that
  file.
- Common-operation bips baseline: 180 active-scope arm/query cases (3 arms x
  60 queries), 0 failures. Each case checks per-revision counts and exact byte
  spans against the independent oracle before timing. That is 180 arm/query
  cases, not 180 scalar assertions, and the artifact keeps the count and the
  empty failure list, not per-query check records.
- Model fitting read `dev_docs` only and policy choice read `bips` only. The
  confirmation families were evaluated more than once, twice before the final
  policy was chosen; they are repository-disjoint, repeatedly evaluated
  out-of-family results, not untouched prospective confirmation (see
  `reconciliation-addendum.md` section 4).

## Span-table baseline optimisation (bips)

Lossless SQLite span table, same rows, same oracle checks:

| codec | durable bytes | vs varint | reopen decode p50 |
|---|---:|---:|---:|
| varint (old) | 290,836 | 0.0% | 3.358 ms |
| bitpacked (default) | 229,399 | **21.1% lower** | 1.020 ms |
| delta16 | 520,213 | 78.9% higher | 0.412 ms |
| packed32 | 950,294 | 226.7% higher | 0.555 ms |
| zstd_varint | 159,769 | **45.1% lower** | 3.243 ms |

`zstd_varint` is the smallest codec and is available in the pinned environment,
but it depends on `zstandard`; `bitpacked` remains the dependency-free default.
The same ordering holds for `dev_docs` and `peps` (see `span-bench.json`).

## Isolated compact retrieval (warm, reference cache on)

Five sequentially executed blocks per arm, each in its own process, with
randomized query order inside each block. Arm order was not randomized or
interleaved; block-index ratios are descriptive.

| family | arm | p50 | p95 | p99 | durable bytes | storage vs positional |
|---|---|---:|---:|---:|---:|---:|
| dev_docs | positional | 0.0172 ms | 0.0305 | 0.0369 | 781,487 | — |
| dev_docs | compact | 0.0285 ms | 0.0415 | 0.0458 | 551,118 | **29.5% lower** |
| bips | positional | 0.0181 ms | 0.0285 | 0.0311 | 1,139,870 | — |
| bips | compact | 0.0370 ms | 0.0479 | 0.0574 | 781,380 | **31.5% lower** |

p50 ratios: 1.65x on development, 2.05x on validation. The paired block-total
median ratios are 1.48x on development (bootstrap 95% CI [1.41x, 1.55x]) and
1.85x on bips ([1.74x, 1.87x]); the p50 view is more conservative than the
block-total view here. The 2x p50 target is narrowly missed on validation in
this isolated run, and it is not met out-of-sample.

Cache ablation on bips (same five-block workload):

| variant | p50 | ratio to positional | storage |
|---|---:|---:|---:|
| compact, warm reference cache | 0.0370 ms | 2.05x | 781,380 B |
| compact, `posix_fadvise` cold file pages | 0.0371 ms | 2.03x | 781,380 B |
| compact, bounded query-result cache (other store) | 0.0132 ms | 0.57x | 209,076 B |

`posix_fadvise` is not a privileged global page-cache flush; it is reported as
a conservative cold-file hint. The warm and cold rows come from
`isolated.json` and `isolated-bips-cold.json`; their paired block ratios are
1.85x warm (95% CI [1.74, 1.87]) and 1.75x cold ([1.69, 1.84]) against positional, with 31.45% lower durable bytes. The query-cache row is a different
engine configuration from `shared-bench.json` and is not directly comparable
to the other two rows. Peak RSS is sampled after the timed workload; span
decode timing is measured after closing and reopening the SQLite span table,
not from an in-memory cache.

## Adaptive representation selection

Targets are measured on one-document active-scope histories: each document is
built in commit order so the active set contains exactly the target revision,
matching the active-scope workload used for evaluation rather than a
revision-range workload with a different fixed tokenization cost. Full-byte
targets use the positional frame plus record overhead; compact targets use the
shared blob plus record overhead (the full store does not contain the shared
blob). Selection was done only on `dev_docs` (fit) and `bips` (policy choice).
The rule was: minimum durable bytes among policies whose active-count p50 was at
most 2x positional on validation. Lagrangian with shadow price 2 met the bound
at 1.905x and 31.2% storage reduction; the fixed threshold measured 2.434x and
the other storage-reducing learned policies 2.025x-2.686x (`lagrangian_4` is
excluded: it compacted nothing and reduced durable bytes by -0.7%). Selection
chose `lagrangian_2`. The
result is noisy at the 2x boundary, so confirmation is reported in full and no
single winner is claimed.

The validation Pareto frontier (minimise latency ratio, maximise durable-byte
reduction) is derived in `pareto.json`:

| policy | latency ratio | storage reduction |
|---|---:|---:|
| `lagrangian_2` (selected) | 1.905x | 31.17% |
| analytic | 2.048x | 31.45% |
| fixed (0.10) | 2.434x | 31.45% |

All-compact, GBDT, ridge and the other Lagrangian prices were dominated on
this validation run. The observed frontier places `lagrangian_2` at the lowest
measured latency and a 31.17% storage reduction. `analytic` and `fixed` differ
by four durable bytes (781,383 and 781,379), so one run does not show a stable
underlying latency/storage frontier. Generalization is addressed only by the
repeated out-of-family evaluation below, not by this frontier.

Out-of-family families (repository-disjoint and **repeatedly evaluated**; they
were not used for model fitting or final policy selection, but earlier
confirmation artifacts existed before the final policy was chosen, so they are
not untouched prospective confirmation):

| family | policy | compact revisions | p50 ratio | p95 | p99 | storage vs positional |
|---|---|---:|---:|---:|---:|---:|
| peps (17 rev) | positional | 0 | 1.00x | 0.0386 | 0.0836 | — |
| peps | fixed (0.10) | 13/17 | **2.38x** | 0.0661 | 0.1154 | **27.7% lower** |
| peps | selected (`lagrangian_2`) | 13/17 | 2.31x | 0.0680 | 0.1140 | 27.5% lower |
| peps | all compact | 13/17 | 2.45x | 0.0908 | 0.1327 | 27.7% lower |
| rfcs (100 rev) | positional | 0 | 1.00x | 0.0354 | 0.0793 | — |
| rfcs | fixed (0.10) | 51/100 | **3.24x** | 0.0891 | 0.1252 | **16.2% lower** |
| rfcs | selected (`lagrangian_2`) | 96/100 | 3.22x | 0.0829 | 0.1215 | 31.9% lower |
| rfcs | all compact | 96/100 | 3.23x | 0.0864 | 0.1197 | 32.0% lower |

Representation counts differ by family and by policy (`adaptive-confirm.json`,
`families.*.evaluations.*.representations`). On peps all three policies recorded
13 compact and 4 full revisions. On rfcs `selected` and `all_compact` each
recorded 96 compact and 4 full, while `fixed` recorded 51 compact and 49 full.
These are matching aggregate counts. Exact revision-level decision identity is
an inference from the implementation and the eligibility conditions (the first
revision of each document has no reference), not a retained per-revision
decision trace. On rfcs the selected/fixed block-total ratio was 0.964, 95% CI
[0.945, 0.983], at 31.88% vs 16.15% storage reduction. Keeping 49 full frames
showed no measurable latency benefit in this comparison. On peps the three arms
recorded the same aggregate counts and differed by up to 6.0% in p50 (selected
0.04401 ms vs all-compact 0.04666 ms), with a selected/all-compact block-total
ratio of 0.893 (95% CI [0.855, 0.964]). Matching representation counts mean that
interval cannot be read as a representation effect. The experiment does not
isolate configuration effects from measurement variation and does not establish
a calibrated noise floor. The rfcs selected/all-compact ratio was 0.998
[0.979, 1.019]. The learned policy did **not demonstrate an advantage** over the
constant all-compact control under the reported measurement conditions, and
learning was not shown to be necessary. No equivalence margin was set or
tested, so this is a failure to demonstrate superiority, not proof of
equivalence.
Update cost was **not** free: validation compact updates were 31.1 ms p50
versus 15.8 ms positional (development 49.9 vs 30.6 ms). Training cost was
0.19 ms for ridge and 0.48 ms for GBDT; inference over the 9 development
training rows was 0.036-0.037 ms; stored models were 848 B (ridge) and 3,247 B
(GBDT), and model bytes sit inside the durable total (the manifest carries the
model). Cost accounting is **partial**: the update figure comes from a constant
compact engine without the policy, and target construction (37 rows, two stores
per document) and the candidate search over 11 evaluated configurations,
including two controls, are not charged to any reported total. The 10,582 ms
figure is the sum of the reported `build_ms` values for those 11 configurations,
not a complete configuration-search wall-clock cost. See
`reconciliation-addendum.md` section 8.

The confirmation implementation consumes an existing selection file. The final
committed selection and confirmation artifacts agree. Their exact execution
chronology is not independently established: selection and confirmation
artifacts were rewritten together in `cd58149`, `3b2ae7a` and `812ec6a`, so
earlier confirmation results existed before the final policy was chosen. No
clean, single-access prospective confirmation is claimed.

## Equivalent-baseline target

Frozen `bips` family, same CDC source store, same revisions and queries; native
FTS5 loaded, exact spans for all arms.

**Scope of the timed operation.** `cohort_equiv.py` validates active-scope counts
and byte spans, then times `arm.count(phrase, tokens)` only. Every speed figure
below is active-scope phrase-count latency. It is not end-to-end evidence
retrieval, span delivery, historical retrieval, update latency or receipt
generation. FTS5 and gap carry `historical: false` and `receipts: false` in the
storage artifact, so this is a common-operation comparison, not feature
equivalence.

Strongest equivalent baseline (`zstd_varint` span table for FTS5 and gap):

| arm | count p50 | count-speed vs CDG | durable bytes | durable vs CDG |
|---|---:|---:|---:|---:|
| CDG positional | 0.01831 ms | 1.00x | 567,606 | — |
| native FTS5 + zstd spans | 0.02081 ms | 1.137x slower | 588,290 | 3.64% larger |
| R300 gap + zstd spans | 0.02906 ms | 1.587x slower | 531,692 | 6.33% smaller |

A separate run with the weaker `bitpacked` span table gave CDG 0.01866 ms /
567,606 B, FTS5 0.01942 ms / 657,920 B and gap 0.03272 ms / 601,322 B.
Per-query p50 gives CDG a **1.14x** speed advantage over the strongest FTS5
arm; the descriptive block-index bootstrap gives a mean 1.40x (95% CI
[1.20, 1.79]) and a median 1.20x. The mean is sensitive to the unusually slow
second FTS5 block (block ratio 2.16576); the median is not. The p50 and the
median are below 1.25x; the mean is 1.40x and its interval spans [1.20, 1.79].
These are descriptive statistics from five sequentially executed blocks, not a
calibrated interval. CDG is **3.5% smaller** than FTS5 (FTS5 is 3.64% larger
than CDG).
Against the gap arm the result is a trade-off, not dominance: CDG is **1.587x
faster** and **6.75% larger**, while the gap arm is **6.33% smaller** and
slower. The stated target of 1.25x active-scope phrase-count speed and 20% lower
durable storage is therefore **not achieved**.

The compact representation stores 31.45% fewer durable bytes than the same CDG
positional store in the isolated `bips` run (781,380 B vs 1,139,870 B;
`isolated.json`), and 82.86% fewer serialized-index bytes in the adaptive
validation run (74,178 B vs 432,666 B; `adaptive-select.json`). Its active-scope
count latency is higher; it is not a free trade. The 63.2% figure that appeared here came from
the earlier CDG-002 campaign (`freebuff-cdg-002/shared.json`, `bips`: 567,472 B
positional to 208,982 B compact shared + CDC), a different workload,
configuration and denominator. It is not a CDG-003 measurement.

## Compact-path ablations and limits

Implemented and measured: rarest-anchor candidate selection, exact
anchor-candidate verification, a bounded reference cache, an optional bounded
query-result cache (0.57x latency at 209,076 B in the cache-enabled store), and
separate warm/`posix_fadvise` cold runs. The query cache is off by default
because its memory is charged and it changes the measured store.

Not pursued after profiling: galloping search, Elias-Fano postings, SIMD
verification and hybrid posting-list materialisation. The compact path spends
its time in candidate-window verification, not in long posting intersections;
the phrase posting lists are already small, and Python-level galloping would
add branches without removing verification work. These remain untested
hypotheses, not claimed wins. No workload was selected to make a missing
optimization look effective.

## Failed hypotheses and retained negatives

- Endpoint-only copied-window counting undercounted repeated tokens (`a a a`
  reported 3 instead of 7) and was slower. It was removed. All 41 minimized
  witnesses are retained under `counterexamples/boundary-candidate/`, and one
  is pinned as a regression test.
- A region-interval rewrite of anchor scanning was slower than the per-occurrence
  pointer scan and was reverted.
- The learned Lagrangian policy did not demonstrate an advantage over the
  constant all-compact representation. On rfcs the selected/all-compact interval
  includes 1.0, and the apparent gain over the fixed threshold matches what the
  all-compact control achieves. The constant control shows a similar observed
  outcome; this is not independent reproduction or demonstrated equivalence, and
  the cause of the fixed-threshold gap is not isolated. No causal attribution is
  made.
- Compact updates cost about 2x positional updates on the validation family.
- The compact p50 target is not met on the validation family in the final
  isolated run (2.05x) and is not met on either confirmation family. No
  workload was changed to force the target.
- True page-cache-cold and power-loss durability are not claimed; only
  `posix_fadvise` and process-interruption semantics were tested.

## Reproduction

```bash
python3 -m venv .venv-test
.venv-test/bin/pip install zstandard==0.25.0
CDG_FTS_EXTENSION=/path/to/phrasecount2.so \
PYTHONPATH=.:tests/integrated .venv-test/bin/python -m unittest discover \
  -s tests/integrated -p 'test_*.py'

PYTHONPATH=.:tests/integrated .venv-test/bin/python tests/integrated/randomized.py \
  --comparisons 100000 --seed 20261203 \
  --out research/campaigns/freebuff-cdg-003/randomized.json

PYTHONPATH=.:benchmarks/integrated .venv-test/bin/python \
  benchmarks/integrated/span_bench.py --families dev_docs,bips,peps

PYTHONPATH=.:benchmarks/integrated .venv-test/bin/python \
  benchmarks/integrated/isolated.py --families dev_docs,bips \
  --configs positional,compact,adaptive --blocks 5

PYTHONPATH=.:benchmarks/integrated .venv-test/bin/python \
  benchmarks/integrated/adaptive_bench.py --phase select --blocks 5 \
  --out research/campaigns/freebuff-cdg-003/adaptive-select.json
PYTHONPATH=.:benchmarks/integrated .venv-test/bin/python \
  benchmarks/integrated/adaptive_bench.py --phase confirm --blocks 5 \
  --selection research/campaigns/freebuff-cdg-003/adaptive-select.json \
  --out research/campaigns/freebuff-cdg-003/adaptive-confirm.json

CDG_FTS_EXTENSION=/path/to/phrasecount2.so \
PYTHONPATH=.:benchmarks/integrated .venv-test/bin/python \
  benchmarks/integrated/cohort_equiv.py --families bips --blocks 5 \
  --codec zstd_varint --out research/campaigns/freebuff-cdg-003/equiv-bips-zstd.json

PYTHONPATH=.:benchmarks/integrated .venv-test/bin/python \
  benchmarks/integrated/isolated.py --families bips \
  --configs positional,compact,adaptive --blocks 5 --cold \
  --out research/campaigns/freebuff-cdg-003/isolated-bips-cold.json

PYTHONPATH=.:benchmarks/integrated .venv-test/bin/python \
  benchmarks/integrated/paired_ci.py
PYTHONPATH=.:benchmarks/integrated .venv-test/bin/python \
  benchmarks/integrated/pareto.py
```

The pinned clones are intentionally outside version control; `CDG_BIPS_REPO`,
`CDG_PEPS_REPO` and `CDG_RFCS_REPO` override their locations. Raw outputs are
the JSON files in this directory; those files are authoritative. The Markdown
tables are a maintained snapshot, reconciled against the JSON after the last
harness change. Repeated select/confirm runs during debugging are evidence,
not a claim that confirmation was opened only once.

## Hosted status

GitHub Actions cannot be dispatched or observed from this workspace (no
authenticated `gh`). `actionlint` is clean locally, the same native build and
test commands pass locally, and the workflow file is committed for hosted
execution. No hosted CI run has been observed for this evidence revision;
status is not claimed green. This also blocks merge clearance.
