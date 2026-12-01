# R249: temporal certificate reuse

Parent `01a516f`. Protocol `research/round-248/PROTOCOL.md`. Code
`experiments/round-248/rq_temporal.py`, driver stage `run.py temporal`, raw results
`research/round-248/raw/temporal-ap.json`.

## Question

Do certificates become cheaper when revisions are stored as corrections instead of
independent snapshots, and does the correction strategy change which certificate
budget is affordable?

## Object

The unit is the **certificate blob of one document version**: the ordered
concatenation of that version's per-term payloads under a fixed configuration
(`13+19`, term mode, `exact-if-tf<=K`, `K=8`).  125 AP articles with at least four
versions yield 868 version blobs.

## Strategies

| strategy | storage |
|---|---|
| `full` | every version stored independently |
| `xor` | version 0 whole; later versions as XOR with the previous blob, behind a 4-byte base reference |
| `sparse` | version 0 whole; later versions as sorted changed byte positions with replacement bytes, behind a 4-byte base reference |
| `dedup` | content-addressed store of unique blobs; each version is a 4-byte content reference |
| `checkpoints` | every 4th version whole; others as sparse corrections |

Delta payloads carry a one-byte flag recording verbatim or deflated storage. All
metadata is charged: one kind byte and a 4-byte length per record, 4-byte base
references, 20-byte content keys for `dedup`, and the base bytes any reference chain
must read. `final_version_read_bytes` is what a query pays to materialize the last
version's certificate when it is not resident.

## Result

All five strategies reconstruct all 868 blobs byte-identically.

| strategy | archive B | fraction of `full` | payload B | metadata B | final-version read B |
|---|---:|---:|---:|---:|---:|
| `full` | 1,417,763 | 1.0000 | 1,413,423 | 4,340 | 211,435 |
| `dedup` | 633,946 | **0.4471** | 618,134 | 15,812 | 211,935 |
| `sparse` | 656,148 | 0.4628 | 650,024 | 6,124 | 216,301 |
| `xor` | 657,828 | 0.4640 | 651,704 | 6,124 | 222,613 |
| `checkpoints` (k=4) | 806,005 | 0.5685 | 800,217 | 5,788 | 212,455 |

Metadata is charged in full and is not negligible: `dedup` pays 3.6× the metadata of
`full` (15,812 B for content keys and references), which is why its 618,134 B payload
leaves it only 3.6% ahead of `sparse` in the archive total.

Temporal reuse contributes measurable value: deleting redundant snapshot bytes takes
the certificate archive to 45–47% of independent snapshots at essentially the same
read cost (211–223 KB, a 1–5% increase). The strategy ranking is `dedup` ≈ `sparse` ≈
`xor` ≪ `checkpoints` ≪ `full`, and the top three are within 4% of each other.

## Why `dedup` wins, and why that win is partly an artifact

`dedup` reaches 0.4471 because the AP corpus is content-addressed by canonical text,
so two revisions whose text is identical share a content id and therefore an identical
certificate blob. A production catalog that stored a certificate per *revision*
unconditionally would have independent blobs and `dedup` would collapse toward
`sparse`. The honest comparison for a versioned-certificate archive is therefore
`sparse` (0.4628) and `xor` (0.4640) against `full`, not `dedup` against `full`.

`sparse` beating `xor` by 0.3% is expected: certificates are occupancy masks, and a
revision that changes a few sentences flips a small, clustered set of residues, so the
changed-byte list stays short while XOR spreads the difference over every touched
bytes region. Both are far better than periodic checkpoints at this chain length
(4 versions per article on average is too short for checkpointing to pay its
full-snapshot cost).

## What this does not show

* No query latency or physical I/O is measured for the temporal layouts; only
  serialized bytes read.
* Chains are 4–12 versions long. Longer chains would raise the cost of walking a
  base reference, which is charged here but not dominated.
* `checkpoints` was run only at k=4; no k sweep.
* The blobs are certificate payloads only. A temporal archive would also need the
  term directory, lexicon and df index, which are not part of this comparison and
  would dilute the ratio.
