# R251: corrected temporal accounting

Parent `7a49801`. Protocol `PROTOCOL.md`. Code `experiments/round-251/{qcodec.py,
temporal_ctl.py, run.py}`. Raw `research/round-251/raw/phasea-temporal.json`.
Command: `.venv/bin/python experiments/round-251/run.py phasea --per-class 16`
(30.8 s, 1,000 AP revisions, 183 articles, 1,000 version blobs, 529 contents).

## Question

R249 reported temporal reuse at 45–47% of independent snapshots. That comparison let
XOR and sparse corrections be compressed while independent snapshots were stored raw.
With one codec, one level and one framing applied to every record, how much of the
reported benefit is reuse and how much was the unequal codec?

## Result (exact gap-coded representation)

| layout | archive B | vs `full-comp` | mean read B/version | max read B | decompressor output B | max depth |
|---|---:|---:|---:|---:|---:|---:|
| `full-raw` | 1,832,162 | 1.204 | 1,831 | 7,462 | 0 | 0 |
| `full-comp` | 1,521,363 | 1.000 | 1,520 | 6,255 | 1,823,669 | 0 |
| `dedup-comp` | 761,616 | 0.501 | 1,530 | 6,265 | 1,823,669 | 0 |
| `record-delta` | **742,913** | **0.488** | 1,551 | 6,274 | 1,835,827 | 8 |
| `sparse-comp` | 780,487 | 0.513 | 1,535 | 6,270 | 1,831,603 | 5 |
| `xor-comp` | 784,979 | 0.516 | 1,552 | 6,308 | 3,968,185 | 5 |
| `ckpt-k4` | 920,866 | 0.605 | 1,526 | 6,270 | 1,824,911 | 3 |
| `ckpt-k8` | 798,822 | 0.525 | 1,529 | 6,270 | 1,824,911 | 5 |
| `ckpt-k2` | 1,103,563 | 0.725 | 1,524 | 6,263 | 1,824,911 | 1 |
| `dict-comp` | 1,338,041 | 0.879 | 1,337 | 6,241 | 1,826,162 | 0 |
| `dedup-raw` | 912,046 | 0.600 | 1,841 | 7,472 | 0 | 0 |

The residue-certificate representation reproduces the same ordering at every layout
and is 13–14% larger everywhere (`full-comp` 1,725,382; `dedup-comp` 866,302;
`record-delta` 843,487), consistent with R250 and not evidence for certificates.

## What changes in R249's conclusion

1. **Compression was doing part of the work.** Storing every snapshot compressed is
   itself a 0.83 factor (`full-raw` → `full-comp`). R249's 0.4628 for `sparse` was
   measured against the *raw* independent snapshot (1,413,423 B); against the
   compressed snapshot the same arm is 0.513. The honest reuse factor is **0.49–0.52**,
   not 0.45–0.47.
2. **The ordering survives.** `dedup ≈ record-delta ≈ sparse ≈ xor ≪ ckpt-k2 <
   dict-comp < full-comp`, exactly as R249 reported, and the top three remain within
   5% of each other. The conclusion "temporal reuse roughly halves the positional
   archive" is therefore **not** an artifact of the unequal codec; it is smaller than
   reported.
3. **A keyed record delta beats every byte-level diff** (0.488 vs 0.513). R249
   concatenated per-term payloads in term order, so inserting one term shifted every
   later byte and inflated every byte-level correction. Storing corrections per term
   removes that artifact; the caveat is that the delta format must then carry term
   ids, which is charged here.
4. **XOR is not free at read time.** Its archive is competitive (0.516) but it emits
   3,968,185 B of decompressor output for 1,000 versions versus 1,823,669 B for
   `full-comp`: XOR-ing two framed records destroys local redundancy, so the decoder
   pays 2.2× to recover a blob the same size.
5. **A trained dictionary loses to per-record frames** (`dict-comp` 0.879) while
   reading 12% fewer bytes per version. Dictionary compression is not a storage win
   here; it is a read-latency trade.
6. **Checkpointing pays only at long intervals** (k≥4) and never beats per-version
   correction on chains this short (mean 5.5 versions). `ckpt-k1` is exactly
   `full-comp`, which is the correct identity for a one-hop policy with no delta.

## Reconstruction cost across every version

Mean bytes read per version is nearly flat (1,520–1,551 B) for every compressed
layout, and rises only for the raw layouts (1,831–1,841 B). Maximum dependency depth
is 0 for `full-*`/`dedup-*`/`dict-comp`, 1–7 for the checkpoint sweep, 5 for
`sparse`/`xor`, and 8 for `record-delta` (the deepest chain in the cohort). Reading a
deep version costs at most 6,274 B, i.e. ~4 versions' worth, so depth is bounded and
cheap at this scale.

## Limits

* Version blobs only: term directory, lexicon, df index and source archive are not
  part of this comparison, and would dilute the ratios.
* Chains are 2–12 versions. Deeper histories would raise chain-walk cost, which is
  charged but not dominant here.
* No query latency in this phase; latency is in R253/R254.
* `dict-comp` trains on the data it compresses. That is legitimate for a static
  corpus dictionary but optimistic for a growing archive.
