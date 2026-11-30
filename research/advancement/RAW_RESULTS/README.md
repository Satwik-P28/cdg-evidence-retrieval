# RAW_RESULTS index

Machine-readable results for R233–R245. `MANIFEST.json` carries the size and sha256 of every
file here. Nothing in this directory was edited after the run that produced it; the reports
quote these files.

## ap/

| file | what it is |
|---|---|
| `pos_compact_fast_c0.json`, `pos_compact_fast_c4.json` | the corrected compact positional control at 0 and 4 MiB (696 instances, full serving path) |
| `proj-P_c0.json`, `proj-P_c4.json` | R224 arm P through the **R224 reader** (reference point; no `starts` precomputation) |
| `slice-PB_c0.json`, `slice-PB_c4.json` | the same archive shape through the **R235 reader**, so the difference to `SL*` is the layout only |
| `slice-SL1_c0.json`, `slice-SL1_c4.json` | term-major anchors, one frame per term |
| `slice-SL4_c4.json`, `slice-SL16_c0.json`, `slice-SL16_c4.json`, `slice-SL64_c4.json` | block sizes 4, 16, 64 |
| `slices-ap.json` | build ledger: file bytes, per-table component bytes, frame counts, anchor/exception/position counts, duplicate-anchor count, `verify` blocks |
| `activation-per-term.json` | per-term compressed activation at zero cache (60 terms × 120 keys) for PB/SL1/SL16/SL64 |
| `r224-audit.json`, `r224-contracts-P.json` | inherited R224 recomputation and contract measurements (depth, replay, activation) for the un-sliced arm |

Every benchmark JSON contains: `name`, `cache_bytes`, `passes`, `latency` (median/p95/p99/
min/max), `latency_later`, `stages`, `by_family`, `parity_mismatches`, `false_negatives`,
`decoded_median`, `max_replay`, `cache`, `samples`, `rss_start_mb`, `rss_end_mb`,
`index_bytes`, `complete_bytes`, `source_bytes`, `premium_pct`, `workload_sha256`, `corpus`.

## flaskdocs/

Same structure for the second corpus: control and three layouts at 4 MiB, plus
`slices-flaskdocs.json`.

## r236/

| file | what it is |
|---|---|
| `lengthscale.json` | length-controlled output-sensitivity test: `a = 2`, `o = 3`, `L` 100 → 100,000, time ratio 1.06 |
| `outsensitive.json` | real-corpus correlation (confounded by `L`↔`a`; reported as supporting, not decisive) |

## How to read a latency number

* One pass of 696 instances, one isolated process per arm and cache budget, queries shuffled
  with a fixed seed, warm OS cache, `perf_counter` around the full serving path
  (snapshot → parse → lookup → decompress → filter → historical statistics → BM25 → top-k).
* Run-to-run P95 variation measured at 12%; see `STRONG_BASELINE_RESULTS.md` §6.
* `complete_bytes` is the finalized file size of the source archive plus the index, i.e. what
  a deployment would actually store.

## How to read a byte number

`bytes` in `slices-*.json` is `os.path.getsize`; `components` is `SUM(LENGTH(data))` per table.
They do not sum to the file size, and the reports never claim they do (SQLite page overhead
is about 38% of `PB`).
