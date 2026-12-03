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
| Unit/integration suite | `PYTHONPATH=.:tests/integrated python3 -m unittest discover -s tests/integrated -p 'test_*.py'` | 103 tests, OK (1.95 s) |
| Randomized differential | `python3 tests/integrated/randomized.py --comparisons 100000 --seed 20261203 ...` | 100,000 comparisons, 0 mismatches, 15.4 s |
| Negative controls | same runner | all constructed wrong candidates rejected |
| Exact answers re-checked by the benchmark | `benchmarks/integrated/run.py` | 4,779 answers per runner, every arm against the oracle |

The 100,000 comparisons are split as kernels 35,000, temporal structure 45,000,
engine positional 10,000, engine shared 10,000. The run was repeated after the shared-kernel
optimization and still reported 0 mismatches. No counterexample witness was produced; the
`counterexamples/` directory holds only the negative-control notes.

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
| `count_only` (row pre-prepared) | 1.925 / 2.210 / 2.683 | 9 / 9 / 9 | all pass |
| `prepare_and_count` (preparation charged) | 1.0448 / 1.0872 / 1.0315 | 6 / 9 / 7 | all fail (< 1.10x) |

Selected baseline/candidate: `prepared_endpoint` vs `hybrid_weighted`. The count-only gain is real
for the prepared row; once preparation and sorting are charged, the prepared endpoint method does
not clear the 1.10x screen. This is the honest end-to-end component outcome; the count-only number
must not be quoted as the component speedup.

## Gate C (full system) — not met

Real corpus, 59 queries per block, 9 blocks, median block times (ms) and complete durable bytes:

| Arm | Block median (ms) | p50 query (µs) | Durable bytes |
| --- | --- | --- | --- |
| `cdg_positional` | 1.23–1.62 | 18–22 | 614,146 |
| `cdg_shared` (engine, additive) | 34.3–39.7 | 586–638 | 628,956 |
| `cdg_shared_compact` (counts only) | 33.1–42.1 | 564–670 | 438,631 |
| `r300_gap` | 0.90–0.98 | 12–14 | 513,706 |
| `fts5_native` | 1.07–1.28 | 16–18 | 552,960 |
| `plain_positional` (SQLite) | 7.28–7.95 | 87–99 | 4,845,568 |
| `git_pack` | 1,671–1,808 | 27,500–31,400 | 65,983 |
| `zstd_archive` (LZMA fallback, labeled) | 1,462–1,998 | 24,500–31,000 | 129,193 |
| `zstd_archive` (genuine zstd 0.25.0, one run) | 1,367.9 | 22.8 | 132,308 |
| `brute` | 1,388–1,757 | 22,950–28,260 | 367,183 |

Paired ratio baseline/candidate (`r300_gap` / `cdg_positional`): 0.5873 [0.5382, 0.6665],
0.5594 [0.5362, 0.7275], 0.6505 [0.5848, 0.7347]; wins 1/9, 0/9, 0/9. The candidate is slower and
19.5% larger in complete durable bytes than the gap cursor. **Gate C fails.**

What does hold:

- `cdg_positional` is 5.6–6.5x faster than a conventional full positional SQLite index and uses
  7.9x fewer complete durable bytes.
- `cdg_shared_compact` is 28.6% smaller than `cdg_positional` and 20.7% smaller than native FTS5,
  and 14.6% smaller than the R300 gap cursor, but it is 27–45x slower per query than FTS5/gap and
  **serves no spans**, so it is not an equivalent replacement.
- Git and Zstandard archives are far smaller (66–132 KB) but require reconstruction plus
  tokenization per query: 1.4–1.8 s per 59-query block, roughly three orders of magnitude slower.

## Storage accounting (real corpus, runner 1)

| Component | `cdg_positional` | `cdg_shared` | `cdg_shared_compact` |
| --- | --- | --- | --- |
| Source payloads | 365,767 | 365,767 | 365,368 |
| Positional frames | 225,330 | 225,330 | 38,524 (reference only) |
| Shared corrections | 0 | 14,377 | 14,377 |
| Vocabulary | 18,547 | 18,547 | 18,547 |
| Manifest | 4,502 | 4,935 | 1,815 |
| Total | 614,146 | 628,956 | 438,631 |
| Serialized index only | 243,877 | 258,254 | 71,448 |

The source pack is 60% of the total, so index-only ratios overstate total savings. The engine's
`shared_index=True` is additive (frames plus corrections) and therefore loses on storage; it is
kept and reported as a negative result, not hidden.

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
  is made.
- `real_git` is small (4 documents, 11 revisions, 53k tokens) and development-only. No prospective
  confirmation cohort was frozen.
- The archive arm in the three primary screens is LZMA, clearly labeled; genuine Zstandard was
  measured in a separate venv run. The Zstandard baseline is therefore **partially blocked** in the
  primary environment.
- PISA, Lucene and other external IR engines were not built or benchmarked; no comparison to them
  is claimed.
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
```

Genuine Zstandard run: `.venv-test/bin/python benchmarks/integrated/run.py --corpus real_git
--repeats 9 --seed 20261206 --arms zstd_archive --out research/campaigns/freebuff-cdg-001/run-real-zstd.json`
with `zstandard==0.25.0` installed in that environment.
