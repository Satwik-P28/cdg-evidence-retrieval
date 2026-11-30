# CORRECTED_CDC_RESULTS.md — R242

Raw evidence: `raw/cdc-cpython.json`, `raw/cdc-bips.json`, `raw/cdc-flaskdocs.json`,
`raw/cdc-tuning-k8s.json`. Code: `experiments/round-242/cdc_baseline.py`. Tables:
`tables/cdc.csv`. Figure: `figures/decode-work.svg`. Verifier: `raw/verification.json`
(PASS, this file's three results classified `cdc`).

## 1. What was wrong in R240

R240's `cdc-gear` arm concatenated every unique chunk into one byte string, compressed
that string once, and reported `max_decode_ratio = 1.00` because it divided the
requested chunk lengths by the revision length. To serve one chunk, however, the
reader must decompress the entire store. The audit reproduces the mechanism on an
incompressible fixture: 200 revisions over one 200,015 B frame, arm charge 1,000 B per
revision, measured decompressor output 200,000 B per request (**200×**), reported
`max_decode_ratio 1.000` (`raw/defect-audit.json`, D1).

The R240 payload numbers (`832,999` / `543,694` / `192,593` B) are therefore prices of a
non-addressable store, not of a pointwise-read representation. They are marked
**SUPERSEDED** and are not deleted.

## 2. What this round measured

Every arm in this table serializes a complete store image: header, frame directory,
chunk directory, revision directory, chunk references, frames and padding. The image is
written to disk, re-read, and **every revision is reconstructed from the bytes alone**
and compared with the source. "Retained" is the sum of those components; the residual
against the image file is zero for every arm (checked by the verifier's component-sum
and reconstruction conditions).

Three frame layouts are compared at 512 B–32 KiB target sizes with fixed, gear and
Rabin chunkers: one zstd frame per unique chunk (`individual`), one frame per 16 or 256
chunks (`grouped`), and one frame for the whole store (`whole`, the R240 layout). A
whole-store control is included in every corpus but is inadmissible for pointwise access
because its decompressor output is the whole store.

| corpus | revs | raw B | best individual | retained B | ratio | decode | whole B | whole work | grouped-16 work | grouped-256 work |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| cpython | 355 | 15,653,966 | gear-1024 | 1,601,381 | 10.23% | 1.00 | 1,108,630 | 30,423× | 1,008× | 25,739× |
| bips | 395 | 10,814,604 | gear-512 | 1,483,801 | 13.72% | 1.00 | 695,125 | 4,084× | 180× | 2,835× |
| flaskdocs | 609 | 7,117,786 | gear-512 | 1,133,574 | 15.93% | 1.00 | 257,584 | 68,042× | 2,834× | 33,176× |

"Work" is measured decompressor output per request divided by the requested revision
bytes; it is not an estimate. The whole-store control is admissible only as a lower
bound on size: on flaskdocs it is the smallest representation measured (257,584 B) and
costs 68,042× the requested bytes to read one revision.

The corrected addressable CDC cost is **1.92× / 2.73× / 5.89×** the R240 payload on
cpython / bips / flaskdocs. This is the price of independent addressing, not a change
of codec: the chunk store is the same, but it is now stored as frames a reader can
open, plus the directories that locate them.

## 3. CDG under the same accounting

| corpus | CDG retained B | ratio | delta revisions | max decode | max activation | logical amplification |
|---|---:|---:|---:|---:|---:|---:|
| cpython | 779,812 | 4.98% | 275/355 | 2.036× | 1.158× | 1.856× |
| bips | 607,847 | 5.62% | 314/395 | 2.070× | 1.208× | 1.856× |
| flaskdocs | 879,533 | 12.36% | 546/609 | 2.322× | 1.467× | 1.859× |

CDG is smaller than every individually addressable CDC arm in all three corpora, while
its worst single-request decode is 2.04–2.32×, inside the manuscript's stated bound.
It is also smaller than the whole-store control on cpython (779,812 vs 1,108,630 B);
on flaskdocs the whole-store control is 3.4× smaller but pays 68,042× decode.

The CDG figure here carries a 56 B revision entry and a 44 B frame entry per unique
frame, as in the production accounting; it is 34,529 B (cpython) to 42,033 B (flaskdocs)
above R240's payload-only CDG number. That difference is the catalog, not a change of
policy.

## 4. Tuning and the grouped trade-off

The level grid was tuned on `k8sdocs` before the three reporting corpora were run:
levels 1, 3 and 6 with gear-4096 individual, then grouped-16 and grouped-256 at level 6.
Level 6 was retained; the full grid is in `raw/cdc-tuning-k8s.json`. Grouped frames
reduce retained bytes on some cells, but the smallest group measured still inflates one
request by 180× on bips and 2,834× on flaskdocs. Grouping is therefore recorded as a
size/work trade-off, not as an improvement, and no grouped arm is used for a claim.

## 5. Limits

* Three corpora, all English technical documentation; no prose or encyclopedic source
  in this table (the Wikipedia family is measured in `GENERALIZATION_REPORT.md`).
* Timings are single-run and descriptive (`PERFORMANCE_METHODOLOGY_REPORT.md`).
* The accounting charges source-region bytes only. The positional index, ledger and
  receipts are identical across arms and are not re-measured here; L20's index/source
  split is recomputed in `PERFORMANCE_METHODOLOGY_REPORT.md` from the reported file
  sizes where the raw files carry them, and is otherwise left open.
* `decoded_bytes` is the logical reconstruction (the revision plus the chain it needs);
  `decompressor_output_bytes` is what zstd actually emits. Both are reported, and the
  verifier requires the logical value to equal the source total for every arm.
