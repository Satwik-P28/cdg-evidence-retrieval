# PERFORMANCE_METHODOLOGY_REPORT.md — R242

Raw evidence: `raw/performance.json` and the three `raw/cdc-*.json` files it summarizes.
Code: `experiments/round-242/performance.py`. Table: `tables/performance.csv`.

## 1. What L10 asked for, and what was actually run

L10 asked for paired, counterbalanced arms (warm, reopened, advisory eviction,
cold-if-verifiable), at least five repetitions, median/IQR, and a separation of
requested, returned, decompressed and device bytes. **That was not run in R242.** No
cache-drop mechanism, no root and no repeatable cold device are available on this host,
and a single-run descriptive measurement with five fake "repetitions" would not satisfy
the criterion. L10 is therefore reported as **incomplete**, and this document reports
only what the corrected runs recorded.

## 2. Recorded fields

Every CDC arm in the corrected run stores:

* `ingest_s` — wall time from the start of store construction to the in-memory image;
* `retrieval_median_us`, `retrieval_iqr_us`, `retrieval_p95_us` — per-revision
  reconstruction from the **re-read serialized image**, with no warm frame cache;
* `peak_rss_kib` — process high-water mark, not an isolated arm measurement;
* `decoded_bytes`, `decompressor_output_bytes`, `activation_bytes` — output accounting,
  reported separately (`CORRECTED_CDC_RESULTS.md`).

## 3. Summary of the single run

| corpus | layout | arms | ingest s (median) | MiB/s | retrieve median µs | p95 µs | peak RSS KiB |
|---|---|---:|---:|---:|---:|---:|---:|
| cpython | individual | 21 | 3.66 | 4.08 | 109 | 1,715 | 101,836 |
| cpython | grouped-16 | 21 | 3.60 | 4.14 | 248 | 1,302 | 101,836 |
| cpython | grouped-256 | 21 | 3.57 | 4.19 | 1,621 | 5,875 | 101,836 |
| cpython | whole | 2 | 1.71 | 8.73 | 4,789 | 6,429 | 102,476 |
| bips | individual | 21 | 2.34 | 4.42 | 51 | 1,556 | 80,468 |
| bips | grouped-16 | 21 | 2.34 | 4.41 | 154 | 682 | 80,468 |
| bips | grouped-256 | 21 | 2.30 | 4.49 | 991 | 2,947 | 80,468 |
| bips | whole | 2 | 1.20 | 8.60 | 2,660 | 3,486 | 81,284 |
| flaskdocs | individual | 21 | 1.54 | 4.40 | 38 | 429 | 69,684 |
| flaskdocs | grouped-16 | 21 | 1.58 | 4.30 | 116 | 447 | 69,684 |
| flaskdocs | grouped-256 | 21 | 1.58 | 4.30 | 383 | 979 | 69,684 |
| flaskdocs | whole | 2 | 0.75 | 9.02 | 889 | 1,048 | 69,684 |

Readings that the data support:

* Individually addressed chunks give the lowest median reconstruction time (38–109 µs);
  grouped frames multiply it by 2.3–14.9×, and the whole-store layout by 23–44×, because
  a request emits the whole frame.
* Ingest is 4.1–4.5 MiB/s for the chunked layouts and 8.6–9.0 MiB/s for the whole-store
  layout, which compresses once instead of once per chunk. This is a property of the
  layout, not evidence that whole-store is faster to read.
* Peak RSS is dominated by the process and is nearly constant across arms within a
  corpus; it is not an arm-level memory measurement.

## 4. What cannot be claimed

* No speedup. Arms perform different amounts of work and there is one run per arm.
* No cold-cache or device-level statement. Page cache is warm after the first arm.
* No confidence interval. The medians are descriptive; the IQR fields exist in the raw
  files but are not interpreted as an error bar.
* No comparison with R240 timings: R240's CDC arm decompressed once per store, so its
  retrieval path is not the same operation.

## 5. What a reviewer can rerun

The raw per-arm samples are in the CDC JSON files (`retrieval_median_us`,
`retrieval_iqr_us`, `retrieval_p95_us`, `ingest_s`, `peak_rss_kib`). Re-running
`experiments/round-242/cdc_baseline.py` on the same corpora regenerates them. A proper
L10 experiment needs a host where cache state can be controlled and at least five
counterbalanced repetitions; it remains outstanding.
