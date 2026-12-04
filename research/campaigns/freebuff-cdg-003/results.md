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

- Full suite: **171 tests, OK**.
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
| varint (old) | 290,836 | 0.0% | 3.934 ms |
| bitpacked (default) | 229,399 | **21.1% lower** | 1.152 ms |
| delta16 | 520,213 | 78.9% higher | 0.395 ms |
| packed32 | 950,294 | 226.7% higher | 0.560 ms |
| zstd_varint | 159,769 | **45.1% lower** | 3.909 ms |

`zstd_varint` is the smallest codec and is available in the pinned environment,
but it depends on `zstandard`; `bitpacked` remains the dependency-free default.
The same ordering holds for `dev_docs` and `peps` (see `span-bench.json`).

## Isolated compact retrieval (warm, reference cache on)

Five randomized paired blocks; every arm in its own process.

| family | arm | p50 | p95 | p99 | durable bytes | storage vs positional |
|---|---|---:|---:|---:|---:|---:|
| dev_docs | positional | 0.0172 ms | 0.0305 | 0.0369 | 781,487 | — |
| dev_docs | compact | 0.0285 ms | 0.0415 | 0.0458 | 551,118 | **29.5% lower** |
| bips | positional | 0.0182 ms | 0.0292 | 0.0384 | 1,139,870 | — |
| bips | compact | 0.0370 ms | 0.0486 | 0.0500 | 781,380 | **31.5% lower** |

p50 ratios: 1.66x on development, 2.03x on validation. The paired block-total
median ratios are 1.48x on development (bootstrap 95% CI [1.41x, 1.55x]) and
1.84x on bips ([1.63x, 1.90x]); the p50 view is more conservative than the
block-total view here. The 2x p50 target is not met on validation in this
isolated run, and it is not met out-of-sample.

Cache ablation on bips (same five-block workload):

| variant | p50 | ratio to positional | storage |
|---|---:|---:|---:|
| compact, warm reference cache | 0.0470 ms | 2.03x | 209,076 B |
| compact, `posix_fadvise` cold file pages | 0.0510 ms | 2.20x | 209,076 B |
| compact, bounded query-result cache | 0.0132 ms | 0.57x | 209,076 B |

`posix_fadvise` is not a privileged global page-cache flush; it is reported as
an approximation. Query-result caching is an optional feature and is reported
separately rather than used to claim cold-path performance. Peak RSS is sampled
after the timed workload; span decode timing is measured after closing and
reopening the SQLite span table, not from an in-memory cache.

## Adaptive representation selection

Targets are measured on one-document active-scope histories: each document is
built in commit order so the active set contains exactly the target revision,
matching the active-scope workload used for evaluation rather than a
revision-range workload with a different fixed tokenization cost. Full-byte
targets use the positional frame plus record overhead; compact targets use the
shared blob plus record overhead (the full store does not contain the shared
blob). Selection was done only on `dev_docs` (fit) and `bips` (policy choice).
The rule was: minimum durable bytes among policies whose active-count p50 was at
most 2x positional on validation. Selection chose ridge because it measured
1.965x while retaining 31.4% storage reduction; `lagrangian_2` measured 2.037x.
This is a boundary result, not a stable win.

Confirmation (first and only use of these families for evaluation):

| family | policy | compact revisions | p50 ratio | p95 | p99 | storage vs positional |
|---|---|---:|---:|---:|---:|---:|
| peps (17 rev) | positional | 0 | 1.00x | 0.0359 | 0.0813 | — |
| peps | fixed (0.10) | 13/17 | **2.29x** | 0.0578 | 0.1063 | **27.7% lower** |
| peps | selected ridge | 8/17 | 2.27x | 0.0584 | 0.1080 | 18.3% lower |
| peps | all compact | 13/17 | 2.33x | 0.0613 | 0.1063 | 27.7% lower |
| rfcs (100 rev) | positional | 0 | 1.00x | 0.0363 | 0.0672 | — |
| rfcs | fixed (0.10) | 51/100 | **3.69x** | 0.1059 | 0.1496 | **16.2% lower** |
| rfcs | selected ridge | 35/100 | 3.93x | 0.2582 | 1.7816 | 11.4% lower |
| rfcs | all compact | 96/100 | 3.37x | 0.0879 | 0.1375 | 32.0% lower |

The learned selector did **not** produce a stable improvement. On peps it was
slightly faster than fixed (2.27x vs 2.29x) but stored only 8/17 compact
revisions (18.3% reduction vs 27.7%). On rfcs it was both slower and smaller
(3.93x, 11.4% vs 3.69x, 16.2%). The fixed threshold therefore dominates or
matches it on the larger confirmation family. Training cost was 0.19 ms for
ridge and 0.48 ms for GBDT; inference over 28 validation rows was 0.03 ms;
stored models were 847 B (ridge) and 3,276 B (GBDT). These costs are too small
to explain the result and are included in the artifact.

No confirmation data was used to change the rule, the threshold, the model or
the Lagrangian price after this measurement.

## Equivalent-baseline target

Frozen `bips` family, same CDC source store, same revisions and queries; native
FTS5 loaded, exact spans for all arms.

Strongest equivalent baseline (`zstd_varint` span table for FTS5 and gap):

| arm | count p50 | speed vs CDG | durable bytes |
|---|---:|---:|---:|
| CDG positional | 0.02069 ms | 1.00x | 567,606 |
| native FTS5 + zstd spans | 0.02143 ms | 0.97x | 588,290 |
| R300 gap + zstd spans | 0.03263 ms | 0.63x | 531,692 |

With the weaker `bitpacked` span table the same run gave CDG 0.01866 ms /
567,606 B, FTS5 0.01942 ms / 657,920 B and gap 0.03272 ms / 601,322 B.
CDG is about **1.0x** faster than the strongest FTS5 arm (a parity-level
difference, not a proven 1.25x), **3.5% smaller** than FTS5, and **6.7% larger**
than the gap arm once the strongest span codec is used. The acceptance target
of 1.25x retrieval speed and 20% lower storage is therefore **not achieved**.
The compact representation does reach 63.2% lower index storage relative to the
same CDG positional store, but its retrieval is slower; it is not a free trade.

## Failed hypotheses and retained negatives

- Endpoint-only copied-window counting undercounted repeated tokens (`a a a`
  reported 3 instead of 7) and was slower. It was removed. All 41 minimized
  witnesses are retained under `counterexamples/boundary-candidate/`, and one
  is pinned as a regression test.
- A region-interval rewrite of anchor scanning was slower than the per-occurrence
  pointer scan and was reverted.
- The adaptive policy did not beat the fixed threshold out-of-sample; ridge
  stored fewer compact revisions and lost both latency and storage.
- The compact p50 target is met on the validation family but not on either
  confirmation family. No workload was changed to force the target.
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
  benchmarks/integrated/cohort_equiv.py --families bips --blocks 3
```

The pinned clones are intentionally outside version control; `CDG_BIPS_REPO`,
`CDG_PEPS_REPO` and `CDG_RFCS_REPO` override their locations. Raw outputs are
the JSON files in this directory. No numbers in this report were typed from an
earlier run; the report was generated from the committed artifacts.

## Hosted status

GitHub Actions cannot be dispatched or observed from this workspace (no
authenticated `gh`). `actionlint` is clean locally, the same native build and
test commands pass locally, and the workflow file is committed for hosted
execution. Hosted CI status is therefore **unknown**, not claimed green.
