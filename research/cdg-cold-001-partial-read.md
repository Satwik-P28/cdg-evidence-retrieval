# CDG-COLD-001 — partial reads of the cold frame path

Status: **experiment complete, one mechanism survived, flag-gated, default path
and default verification unchanged.** Branch `research/cdg-cold-001-partial-read`,
base commit `000b276847fecc9d7f82fe0c10f170e776eee028`, draft PR #173.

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

| mechanism | p50 µs | frame B read | index B read | over-read B | index B added | oracle covered | answer equal |
|---|---:|---:|---:|---:|---:|---|---|
| control (full read) | 23,101 | 25,149 | 0 | 0 (all of it) | 0 | — | — |
| C1, B=8 | **699** | 354 | 7,385 | 254 | 14,769 | yes | yes |
| C1, B=32 | **860** | 1,106 | 1,926 | 1,006 | 3,852 | yes | yes |
| C1, B=128 | 1,900 | 3,485 | 554 | 3,384 | 1,107 | yes | yes |
| C2, per-token | 4,096 | **101** | 4,883 | **0** | 9,765 | yes | yes |
| C3, columns | 10,409 | 13,194 | 0 | 13,093 | 64 | yes | yes |

All five candidates passed exactness and the read-set check on all 96 reads. The
screen was decided by time, bytes and integrity, not by a failure.

**What survived: C1 with B=32.** Reasons, in order:

1. **C2 reads the fewest bytes and is 4.8× slower than C1.** Its zero over-read is
   real, but the directory (4,883 B per read here, more than the frame bytes it
   saves) has to be read and parsed on every cold read, and each record needs its
   own `pread`. A finer index is not a faster one.
2. **C3 removes the spans section and still lands at 10.4 ms.** Deleting half the
   parse from a 17 ms path leaves 7 ms of posting parse.
3. **C1/B=8 is 1.2× faster than C1/B=32 on this run and 3.8× more index** (14,769 B
   against 3,852 B). The two block sizes trade index parse against over-read and
   land within a run's noise of each other. B=32 is chosen because its index is
   **7.7% of frame bytes in the screen store (29.4% at B=8)** and 7.6% on the full
   store, while the screen does not show B=8 winning by more than that noise.
4. **C1/B=128 keeps the smallest index (1,107 B) and costs 2.2× the time of B=32**,
   because one block of 128 records is 3,485 B fetched and parsed per read.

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

| comparison | pairs | default | survivor | paired ratio (median) | 95% CI on the ratio | survivor faster | speedup (median, CI) |
|---|---:|---:|---:|---:|---|---:|---|
| cold frame read | 240 | 18,167.9 µs mean / 13,985.5 p50 | **1,166.8 µs mean / 952.2 p50** | **0.06727** | [0.05883, 0.07148] | **240 / 240** | **14.87× [13.99, 17.00]** |
| cold count query | 61 | 70,863.3 µs mean / 69,364.8 p50 | **4,581.3 µs mean / 3,598.0 p50** | **0.05277** | [0.04499, 0.06342] | **61 / 61** | **18.95× [15.77, 22.23]** |

The survivor won every pair, on both measures, and no pair is close: the upper
bound of the ratio interval is 0.071, so it was at least 14× faster in every
resampled median.

**The machine offset actually observed in this run**: the default path's own cold
frame mean was **18,167.9 µs against the recorded 14,273.9 µs (+27.28%)**, and its
warm count p50 was **31.65 µs against the recorded 23.740 µs (+33.32%)**. The
offset is larger than in the unpaired runs (+6% to +16%), and it is not stable, so
the paired ratio — not the absolute value — is what this experiment supports.

## 8. The survivor, behind a flag, on the real path

`cdg/partial_frame.py` implements the C1 format and reader. `cdg/engine.py` gains
two constructor parameters and one branch:

```python
Engine(root, frame_read="block", frame_block_records=32)   # default stays "full"
```

`_count_positional` calls `_partial_postings(record, token_ids)` when the flag is
set: the header is read and cross-checked, one region per needed block is fetched
and verified, and decoded lists are cached per `(frame, token id)` so a repeated
query is a dictionary hit. `find_matches`, receipts and every other path are
unchanged — they still decode the whole frame and still verify the whole-frame
digest. Nothing enables the partial path except the flag.

Unpaired measurement on the full store (`results/survivor.json`, 240 cold reads,
caches cleared before every read):

| quantity | default | survivor | ratio |
|---|---:|---:|---:|
| cold frame read, mean | 15,114.0 µs | **985.5 µs** | 15.34× |
| cold frame read, p50 | 13,046.7 µs | 908.6 µs | 14.36× |
| cold frame read vs the **recorded 14.274 ms** | — | 985.5 µs | **14.48×** |
| cold query (4 frames), mean | 61,505.8 µs | 3,533.9 µs | 17.40× |
| warm query, p50 | 40.41 µs | 42.85 µs | 0.94× |

### What the binding guarantees

The side-car is **authenticated to the committed frame identity**, not just to
its own bytes:

| what is bound | how | what it stops |
|---|---|---|
| side-car → frame identity | the side-car carries the frame's content address; the engine passes `record["frame_sha256"]` from the committed generation and the constructor rejects any mismatch | a side-car built for another frame |
| block region → frame identity **and** block position | `region_digest = SHA-256("cdg-pblock/2" ‖ frame identity ‖ block index ‖ region bytes)` | a block moved to another frame or another position, even when two frames contain byte-identical block regions |
| side-car → its own contents | trailing SHA-256 over every field | a hand-edited offset, length or digest |
| side-car → the real file | the frame header is read and compared (`n_tokens`, `n_distinct`, block size, postings start) | a side-car whose counts do not describe the file it is read against |

**What it still cannot check.** It cannot prove that the whole frame file hashes
to the committed identity, because it does not read the whole frame. A change
outside the fetched regions is not detected; only the bytes that are served are
verified. It also cannot stop a party who already holds the frame from building a
fresh valid side-car for it — the binding proves provenance of the bytes, not the
intent of a writer with the frame in hand.

### Measured cost of the mechanism (`results/accounting.json`)

| cost | value |
|---|---:|
| index construction, per frame | 9.7 / 14.3 / 22.0 / 33.5 ms; **19.9 ms mean**, 79.5 ms total |
| construction as a fraction of one cold read | 0.74 of the 27.0 ms cold read measured in the same run |
| storage added | **6,966 B**, 7.64% of frame bytes, 1.08% of durable bytes (646,398 → 653,364 B) |
| resident memory, 4 parsed indexes | 30,424 B (7.6 KB per frame) |
| resident memory, decoded posting cache after 61 queries | 921,429 B |
| memory peak, indexes plus cache | 971,085 B |
| rebuild after delete, mean | 14.7 ms |
| one new revision: commit / new frame / new index | 40.1 ms / 16,516 B / 1,411 B and 17.0 ms to build |
| orphaned indexes after an update | **0**, and there is no revision delete API |
| over-read per lookup | 993.8 B of 1,094.5 B read (90.8%); oracle needs 100.7 B |
| side-car bytes fetched per lookup | 1,741.5 B — **more than the frame read** |

The read win is real and paired. The costs are also real: construction is ~0.7 of
one cold read per frame, the index is 7.6% of frame bytes, and memory is ~1 MB for
this workload. On the plus side the maintenance cost is one file per new frame,
written once, with no rewrite and no orphan, and it is rebuilt on demand if lost.

## 9. Tests: what passed and what failed

`tests/integrated/test_partial_frame.py`, **18 tests, 18 pass, 0 fail**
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

The rest of `tests/integrated` also runs: **195 tests, 2 failures**, both in
`test_baseline_contract` and both the environment's missing native FTS5 build
(`set CDG_FTS_EXTENSION or SQLITE3_EXT_INCLUDE`). They are unrelated to this
change and the extension was not built here.

## 10. Reproduction

```bash
python3 -m venv .venv-cold
.venv-cold/bin/pip install zstandard==0.25.0        # source store only
.venv-cold/bin/python research/cdg-cold-001/split.py            # §2, §3
.venv-cold/bin/python research/cdg-cold-001/split.py --fadvise  # page cache dropped
.venv-cold/bin/python research/cdg-cold-001/screen.py           # §6
.venv-cold/bin/python research/cdg-cold-001/survivor.py         # §8 unpaired
.venv-cold/bin/python research/cdg-cold-001/paired.py           # §7 paired
.venv-cold/bin/python research/cdg-cold-001/accounting.py       # §8 costs
.venv-cold/bin/python -m unittest discover -s tests/integrated -p 'test_partial_frame.py'
```

| file | role |
|---|---|
| `data/` | byte-identical copy of the CDG-EXP-001 corpus, digest-checked on load |
| `common.py` | corpus loader, store builder, I/O counters, section split |
| `byte_oracle.py` | the exact byte oracle (§5) |
| `mechanisms.py` | C1, C2, C3 readers and their side-car builders |
| `split.py`, `screen.py`, `survivor.py`, `paired.py`, `accounting.py` | the five measurement stages |
| `results/*.json` | authoritative outputs for §1–§8 |
| `cdg/partial_frame.py` | the survivor, product code |
| `tests/integrated/test_partial_frame.py` | equality, read-set, binding and lifecycle tests |

## 11. What this does not establish

1. **Not at the floor.** The survivor reads 1,094.5 B per lookup against 100.7 B
   needed, and its side-car read (1,741.5 B) is larger than the frame read. The
   next target is the index read and the block granularity, not the frame.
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
   manifest and has no eviction policy. It is one file per frame, written once,
   rebuilt on demand, and never orphaned because there is no revision delete API.
   The format is versioned by its magic (`CDGPB2`), and a side-car of another
   version is refused rather than trusted; deleting it makes the engine rebuild it.
7. **Memory is measured, not budgeted.** 971,085 B peak for 4 frames and 61
   queries on one workload; the posting cache is bounded at 4,096 entries but the
   per-entry size is not bounded by the design.
