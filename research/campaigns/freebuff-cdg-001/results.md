# Results

All numbers below were produced in this workspace on 2026-12-03. Nothing here is a claim about
other hardware, other corpora, or cold-cache behaviour.

## Environment

- Python 3.12.3, SQLite 3.45.1 with FTS5, gcc 13.3.0, git 2.43.0
- 2 vCPU, ~3.9 GiB RAM, Linux x86_64
- Engine: standard library only
- Native FTS5 baseline: vendored `phrasecount.c` compiled against SQLite 3.45.1 amalgamation
  headers (`gcc -O2 -fPIC -shared -I<hdr> benchmarks/integrated/phrasecount.c -o phrasecount.so`)
- Genuine Zstandard run: `.venv-test` with `zstandard==0.25.0` (the system interpreter is
  PEP-668-managed and has no `zstandard`, so its archive arm fell back to LZMA and is labeled so)
- Optional `hypothesis` was available only in `.venv-test`; the deterministic standard-library
  differential runner does not depend on it.

## Correctness (Gate A) — pass

| Check | Command | Result |
| --- | --- | --- |
| Unit/integration suite | `PYTHONPATH=.:tests/integrated python3 -m unittest discover -s tests/integrated -p 'test_*.py'` | 113 tests, OK |
| Randomized differential | `python3 tests/integrated/randomized.py --comparisons 100000 --seed 20261203 ...` | 100,000 comparisons, 0 mismatches, 16.2 s |
| Negative controls | same runner | all constructed wrong candidates rejected |
| Receipt forgery regression tests | `test_receipts.py` | omitted, duplicated and out-of-scope results, and an active receipt superseded by a later generation, are all rejected |
| Native/FTS5 and gap contract | `test_baseline_contract.py` | `a a a a a` / `a a` = 4 in both baselines; native source counts through `xInstCount` |
| Exact answers re-checked by the benchmark | `benchmarks/integrated/run.py` | 4,779 answers per runner, every arm against the oracle |

The 100,000 comparisons are split as kernels 35,000, temporal structure 45,000,
engine positional 10,000, engine shared 10,000. The run was repeated after the shared-kernel
optimization and after the receipt-verification fix; both reported 0 mismatches. No genuine
counterexample exists; the `counterexamples/` directory holds the negative-control notes.

Receipt verification now derives the expected result map from the receipt's pinned generation and
scope and requires an exact match. This closes a real hole found in audit: a structurally valid,
correctly chained receipt that omitted a selected revision, duplicated one, or named a superseded
revision under `active` used to certify a false count. The same fix caps `revision_range`
selection at the pinned generation's sequence high-water mark.

## Corpora

| Corpus | Documents | Revisions | Tokens | Median doc tokens | Queries | Phrase lengths |
| --- | --- | --- | --- | --- | --- | --- |
| `real_git` (this repository's docs) | 4 | 11 | 53,470 | 7,790 | 59 | 1,2,3,4,8 |
| `synthetic_append` | 3 | 24 | 5,352 | 223 | 43 | 1,2,3,4,8 |
| `synthetic_replace` | 3 | 24 | 5,280 | 220 | 43 | 1,2,3,4,8 |
| `synthetic_adversarial` | 3 | 24 | 4,320 | 180 | 43 | 1,2,3,4,8 |

`real_git` is read from the local object store, bounded to the last 12 commits of four
documentation paths. It is **development data**: the repository's exposed families were not
re-acquired, no frozen holdout was opened, and no external confirmation cohort exists for this
campaign.

## Gate B (kernel component) — mixed

Nine paired blocks per runner, three sequential runner processes (same host, different arm-order
seeds; not independent machines).

| Regime | Paired median ratio | Wins/9 | Runner screens |
| --- | --- | --- | --- |
| `count_only` (row pre-prepared) | 1.565 / 2.273 / 2.274 | 9 / 9 / 9 | all pass |
| `prepare_and_count` (row construction + preparation charged) | 0.985 / 1.103 / 0.959 | 2 / 9 / 0 | all fail |

Selected baseline/candidate: `prepared_endpoint` vs `hybrid_weighted`. `prepare_and_count` now
charges `Alignment.endpoints_for` per real instance, which is what the engine does per query; the
earlier 1.03–1.09x numbers omitted it and are retained only in the amendment note. The three
screens disagree once that cost is charged (0.985, 1.103, 0.959; wins 2/9, 9/9, 0/9), so the screen
fails as a reproduced claim. The count-only gain is real for the prepared row and must not be
quoted as the component speedup.

## Gate C (full system) — not met

Real corpus, 59 queries per block, 9 blocks, median block times (ms) and complete durable bytes.
Ranges are the three runner screens.

| Arm | Block median (ms) | p50 query (µs) | Durable bytes |
| --- | --- | --- | --- |
| `cdg_positional` | 1.21–1.25 | 17.6–18.3 | 614,167 |
| `cdg_checkpoint` (32-position) | 1.22–1.31 | 18.0–18.4 | 614,363 |
| `cdg_shared` (engine, additive) | 33.4–34.0 | 573–583 | 628,977 |
| `cdg_shared_compact` (counts only) | 32.6–33.3 | 557–567 | 438,631 |
| `r300_gap` | 0.86–0.87 | 11.2–12.1 | 513,706 |
| `fts5_native` | 1.06–1.08 | 15.5–15.9 | 552,960 |
| `plain_positional` (SQLite) | 6.94–7.03 | 79–84 | 4,845,568 |
| `git_pack` | 1,595–1,628 | 26,600–27,100 | 65,978–66,036 |
| `zstd_archive` (LZMA fallback, labeled) | 1,443–1,461 | 24,000–24,300 | 129,193 |
| `zstd_archive` (genuine zstd 0.25.0, one run) | 1,367.9 | 22.8 | 132,308 |
| `brute` | 1,354–1,372 | 22,600–23,000 | 367,183 |

Paired ratio baseline/candidate (`r300_gap` / `cdg_positional`) on the preregistered confirmation
half, with 10,000-resample bootstrap intervals: 0.7467 [0.6513, 0.7560], 0.7315 [0.6984, 0.7573],
0.7379 [0.6005, 0.7841]; wins 0/9 on every runner. The candidate is about 1.35x slower on the
confirmation half and 19.5% larger in complete durable bytes than the gap cursor. **Gate C fails.**
The 32-position checkpoint arm is 1–5% slower still and 196 bytes larger, so checkpoints do not
pay for themselves when counting requires a full frame decode. The selected baseline
returns counts but not source-byte spans, while `cdg_positional` serves spans; no span-serving
gap/FTS5 baseline was built, so this is a documented feature-difference comparison, not a
like-for-like span-service comparison.

What does hold:

- `cdg_positional` is 5.5–5.7x faster than a conventional full positional SQLite index and uses
  7.9x fewer complete durable bytes.
- `cdg_shared_compact` is 28.6% smaller than `cdg_positional` and 20.7% smaller than native FTS5,
  and 14.6% smaller than the R300 gap cursor, but it is 35–50x slower per query than FTS5/gap and
  **serves no spans**, so it is not an equivalent replacement.
- Git and Zstandard archives are far smaller (66–132 KB) but require reconstruction plus
  tokenization per query: 1.5–1.7 s per 59-query block, roughly three orders of magnitude slower.

## Lifecycle endpoints (CDG arms, real corpus, one run)

| Endpoint | `cdg_positional` | `cdg_shared` |
| --- | --- | --- |
| Initial build (53k tokens) | 0.197 s | 0.373 s |
| Reopen (read-only, median of 5) | 2.97 ms | 2.90 ms |
| Incremental commit (median of 3) | 28.7 ms | 62.8 ms |
| Active query p50 | 15.9 µs | 578 µs |
| All-history query p50 | 26.2 µs | 1,258 µs |
| Range-0-all query p50 | 24.7 µs | 1,271 µs |
| Receipt verification p50 | 715 µs | 850 µs |
| Source reconstruction p50 | 789 µs | 933 µs |

All-history and range queries are exact and pinned, but the shared strategy is much slower because
it materializes candidate windows for every revision. Receipt verification recomputes every
selected revision, which is why it costs hundreds of microseconds.

## Storage accounting (real corpus, runner 1)

| Component | `cdg_positional` | `cdg_shared` | `cdg_shared_compact` |
| --- | --- | --- | --- |
| Source payloads | 365,767 | 365,767 | 365,368 |
| Positional frames | 225,330 | 225,330 | 38,524 (reference only) |
| Shared corrections | 0 | 14,377 | 14,377 |
| Vocabulary | 18,547 | 18,547 | 18,547 |
| Manifest | 4,523 | 4,956 | 1,815 |
| Total | 614,167 | 628,977 | 438,631 |
| Serialized index only | 243,877 | 258,254 | 71,448 |

The source pack is 60% of the total, so index-only ratios overstate total savings. The CDG, gap,
plain and FTS5 arms store uncompressed sources; only the archive arms compress. The engine's
`shared_index=True` is additive (frames plus corrections) and therefore loses on storage; it is
kept and reported as a negative result, not hidden.

## P3 variants (storage-only)

`benchmarks/integrated/storage_variants.py` re-encodes the persisted frames and compresses the
source pack; it is not a query benchmark.

| Variant (real corpus) | Bytes | Result |
| --- | --- | --- |
| Frames, block size 0 | 225,330 | baseline |
| Frames, block size 16 | 225,878 | +0.24% |
| Frames, block size 32 | 225,525 | +0.09% |
| Frames, block size 64 | 225,375 | +0.02% |
| Frames, block size 128 | 225,347 | +0.008% |
| Source pack, LZMA | 26,560 | vs 365,767 raw (−92.7%) |
| Projected total with LZMA sources | 274,960 | 55.2% below `cdg_positional` |

Checkpoints add bytes without helping a full-frame count, and the query arm confirms no latency
benefit. The compressed-source total is a **projection**: no query-capable compressed-source engine
was built, so it is not reported as a baseline or as a Gate C result. It does show that source
payloads, not posting lists, dominate this workload's storage and are the highest-value target.

Build cost (one build per arm, same runner): CDG positional 0.19 s (0.55 s in runner 2),
CDG shared 0.35 s (0.70 s), compact 0.17 s (0.42 s), FTS5 0.01 s, gap cursor 0.09 s (0.16 s),
plain SQLite 0.08 s (0.17 s). Peak RSS was a single process high-water mark (57,168 KB for every
arm), so it cannot separate arms and is reported as a limitation, not a result.

## Synthetic histories (storage, runner 1 bytes)

| Arm | append | replace | adversarial |
| --- | --- | --- | --- |
| `cdg_positional` | 37,060 | 36,706 | 31,930 |
| `cdg_shared_compact` | 19,905 | 19,286 | 22,260 |
| `r300_gap` | 20,071 | 19,879 | 17,094 |
| `fts5_native` | 61,440 | 61,440 | 61,440 |
| `plain_positional` | 331,776 | 339,968 | 323,584 |
| `git_pack` | 45,450 | 46,361 | 48,360 |
| `zstd_archive` (LZMA fallback) | 10,283 | 10,279 | 9,743 |

Compact shared is roughly equal to the gap cursor on append/replace and 30.2% **larger** on the
adversarial corpus, because it pays alignment/local-token overhead without reusable structure.
Its advantage over `cdg_positional` on adversarial histories comes from omitting spans, not from
sharing. H4 is rejected for the isofeature comparison.

## Failures, limitations and unsupported claims

- Gate C is not met; no 1.5x end-to-end speedup and no 20% durable-storage reduction against the
  strongest equivalent baseline. The compact representation's storage gain comes with missing span
  service and a large latency cost.
- The three runner screens are separate processes on one 2-vCPU host. They are not independent
  machines and do not establish external replication.
- Measurements are warm-cache; no attempt was made to drop OS page cache, and no cold-cache claim
  is made. Physical device I/O was not measured; only logical sizes.
- `real_git` is small (4 documents, 11 revisions, 53k tokens) and development-only. No prospective
  confirmation cohort was frozen.
- The archive arm in the three primary screens is LZMA, clearly labeled; genuine Zstandard was
  measured in a separate venv run. The Zstandard baseline is therefore **partially blocked** in the
  primary environment.
- PISA, Lucene and other external IR engines were not built or benchmarked; no comparison to them
  is claimed.
- The compressed-source total is a storage-only projection; no query-capable compressed-source
  CDG arm exists. The checkpoint arm is query-capable but adds bytes and does not improve latency.
- The compact shared representation is a benchmark-only implementation, not an engine storage
  mode; it cannot be reopened independently and does not serve spans.
- The kernel `count_only` regime excludes preparation and is not the component gate.
- No BM25 or ranked-retrieval parity is claimed; the engine exposes exact counts, matching
  revisions and spans only.
- Push/PR were not performed: there is no authenticated `gh` CLI in this workspace and pushing was
  not authorized for this run.

## Reproduction

```bash
export SQLITE3EXT_INCLUDE=/path/to/sqlite-amalgamation-3450100   # or system sqlite headers
gcc -O2 -fPIC -shared -I"$SQLITE3EXT_INCLUDE" benchmarks/integrated/phrasecount.c -o phrasecount.so

PYTHONPATH=.:tests/integrated python3 -m unittest discover -s tests/integrated -p 'test_*.py'
PYTHONPATH=.:tests/integrated python3 tests/integrated/randomized.py \
  --comparisons 100000 --seed 20261203 \
  --out research/campaigns/freebuff-cdg-001/randomized-100k.json \
  --witness-dir research/campaigns/freebuff-cdg-001/counterexamples

for i in 1 2 3; do
  PYTHONPATH=.:benchmarks/integrated python3 benchmarks/integrated/run.py \
    --corpus real_git --repeats 9 --seed $((20261202+i)) \
    --out research/campaigns/freebuff-cdg-001/run-real-r$i.json
  PYTHONPATH=.:benchmarks/integrated python3 benchmarks/integrated/kernel_bench.py \
    --corpus real_git --repeats 9 --seed $((20261202+i)) \
    --out research/campaigns/freebuff-cdg-001/kernel-real-r$i.json
done
python3 benchmarks/integrated/analyze.py \
  --reports research/campaigns/freebuff-cdg-001/run-real-r1.json,research/campaigns/freebuff-cdg-001/run-real-r2.json,research/campaigns/freebuff-cdg-001/run-real-r3.json \
  --out research/campaigns/freebuff-cdg-001/analysis-real.json
python3 benchmarks/integrated/kernel_analyze.py \
  --reports research/campaigns/freebuff-cdg-001/kernel-real-r1.json,research/campaigns/freebuff-cdg-001/kernel-real-r2.json,research/campaigns/freebuff-cdg-001/kernel-real-r3.json \
  --out research/campaigns/freebuff-cdg-001/analysis-kernel.json
PYTHONPATH=.:benchmarks/integrated python3 benchmarks/integrated/lifecycle.py \
  --corpus real_git --out research/campaigns/freebuff-cdg-001/lifecycle-real.json
```

Genuine Zstandard run: `.venv-test/bin/python benchmarks/integrated/run.py --corpus real_git
--repeats 9 --seed 20261206 --arms zstd_archive --out research/campaigns/freebuff-cdg-001/run-real-zstd.json`
with `zstandard==0.25.0` installed in that environment.
