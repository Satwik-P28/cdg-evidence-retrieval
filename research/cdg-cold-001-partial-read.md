# CDG-COLD-001 — partial reads of the cold frame path

Status: **experiment complete, one mechanism survived, flag-gated, default path
and default verification unchanged.** Branch `research/cdg-cold-001-partial-read`,
base commit `000b276847fecc9d7f82fe0c10f170e776eee028`, draft PR #173.

Round 2 of the flag adds four things this report now covers: a byte-based memory
budget with eviction and a scaling check (§10), an independent check that the
side-car is anchored to committed metadata rather than to its own checksums
(§8), the written partial-verification contract (§8), and a selectively readable
index (`CDGPB3`) measured against the previous whole-directory index at B=32
(§9). The full read is still the default, the flag is still off by default, and
nothing is merged.

Every number below comes from a command run in this workspace; the JSON next to
each table is the authoritative output, and all of them are committed under
`research/cdg-cold-001/results/`.

## 1. Target, and the numbers it rests on

CDG-EXP-001 measured a warm count query at **23.740 µs** and, separately, a cold
frame at **14.273914 ms** (mean over 480 cold fetches; read 55.1 µs, decode
14.27 ms). It also measured that **57.08%** of durable bytes are never read by a
count query. The cold frame is 601× a warm query, so that is the target.

Re-measured here, on the same corpus, from a new store build
(`results/split.json`, `results/split-fadvise.json`):

| CDG-EXP-001 figure | recorded | re-measured here | verdict |
|---|---:|---:|---|
| durable bytes never read | 57.08% | **57.08%** (spans 215,734 B + sources pack 153,256 B of 646,398 B) | reproduced exactly |
| frame section share: postings | 51.95% | 51.89% | reproduced (±0.06 pt) |
| frame section share: spans | 47.86% | 47.91% | reproduced (±0.05 pt) |
| cold frame, mean | 14.274 ms | 15.114 / 15.678 / 16.256 ms across runs; **18.168 ms** in the paired run | **not reproduced**: +6% to +27% |
| warm count query, p50 | 23.740 µs | 26.69 / 29.59 / 31.65 µs across runs | **not reproduced**: +12% to +33% |

The byte figures reproduce to the byte. The timings do not, and the offset is not
stable: it moved from +6% to +27% on the cold frame between runs on this VM. That
is why §7 reports a paired, interleaved comparison and why every speedup below is
a **pair ratio**, not a difference of two separate averages.

Corpus: the committed CDG-EXP-001 corpus, copied byte-identically into
`research/cdg-cold-001/data/` (`revisions.jsonl.gz`, sha256 `5e23806b…0db7a2`, 30
revisions, 4 active documents, 61 queries). Store:
`Engine(source_mode="cdc", source_frame_size=4096)`, 646,398 durable bytes,
4 active frames of 22,791 B on average.

## 2. Where a cold frame read spends its time and bytes

`split.py` times one cold read of one frame for one query's token ids: 61
queries × 4 active revisions = **240 frame reads**, 4 distinct frames. The
sectioned decoder is asserted equal to `decode_frame` on every read.

Times are per frame read, in µs.

| phase | what it is | page cache warm | page cache dropped (`--fadvise`) |
|---|---|---:|---:|
| `locate` | index lookup: record → frame digest → path (no I/O) | 3.3 | 3.6 |
| `open+seek` | `os.open` + `os.fstat` + `os.lseek` | 36.1 | 32.1 |
| `read` | `os.read` of **every** byte, needed or not | **21.6** | **336.1** |
| `verify` | the frame's two SHA-256 checks | 51.7 | 62.6 |
| `parse.header` | magic, version, counts | 8.0 | 12.6 |
| `parse.postings` | all posting records, gaps and checkpoints | **7,519.6** | **8,181.3** |
| `parse.spans` | all span records | **8,319.5** | **8,838.2** |
| `parse.build` | `Frame` construction and validation | 366.8 | 478.2 |
| **cold read total** | | **16,287.3** | **17,909.0** |
| `use` (off-path) | the query's own posting lookups and intersection | 12.1 | 21.2 |
| `floor` | open + seek + read of the header only | 17.95 | 19.36 |

Counts and bytes for the same 240 reads (`split.json`):

| quantity | value |
|---|---:|
| records in a frame | 1,456.5 (mean) |
| records the query needs | **2.775** (mean) |
| record share needed | **0.19%** of records |
| bytes read per frame | **22,791.25** |
| bytes the query needs per frame | **100.70** |
| bytes read that the query does not need | **22,690.55** (**99.56%**) |
| frame header bytes | 15 |
| syscalls: `open` / `seek` / `read` / `close` | 244 / 244 / 484 / 244 per 240 reads |
| `/proc/self/io` `rchar` / `syscr` over the loop | 5,525,610 B / 1,442 calls |
| page-cache-dropped run: bytes fetched from storage | 6,144,000 B (25,600 B per read) |

Three findings decide everything after this point.

1. **The bytes are not the cost.** Reading 22.8 KB costs 21.6 µs warm and 336.1 µs
   with the page cache genuinely dropped; parsing it costs 16.2 ms. A mechanism
   that only reads fewer bytes cannot reach the target — it must parse fewer
   bytes. (CDG-EXP-001's R29 lesson, again.)
2. **Both sections are parsed and only one is used.** Spans cost 8.3 ms of parse
   and a count query reads none of them.
3. **A cold read here is real.** `posix_fadvise(POSIX_FADV_DONTNEED)` works in
   this VM: the kernel then fetches 25,600 B per read from storage.

## 3. The ceiling, and the floor

If the engine read only the bytes a query needs:

* **bytes**: 100.70 B needed of 22,791.25 B read = **0.44%**. The floor is the
  unavoidable metadata read: the 15-byte frame header plus one index entry
  (36 B) = **51 B**, which is 0.22% of the frame.
* **time**: the measured floor is `open + seek + read the header` =
  **17.95 µs** (19.36 µs with the page cache dropped) against a 16,287.3 µs cold
  read. Ceiling = `1 − 17.95 / 16,287.3` = **99.89%**.

Applied to the recorded figure: 0.9989 × 14.274 ms = **14.257 ms removable**,
leaving a **15.9 µs** floor (the recorded floor scaled by the same ratio).

The floor is a floor, not an estimate: it excludes the whole-frame digest. A
partial read cannot verify a digest that covers bytes it did not fetch, so any
mechanism that keeps whole-frame verification must also read the frame. That is
why the flag is the only way to reach this ceiling, and why the default path
stays as it is.

## 4. Three mechanisms, and the invariant each must hold

All three are derived side-cars. The frame file is never modified, and the
default engine path is untouched.

**C1 — coarse block index** (`cdg/partial_frame.py`, `mechanisms.BlockReader`).
A side-car maps a block of `B` consecutive posting records to its byte range,
with a SHA-256 per block. A read fetches the header plus one region per block that
holds a requested token id. Index cost ≈ 36–40 B per block. Over-read ≤ `B`
records. The bytes it serves are verified.

**C2 — per-token directory, two-level with a partial read**
(`mechanisms.TokenReader`). One directory entry per distinct token: record
offset, record length, token-id delta. A read fetches the whole directory, then
one exact record per requested token. Over-read = 0 by construction. Index cost
≈ 3–5 B per distinct token; the directory must be read in full to be searched. No
per-record digest, so the bytes served are checked only structurally.

**C3 — column-wise layout** (`mechanisms.ColumnReader`). The frame is split into
a postings column and a spans column. A count read fetches only the postings
column and parses all of it. No span bytes and no span parsing; zero reduction in
posting over-read. Index cost = 32 B per frame.

Invariant for all three, and for the survivor: **for every query, the answer
(counts per revision), the byte spans and the token ids stay identical**, and the
read set is a superset of the oracle. C1 also keeps per-region verification; C2
and C3 do not. None of them verifies the whole-frame digest, and none claims to.

## 5. The exact byte oracle

`byte_oracle.py` answers, at byte granularity, which bytes one query on one frame
truly needs. It walks the documented `cdg-index/1` layout with its own loop, and
for every record range it reports it decodes that range in isolation and compares
the result with `cdg.postings.decode_frame`. A wrong range raises.

Oracle for a count query: the header plus one record per requested token id that
exists. Not needed: every other record, the whole span section, and the trailing
frame digest.

Measured on the full store: **100.70 B needed per frame read, 0.44% of the frame,
2.775 records of 1,456.5** (`results/split.json`, `results/survivor.json`).

The oracle also settles the span question: span starts are stored as deltas from
the previous start, so no single span can be read without decoding every span
before it. For `find_matches` the needed set is the span *prefix* up to the last
matched position (`oracle_ranges(..., for_spans=True, last_position=...)`). That
is why the survivor changes only the count path.

## 6. Screening on a small store

`screen.py`, 6 revisions, 2 active documents (frames of 11,474 B and 38,824 B,
1,011 and 2,212 records), 61 queries, 96 cold reads per mechanism. Cold = every
in-memory cache dropped before the read. Control = `read_bytes` + `decode_frame`
on the same queries.

Per cold read, µs and bytes (`results/screen.json`, latest run):

Re-run on the `CDGPB3` index (§9), so the index column is the selective read:

| mechanism | p50 µs | frame B read | index B read | over-read B | index B added | oracle covered | answer equal |
|---|---:|---:|---:|---:|---:|---|---|
| control (full read) | 24,585 | 25,149 | 0 | 0 (all of it) | 0 | — | — |
| C1, B=8 | **399** | 355 | 858 | 255 | 18,000 | yes | yes |
| C1, B=32 | **902** | 1,108 | 595 | 1,007 | 4,712 | yes | yes |
| C1, B=128 | 2,392 | 3,492 | 378 | 3,391 | 1,368 | yes | yes |
| C2, per-token | 4,689 | **101** | 4,882 | **0** | 9,765 | yes | yes |
| C3, columns | 11,325 | 13,194 | 0 | 13,093 | 64 | yes | yes |

All five candidates passed exactness and the read-set check on all 96 reads. The
screen was decided by time, bytes and integrity, not by a failure.

**What survived: C1 with B=32.** Reasons, in order:

1. **C2 reads the fewest bytes and is 4.8× slower than C1.** Its zero over-read is
   real, but the directory (4,883 B per read here, more than the frame bytes it
   saves) has to be read and parsed on every cold read, and each record needs its
   own `pread`. A finer index is not a faster one.
2. **C3 removes the spans section and still lands at 10.4 ms.** Deleting half the
   parse from a 17 ms path leaves 7 ms of posting parse.
3. **C1/B=8 is now 2.3× faster than C1/B=32 and reads fewer total bytes** (355 +
   858 = 1,213 B against 1,108 + 595 = 1,703 B), because a selective index made a
   finer block cheap to look up. It still stores 3.8× the side-car (18,000 B
   against 4,712 B, **35.8% of frame bytes against 9.4%**). B=32 stays the flag's
   default on storage cost; the block size is now a real trade rather than a
   settled choice, and it is an owner decision in §13.
4. **C1/B=128 keeps the smallest index (1,368 B) and costs 2.7× the time of B=32**,
   because one block of 128 records is 3,492 B fetched and parsed per read.

C1 also keeps a digest per region, so the bytes it serves are verified with a
256-bit digest bound to the frame identity, which C2 cannot afford at per-token
granularity.

Negative results retained: C2 and C3 do not survive screening, and the coarse
index is *not* monotonically better as it gets coarser (B=128 is 2.2× slower than
B=32 on the same store).

## 7. Paired, interleaved timing (primary evidence)

`paired.py` pairs the two paths: for each sample a seeded coin picks the order,
both caches are cleared before each read, and the survivor and the default read
the **same query on the same frame** one after the other. 240 frame pairs and 61
query pairs, seed 20261214, 4,000 bootstrap resamples
(`results/paired.json`).

Repeated on the `CDGPB3` index. This run, seed 20261214, 4,000 resamples
(`results/paired.json`):

| comparison | pairs | default | survivor | paired ratio (median) | 95% CI on the ratio | survivor faster | speedup (median, CI) |
|---|---:|---:|---:|---:|---|---:|---|
| cold frame read | 240 | 21,154.8 µs mean / 16,907.3 p50 | **1,351.7 µs mean / 1,002.5 p50** | **0.05581** | [0.04972, 0.06092] | **240 / 240** | **17.94× [16.42, 20.13]** |
| cold count query | 61 | 92,002.7 µs mean / 89,607.8 p50 | **4,999.8 µs mean / 3,877.4 p50** | **0.04269** | [0.03749, 0.04989] | **61 / 61** | **23.43× [20.05, 26.69]** |

The survivor won every pair, on both measures, and again no pair is close: the
upper bound of the ratio interval is 0.061, so it was at least 16× faster in every
resampled median. The selective index moved both ratios further in the survivor's
favour than the previous round (0.0673 → 0.0558 and 0.053 → 0.0427), which is the
index read it removed.

**The machine offset actually observed in this run**: the default path's own cold
frame mean was **21,154.8 µs against the recorded 14,273.9 µs (+48.21%)**, and its
warm count p50 was **30.55 µs against the recorded 23.740 µs (+28.69%)**. This VM
is slower than the run that produced §7 last round (+27.28% / +33.32%), and the
offset is not stable, so the paired ratio — not the absolute value — is what this
experiment supports.

## 8. The survivor, behind a flag, on the real path

`cdg/partial_frame.py` implements the C1 format and reader. `cdg/engine.py` gains
three constructor parameters and one branch:

```python
Engine(root, frame_read="block", frame_block_records=32,
       frame_read_memory_bytes=16 * 1024 * 1024)   # defaults stay "full" and 16 MiB
```

`_count_positional` calls `_partial_postings(record, token_ids)` when the flag is
set: the side-car header is read and cross-checked, one region per needed block is
fetched and verified, and decoded lists are cached per `(frame, token id)` so a
repeated query is a dictionary hit. `find_matches`, receipts and every other path
are unchanged — they still decode the whole frame and still verify the whole-frame
digest. Nothing enables the partial path except the flag.

Unpaired measurement on the full store (`results/survivor.json`, 240 cold reads,
caches cleared before every read):

| quantity | default | survivor | ratio |
|---|---:|---:|---:|
| cold frame read, mean | 24,832.0 µs | **1,657.1 µs** | 14.99× |
| cold frame read, p50 | 19,707.9 µs | 1,256.9 µs | 15.68× |
| cold frame read vs the **recorded 14.274 ms** | — | 1,657.1 µs | **8.61×** |
| cold query (4 frames), mean | 110,462.7 µs | 6,236.7 µs | 17.71× |
| warm query, p50 | 33.11 µs | 34.88 µs | 0.95× |

The survivor is slower when the workload is already warm, in both rounds. The
flag is a cold-path mechanism.

### What the binding guarantees

The side-car is **authenticated to the committed frame identity**, not just to
its own bytes:

| what is bound | how | what it stops |
|---|---|---|
| side-car → **committed** frame identity | the side-car carries the frame's content address; the engine passes `record["frame_sha256"]` read from the persisted manifest and the constructor rejects any mismatch | a side-car built for another frame, even one that is perfectly self-consistent |
| header → identity and counts | SHA-256 over magic, identity and the ten header fields, checked on open | an edited block count, postings boundary or token-id bound |
| block region → identity, block, offset, span and first token id | `region_digest = SHA-256("cdg-pblock/3" ‖ identity ‖ block index ‖ offset ‖ span ‖ first token id ‖ region bytes)`, verified when the region is read | a block moved to another frame, position or offset — including two frames with byte-identical regions |
| search result → the block itself | a binary search over unverified entries is only a **hint**: the selected block must authenticate the token, and a miss walks forward at most 3 blocks before the reader raises | answering from a tampered entry; this fails closed instead of returning a wrong count |
| side-car → the real file | the frame header is read and compared (`n_tokens`, `n_distinct`, block size, postings start) | a side-car whose counts do not describe the file it is read against |
| identity → **the manifest on disk** | `AnchoredIndexTests` reads `manifest.json` directly, compares the committed `frame_sha256` with the side-car's identity, then overwrites the committed frame **and** its side-car with another frame's valid pair and checks that a fresh read-only engine still refuses | an index that agrees only with itself |

### The partial-verification contract (what a user of the flag accepts)

Setting `frame_read="block"` changes what is verified. Stated as the contract:

1. **The bytes served are authenticated.** Every fetched region is checked against
   a digest that names the committed frame identity, the block, its offset, its
   span and its first token id. A served block is therefore as trustworthy as the
   frame identity the caller already holds.
2. **The rest of the frame is not verified on this path.** A partial read cannot
   prove the whole-frame digest; that needs a Merkle tree over the frame, which
   this format does not claim. A change outside the fetched regions is **not
   detected** by a query served from this flag.
3. **Full verification stays the default.** `frame_read="full"` is the default,
   the flag is off by default, and every other path still reads and verifies the
   whole frame.
4. **A writer who holds the frame is out of scope.** Anyone who can rewrite a
   frame can rebuild a consistent side-car for it; the binding proves provenance
   of the bytes that are served, not the intent of the writer.
5. **Memory is bounded.** The flag keeps parsed indexes and decoded posting lists
   under `frame_read_memory_bytes` and evicts to stay under it (§10).

If any of (1)–(3) is not what a caller wants, the caller must not set the flag.
This is the narrower contract the consultant accepted, and it is why the flag has
not left experiment status.

### Measured cost of the mechanism (`results/accounting.json`)

| cost | value |
|---|---:|
| index construction, per frame | 7.7 / 11.0 / 16.0 / 38.2 ms; **18.2 ms mean**, 72.9 ms total |
| construction as a fraction of one cold read | 0.43 of the 41.9 ms cold read measured in the same run |
| storage added | **8,544 B**, 9.37% of frame bytes, 1.32% of durable bytes (646,398 → 654,942 B) |
| resident memory, 4 parsed indexes | **5,128 B** (1,282 B per frame; entries are fetched, not held) |
| cache growth over 61 queries, `tracemalloc` | 436,204 B, pass peak 455,500 B |
| the same cache, by the engine's own accounting | 279,796 B of a 16,777,216 B budget, 0 evictions |
| rebuild after delete, mean | 21.7 ms |
| one new revision: commit / new frame / new index | 70.7 ms / 16,516 B / 1,740 B and 25.0 ms to build |
| orphaned indexes after an update | **0**, and there is no revision delete API |
| frame bytes per lookup | **1,096.5 B** against 100.7 B the oracle needs, so 995.8 B over-read (90.8%) |
| side-car bytes fetched per lookup | **570.9 B** (§9), down from 1,741.5 B |
| total bytes per lookup | **1,667.3 B**, down from 2,838.0 B |

The 1,096.5 B is a **frame read** per lookup — bytes taken off disk to answer the
query. It is not a write, and not a backup or copy of anything. The 1,741.5 B
figure in the previous round was the side-car read, not the frame.

The read win is real and paired. The costs are also real: construction is ~0.4 of
one cold read per frame, the side-car is 9.4% of frame bytes, and the cache grows
to ~0.44 MB for this workload. On the plus side the maintenance cost is one file
per new frame, written once, with no rewrite and no orphan, and it is rebuilt on
demand if lost.

## 9. The index read: a selectively readable format against B=32

`index_read.py` compares the previous whole-directory side-car (`CDGPB2`, kept
as `legacy_index.py` from commit `b3fb2bd`) with the new fixed-layout side-car
(`CDGPB3`) on the same 4 active frames, 61 queries, 240 reads, B=32 in both
(`results/index_read.json`).

Layout change: the old file was one varint directory that the reader loaded whole.
The new file is a 112-byte header plus 44-byte entries at `112 + 44 * i`, so a
reader fetches only the entries it probes and verifies each block when it reads it.

| per lookup | old `CDGPB2` | new `CDGPB3` | change |
|---|---:|---:|---:|
| side-car bytes read | 1,741.5 B | **570.9 B** | −67.2% |
| side-car read calls | 1 | 11.4 (header + 10.4 entries) | +10.4 |
| frame bytes read | 1,096.5 B | 1,096.5 B | 0 |
| **total bytes read** | **2,838.0 B** | **1,667.3 B** | **−1,170.6 B (−41.2%)** |
| side-car bytes on disk, 4 frames | 6,966 B | 8,544 B | +1,578 B (+22.7%) |
| build time per frame | 16.1 ms | 15.8 ms | −2% |
| postings returned | — | equal to the old format on all 240 reads | checked |

Paired, interleaved timing of one lookup including opening the index (both orders
by seeded coin, 240 pairs, 4,000 resamples): median ratio **0.905**,
95% CI **[0.843, 0.970]**, new format faster in **139 / 240** pairs; p50 923.8 µs
old against 933.6 µs new. The byte saving is unambiguous; the time saving is small
and only just excludes 1.0, because 11 small reads cost about as much as one large
one on this VM.

The entry cache inside one lookup is what made it work: without it the same
measurement read 20.7 entries (1,020.8 B) per lookup instead of 10.4.

**What this changes for the block size.** With a cheap index read, a finer block
stops being expensive per lookup: at B=8 the screen reads 1,213 B in total per
lookup against 1,703 B at B=32, and is 2.3× faster (§6). B=32 remains the flag's
default only because its side-car is 9.4% of frame bytes against 35.8% at B=8. That
trade is an owner decision (§13), not a settled result.

## 10. Memory budget and scaling

The flag now holds its memory under `frame_read_memory_bytes` (default **16 MiB**,
a provisional experimental target, not a final requirement). The budget covers
parsed indexes and decoded posting lists together, and both caches evict to stay
under it; `partial_memory_used`, `partial_memory_budget` and
`partial_cache_evictions` expose what it is doing.

`scaling.py` runs every query against every committed revision
(`Scope.all_history()`) on stores of 4, 9, 16 and 17 frames, twice: once with the
16 MiB target and once with a deliberately tight 8 KiB budget that must evict
(`results/scaling.json`).

| frames | target budget | used | evictions | tight budget | used | evictions | answers equal |
|---:|---:|---:|---:|---:|---:|---:|---|
| 4 | 16,777,216 B | 246,640 B | 0 | 8,192 B | 7,924 B | 822 | yes |
| 9 | 16,777,216 B | 616,284 B | 0 | 8,192 B | 6,596 B | 2,093 | yes |
| 16 | 16,777,216 B | 1,075,480 B | 0 | 8,192 B | 7,992 B | 2,939 | yes |
| 17 | 16,777,216 B | 1,178,216 B | 0 | 8,192 B | 7,992 B | 4,485 | yes |

What the numbers say:

* **The target is a cap, not a working set.** 17 frames of this corpus need
  1,178,216 B, so the provisional 16 MiB target would hold about 228 frames of
  this size. The target is not reached here, and it is not evidence that it is the
  right number for a larger corpus.
* **Eviction runs and does not change an answer.** Under 8 KiB the flag evicted up
to 4,485 times in one pass and every one of the 61 queries still matched the full
read.
* **The budget enforces an estimate, not RSS.** The engine counts 279,796 B for
  the cache while `tracemalloc` measured 436,204 B of growth for the same workload
  (1.56×). The estimate is the number eviction acts on, so a 16 MiB budget is a cap
  on the estimate. This is a limitation, not a solved problem.
* **Zero is allowed.** `frame_read_memory_bytes=0` keeps nothing, still answers
  every query correctly, and is covered by a test.

## 11. Tests: what passed and what failed

`tests/integrated/test_partial_frame.py`, **24 tests, 24 pass, 0 fail**
(`python -m unittest discover -s tests/integrated -p 'test_partial_frame.py'`).

| area | test | result |
|---|---|---|
| binding | index identity equals the committed frame digest | pass |
| binding | index naming another frame is rejected (message: "belongs to another frame") | pass |
| binding | transplanted index rejected even when the block bytes are identical (message: "region digest") | pass |
| binding | index reports the identity it was built for | pass |
| integrity | corruption in a needed region is rejected | pass |
| integrity | corruption in an unneeded region is **not** verified by a partial read, and the default path still rejects it | pass |
| integrity | a hand-edited side-car fails its own digest | pass |
| integrity | side-car is deterministic and starts at the postings boundary | pass |
| equivalence | counts equal the full path on 10 queries | pass |
| equivalence | byte spans and token ids equal the full path | pass |
| equivalence | read set exactly equals an independent walk of the frame layout, per query per record, and never touches a span byte | pass |
| equivalence | read-only reopen uses the same index | pass |
| lifecycle | build → delete → rebuild gives the same bytes and the same answer | pass |
| lifecycle | corrupted index refused, then delete repairs the store | pass |
| lifecycle | a new revision gets a new frame and a new index, and the old frame stays readable | pass |
| lifecycle | a repeated query reads no frame and no index | pass |
| contract | absent token reads no frame | pass |
| contract | default path unchanged; bad flag values rejected | pass |
| anchoring | side-car identity equals the `frame_sha256` committed in `manifest.json`, read from disk | pass |
| anchoring | a self-consistent foreign frame plus its valid side-car, placed at the committed path, is rejected | pass |
| budget | a 1 KiB budget evicts and every answer still equals the full path | pass |
| budget | budget 0 keeps nothing and still answers | pass |
| budget | a negative budget is rejected | pass |
| scaling | 36 frames: 16 MiB holds the workload with no eviction; every answer equals the full path | pass |

The rest of `tests/integrated` also runs: **201 tests, 2 failures, 1 skipped**, both failures in
`test_baseline_contract` and both the environment's missing native FTS5 build
(`set CDG_FTS_EXTENSION or SQLITE3_EXT_INCLUDE`). They are unrelated to this
change and the extension was not built here.

## 12. Reproduction

```bash
python3 -m venv .venv-cold
.venv-cold/bin/pip install zstandard==0.25.0        # source store only
.venv-cold/bin/python research/cdg-cold-001/split.py            # §2, §3
.venv-cold/bin/python research/cdg-cold-001/split.py --fadvise  # page cache dropped
.venv-cold/bin/python research/cdg-cold-001/screen.py           # §6
.venv-cold/bin/python research/cdg-cold-001/survivor.py         # §8 unpaired
.venv-cold/bin/python research/cdg-cold-001/paired.py           # §7 paired
.venv-cold/bin/python research/cdg-cold-001/accounting.py       # §8 costs
.venv-cold/bin/python research/cdg-cold-001/index_read.py       # §9 index read
.venv-cold/bin/python research/cdg-cold-001/scaling.py          # §10 memory
.venv-cold/bin/python -m unittest discover -s tests/integrated -p 'test_partial_frame.py'
```

| file | role |
|---|---|
| `data/` | byte-identical copy of the CDG-EXP-001 corpus, digest-checked on load |
| `common.py` | corpus loader, store builder, I/O counters, section split |
| `byte_oracle.py` | the exact byte oracle (§5) |
| `mechanisms.py` | C1, C2, C3 readers and their side-car builders |
| `legacy_index.py` | the v2 whole-directory index from `b3fb2bd`, the B=32 comparison baseline |
| `split.py`, `screen.py`, `survivor.py`, `paired.py`, `accounting.py`, `index_read.py`, `scaling.py` | the seven measurement stages |
| `results/*.json` | authoritative outputs for §1–§10 |
| `cdg/partial_frame.py` | the survivor, product code |
| `tests/integrated/test_partial_frame.py` | equality, read-set, binding and lifecycle tests |

## 13. What this does not establish

1. **Not at the floor, but the index is no longer the bigger term.** The survivor
   reads 1,096.5 B of **frame** per lookup (not a write of any kind) against 100.7 B
   the oracle needs, plus 570.9 B of side-car, 1,667.3 B in total. The frame is now
   1.9× the side-car read, where it was 0.6×. The next target is the frame read
   through a finer block (§6, §9), not the index.
2. **Warm workloads gain nothing.** 40.41 → 42.85 µs p50 on this run (6% slower).
   The flag is a cold-path mechanism, not a replacement.
3. **Whole-frame verification is lost on the partial path**, and this is now a
   bound, tested limit rather than a note.
4. **One corpus, one machine.** 30 revisions of repository Markdown, one Linux VM,
   no CPU pinning. The machine offset moved between +6% and +33% across runs; only
   the paired ratios are stable, and that is what §7 reports.
5. **`find_matches` and receipts are untouched.** They still pay the full decode;
   the span-prefix oracle says what a partial span read would need, and it is not
   implemented.
6. **The side-car is a cache, not a generation artifact.** It is not covered by a
   manifest and has no eviction policy on disk. It is one file per frame, written
   once, rebuilt on demand, and never orphaned because there is no revision delete
   API. The format is versioned by its magic (`CDGPB3`), and a side-car of another
   version is refused rather than trusted; deleting it makes the engine rebuild it.
   The identity check that makes it safe is the committed digest, not the format.
7. **The memory budget bounds an estimate.** 279,796 B accounted against 436,204 B
   of `tracemalloc` growth on the same workload (1.56×), and the 16 MiB target was
   never reached, so it is untested at the scale it names. Memory is now bounded by
   design and tested for eviction, not proven to match RSS.
8. **The index read costs 11.4 small reads instead of 1 large one.** It saves 67%
   of side-car bytes and only about 10% of the lookup time, so on a device where a
   read call is expensive the trade could reverse. It was not measured on another
   device.

## 14. Owner decisions

1. **Block size: keep B=32 or move to B=8?** With a selective index, B=8 reads
   1,213 B per lookup against 1,703 B and is 2.3× faster, at 35.8% of frame bytes
   of side-car against 9.4%. The flag still ships B=32. This needs a decision on
   whether durable side-car bytes or per-lookup bytes matter more.
2. **Is 16 MiB the right budget?** It held 17 frames at 1,178,216 B, so it is a cap
   well above this workload, and it bounds an estimate that under-counts measured
   growth by 1.56×. A smaller default, or a budget expressed in RSS, is a decision
   this experiment cannot make.
3. **Does the partial-verification contract (§8) get accepted for the flag?** If
   yes, the flag is still experimental until it has a scale test that reaches the
   budget.
4. **Should the side-car become a generation artifact?** It is still an unmanifested
   cache. Making it part of a generation would change the commit path and the
   durable-byte accounting, which this experiment did not do.
