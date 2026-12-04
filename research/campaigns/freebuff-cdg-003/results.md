# CDG-FB-003 — integration, independent verification and adaptive selection

Status: **negative on the 1.25x / 20% target; positive on exactness, storage,
reproducibility and migration.** This report records what was measured, not what
was hoped for.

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
- Added safe migration of legacy compressed source mappings to
  `source_map_sha256`, with idempotence and interrupted-publication tests.
- Retained minimized counterexamples from the rejected boundary-candidate
  shortcut; one is a regression test.

## Exactness

- Full suite: **174 tests, OK**.
- Randomized differential campaign: **100,000 comparisons, 0 mismatches**, all
  false-candidate negative controls detected (`randomized.json`).
- Every timed arm is checked against `cdg.oracle` for active and all-history
  scopes before its clock is read.
- Feature-equivalent bips: 180 arm/query checks, 0 failures, including exact
  byte-span equality across CDG, native FTS5 and the R300 gap cursor.
- No confirmation data was read by model fitting or policy selection. The
  selection file was written before the confirmation command was run.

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

Five randomized paired blocks; every arm in its own process.

| family | arm | p50 | p95 | p99 | durable bytes | storage vs positional |
|---|---|---:|---:|---:|---:|---:|
| dev_docs | positional | 0.0172 ms | 0.0305 | 0.0369 | 781,487 | — |
| dev_docs | compact | 0.0285 ms | 0.0415 | 0.0458 | 551,118 | **29.5% lower** |
| bips | positional | 0.0181 ms | 0.0285 | 0.0311 | 1,139,870 | — |
| bips | compact | 0.0370 ms | 0.0479 | 0.0574 | 781,380 | **31.5% lower** |

p50 ratios: 1.66x on development, 2.05x on validation. The paired block-total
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
1.85x warm (95% CI [1.74, 1.87]) and 1.75x cold ([1.69, 1.84]) against
positional, with 31.4% lower durable bytes. The query-cache row is a different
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
the other learned policies 2.025x-2.686x. Selection chose `lagrangian_2`. The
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
this validation run. The frontier shows the selection is a genuine
latency/storage trade-off point, not that it generalizes; confirmation is the
test of that.

Confirmation evaluation (these families were never used for model fitting or
policy selection; repeated evaluation runs occurred while correcting target
extraction, and every run is retained or summarized here):

| family | policy | compact revisions | p50 ratio | p95 | p99 | storage vs positional |
|---|---|---:|---:|---:|---:|---:|
| peps (17 rev) | positional | 0 | 1.00x | 0.0334 | 0.0791 | — |
| peps | fixed (0.10) | 13/17 | **2.38x** | 0.0661 | 0.1154 | **27.7% lower** |
| peps | selected (`lagrangian_2`) | 13/17 | 2.31x | 0.0680 | 0.1140 | 27.5% lower |
| peps | all compact | 13/17 | 2.45x | 0.0908 | 0.1327 | 27.7% lower |
| rfcs (100 rev) | positional | 0 | 1.00x | 0.0337 | 0.0746 | — |
| rfcs | fixed (0.10) | 51/100 | **3.25x** | 0.0891 | 0.1252 | **16.2% lower** |
| rfcs | selected (`lagrangian_2`) | 96/100 | 3.22x | 0.0829 | 0.1215 | 31.9% lower |
| rfcs | all compact | 96/100 | 3.23x | 0.0864 | 0.1197 | 32.0% lower |

The selected Lagrangian policy made the same decision as all-compact on most
confirmation revisions: 13/17 on peps and 96/100 on rfcs. On rfcs it
beat the fixed threshold on paired blocks: selected/fixed 0.964, 95% CI
[0.945, 0.983], at 31.9% vs 16.2% storage reduction. Keeping 49 full frames
bought no measurable latency. On peps the
same three policies made identical 13/17 decisions and were within noise
(selected/fixed paired ratio 0.993, 95% CI [0.939, 1.047]). The rfcs
selected/all-compact ratio was 0.998 [0.979, 1.019], so the learned policy was
indistinguishable from compacting everything. The learned policy did **not** beat the
constant all-compact representation, so its value is not established; a fixed
"compact everything" control is simpler and equally good on these families.
Update cost was **not** free: validation compact updates were 31.1 ms p50
versus 15.8 ms positional (development 49.9 vs 30.6 ms). Training cost was
0.19 ms for ridge and 0.48 ms for GBDT; inference over the 9 development
training rows was 0.036-0.037 ms; stored models were 848 B (ridge) and 3,247 B
(GBDT).

No confirmation data was used to change the rule, the threshold, the model or
the Lagrangian price after this measurement.

## Equivalent-baseline target

Frozen `bips` family, same CDC source store, same revisions and queries; native
FTS5 loaded, exact spans for all arms.

Strongest equivalent baseline (`zstd_varint` span table for FTS5 and gap):

| arm | count p50 | speed vs CDG | durable bytes |
|---|---:|---:|---:|
| CDG positional | 0.01831 ms | 1.00x | 567,606 |
| native FTS5 + zstd spans | 0.02081 ms | 0.88x | 588,290 |
| R300 gap + zstd spans | 0.02906 ms | 0.63x | 531,692 |

A separate run with the weaker `bitpacked` span table gave CDG 0.01866 ms /
567,606 B, FTS5 0.01942 ms / 657,920 B and gap 0.03272 ms / 601,322 B.
Per-query p50 gives CDG a **1.14x** speed advantage over the strongest FTS5
arm; paired block totals give a mean 1.40x (95% CI [1.20, 1.79], inflated by
one slow FTS5 block) and a median 1.20x. Neither estimate reaches 1.25x at the
lower end of a defensible interval. CDG is **3.5% smaller** than FTS5 and **6.7% larger** than
the gap arm once the strongest span codec is used. The acceptance target
of 1.25x retrieval speed and 20% lower storage is therefore **not achieved**.
The compact representation does reach 63.2% lower durable-byte storage (82.9%
lower serialized-index bytes) relative to the same CDG positional store, but
its retrieval is slower; it is not a free trade.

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
- The learned Lagrangian policy did not beat the constant all-compact
  representation; its apparent win over the fixed threshold on rfcs is really a
  win for compacting everything, with no evidence that learning was necessary.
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
execution. Hosted CI status is therefore **unknown**, not claimed green.
