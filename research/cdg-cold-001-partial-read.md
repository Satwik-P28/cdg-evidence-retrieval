# CDG-COLD-001 — partial reads of the cold frame path

Status: **experiment complete, one mechanism survived, flag-gated, default path
unchanged.** Branch `research/cdg-cold-001-partial-read`, base commit
`000b276847fecc9d7f82fe0c10f170e776eee028`.

Every number below comes from a command run in this workspace; the JSON next to
each table is the authoritative output.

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
| cold frame, mean | 14.274 ms | **16.256 ms** (engine `_frame`), 15.077–16.510 ms over three runs | **not reproduced**: +10% to +16% |
| warm count query, p50 | 23.740 µs | 26.69 µs and 29.59 µs (two runs) | **not reproduced**: +12% to +25% |

Two of the four do not reproduce. Both are timings on a shared VM whose load
varies; the byte figures reproduce to the byte. I do **not** rely on the warm p50
anywhere below. I do report the survivor against both the recorded 14.274 ms and
a control measured in the same process, because a 10–16% machine offset would
otherwise be attributed to the mechanism.

Corpus: the committed CDG-EXP-001 corpus, copied byte-identically into
`research/cdg-cold-001/data/` (`revisions.jsonl.gz`, sha256
`5e23806b…0db7a2`, 30 revisions, 4 active documents, 61 queries). Store:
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
| record-byte share needed | **0.19%** of records |
| bytes read per frame | **22,791.25** |
| bytes the query needs per frame | **100.70** |
| bytes read that the query does not need | **22,690.55** (**99.56%**) |
| frame header bytes | 15 |
| syscalls: `open` / `seek` / `read` / `close` | 244 / 244 / 484 / 244 per 240 reads |
| `/proc/self/io` `rchar` / `syscr` over the loop | 5,525,610 B / 1,442 calls |
| page-cache-dropped run: bytes fetched from storage | 6,144,000 B (25,600 B per read) |

Three findings decide everything after this point.

1. **The bytes are not the cost.** Reading 22.8 KB costs 21.6 µs warm and
   336.1 µs with the page cache genuinely dropped; parsing it costs 16.2 ms.
   A mechanism that only reads fewer bytes cannot reach the target — it must
   also parse fewer bytes. (CDG-EXP-001's R29 lesson, again.)
2. **Both sections are parsed and only one is used.** Spans cost 8.3 ms of
   parse and a count query reads none of them.
3. **A cold read here is real.** `posix_fadvise(POSIX_FADV_DONTNEED)` works in
   this VM: the kernel then fetches 25,600 B per read from storage. The "cold"
   column above is not a warm read in disguise.

## 3. The ceiling, and the floor

If the engine read only the bytes a query needs:

* **bytes**: 100.70 B needed of 22,791.25 B read = **0.44%**. The floor is the
  unavoidable metadata read: the 15-byte frame header plus one index entry
  (36 B) = **51 B**, which is 0.22% of the frame.
* **time**: the measured floor is `open + seek + read the header` =
  **17.95 µs** (19.36 µs with the page cache dropped) against a 16,287.3 µs
  cold read. Ceiling = `1 − 17.95 / 16,287.3` = **99.89%**.

Applied to the recorded figure: 0.9989 × 14.274 ms = **14.257 ms removable**,
leaving a **15.9 µs** floor (the recorded floor scaled by the same ratio).

The floor is a floor, not an estimate: it excludes the whole-frame digest. A
partial read cannot verify a digest that covers bytes it did not fetch, so any
mechanism that keeps whole-frame verification must also read the frame. That
trade-off is stated per mechanism in §4 and measured in §7.

## 4. Three mechanisms, and the invariant each must hold

All three are derived side-cars. The frame file is never modified, and the
default engine path is untouched.

**C1 — coarse block index** (`cdg/partial_frame.py`, `mechanisms.BlockReader`).
A side-car maps a block of `B` consecutive posting records to its byte range,
with a SHA-256 per block. A read fetches the header plus one region per block
that holds a requested token id. Index cost ≈ 36–40 B per block. Over-read ≤
`B` records. The bytes it serves are verified.

**C2 — per-token directory, two-level with a partial read**
(`mechanisms.TokenReader`). One directory entry per distinct token: record
offset, record length, token-id delta. A read fetches the whole directory, then
one exact record per requested token. Over-read = 0 by construction. Index cost
≈ 3–5 B per distinct token; the directory must be read in full to be searched.
No per-record digest, so the bytes served are checked only structurally (canonical
varints, increasing positions, in-range positions).

**C3 — column-wise layout** (`mechanisms.ColumnReader`). The frame is split into
a postings column and a spans column. A count read fetches only the postings
column and parses all of it. No span bytes and no span parsing; zero reduction
in posting over-read. Index cost = 32 B per frame (the second digest).

Invariant for all three, and for the survivor: **for every query, the answer
(counts per revision), the byte spans and the token ids stay identical**, and
the read set is a superset of the oracle. C1 also keeps per-region verification;
C2 and C3 keep their own digests but verify different granularities. None of them
verifies the whole-frame digest, and none claims to.

## 5. The exact byte oracle

`byte_oracle.py` answers, at byte granularity, which bytes one query on one frame
truly needs. It walks the documented `cdg-index/1` layout with its own loop, and
for every record range it reports it decodes that range in isolation and compares
the result with `cdg.postings.decode_frame`. A wrong range raises.

Oracle for a count query: the header plus one record per requested token id that
exists. Not needed: every other record, the whole span section, and the trailing
frame digest (see the floor above).

Measured on the full store: **100.70 B needed per frame read, 0.44% of the frame,
2.775 records of 1,456.5** (`results/split.json`, `results/survivor.json`).

The oracle also settles the span question: span starts are stored as deltas from
the previous start, so no single span can be read without decoding every span
before it. For `find_matches` the needed set is the span *prefix* up to the last
matched position (`oracle_ranges(..., for_spans=True, last_position=...)`). That
is why the survivor changes only the count path, and `find_matches` continues to
use the full frame.

## 6. Screening on a small store

`screen.py`, 6 revisions, 2 active documents (frames of 11,474 B and 38,824 B,
1,011 and 2,212 records), 61 queries, 96 cold reads per mechanism. Cold = every
in-memory cache dropped before the read. Control = `read_bytes` + `decode_frame`
on the same queries.

Per cold read, µs and bytes (`results/screen.json`):

| mechanism | p50 µs | mean µs | frame B read | index B read | over-read B | index B added | oracle covered | answer equal |
|---|---:|---:|---:|---:|---:|---:|---|---|
| control (full read) | 22,341 | 17,419 | 25,149 | 0 | 0 (all of it) | 0 | — | — |
| C1, B=8 | **720** | 809 | 354 | 7,353 | 254 | 14,705 | yes | yes |
| C1, B=32 | **723** | 819 | 1,106 | 1,894 | 1,006 | 3,788 | yes | yes |
| C1, B=128 | 1,814 | 2,047 | 3,485 | 522 | 3,384 | 1,043 | yes | yes |
| C2, per-token | 3,888 | 3,370 | **101** | 4,883 | **0** | 9,765 | yes | yes |
| C3, columns | 10,049 | 7,029 | 13,194 | 0 | 13,093 | 64 | yes | yes |

All five candidates passed exactness and the read-set check on all 96 reads.
The screen was therefore decided by time, bytes and integrity, not by a failure.

**What survived: C1 with B=32.** Reasons, in order:

1. **C2 reads the fewest bytes and is 5.4× slower than C1.** Its zero over-read
   is real, but the directory (4,883 B per read here, twice the frame bytes it
   saves) has to be read and parsed on every cold read, and each record needs
   its own `pread`. A finer index is not a faster one.
2. **C3 removes the spans section and still lands at 10.0 ms.** Deleting half the
   parse from a 17 ms path leaves 7 ms of posting parse, and that section alone is
   the floor. The column split is a storage idea, not a latency idea.
3. **C1/B=8 ties C1/B=32 on time and costs 3.9× the index.** At B=8 the index
   (7,353 B) is 21× the frame bytes read, so the index parse replaces the parse
   it saved. B=32 is the knee: 7.5% index overhead on the full store, 1.1 KB read
   per lookup.
4. **C1/B=128 keeps the smallest index (1,043 B) and costs 2.5× the time of
   B=32**, because one block of 128 records is 3,485 B fetched and parsed per
   read against 1,106 B at B=32.

C1 also keeps a digest per region, so the bytes it serves are verified with a
256-bit digest, which C2 cannot afford at per-token granularity. That is not a
timing argument, but it removes the only reason to prefer C2.

Negative results retained: C2 and C3 do not survive screening, and the coarse
index is *not* monotonically better as it gets coarser — B=128 is 2.5× slower
than B=32 on the same store.

## 7. The survivor, behind a flag, on the real path

`cdg/partial_frame.py` implements the C1 format and reader. `cdg/engine.py` gains
two constructor parameters and one branch:

```python
Engine(root, frame_read="block", frame_block_records=32)   # default stays "full"
```

`_count_positional` calls `_partial_postings(record, token_ids)` when the flag is
set: the header is read and cross-checked against the side-car, one region per
needed block is fetched and verified, and decoded lists are cached per
`(frame, token id)` so a repeated query is a dictionary hit. `find_matches`,
receipts and every other path are unchanged — they still decode the whole frame
and still verify the whole-frame digest.

Side-car format (`CDGPB1`): frame counts and section offsets, the frame's last
token id (so an absent token reads nothing), then per block its byte offset, its
first token id and a SHA-256 of its region, then a SHA-256 of the side-car.
A side-car is built once per frame (50–69 ms for the four active frames) and
written under `<root>/frame_index/`; it is a cache, not part of a generation.

### Measured against 14.27 ms

`survivor.py`, full store, 61 queries, 240 cold frame reads, caches cleared
before every read (`results/survivor.json`):

| quantity | default path | survivor | ratio |
|---|---:|---:|---:|
| cold frame read, mean | 15,187.4 µs | **987.7 µs** | **15.38×** |
| cold frame read, p50 | 12,936.8 µs | **884.4 µs** | 14.63× |
| cold frame read vs the **recorded 14.274 ms** | — | 987.7 µs | **14.45×** |
| cold query (4 frames, caches cleared), mean | 66,976.0 µs | **3,991.9 µs** | 16.78× |
| cold query, p50 | 65,741.8 µs | 3,531.3 µs | 18.62× |
| warm query, p50 | 37.29 µs | 39.25 µs | 0.95× |

Cost of the mechanism, measured:

| quantity | value |
|---|---:|
| side-car bytes added | 6,838 B |
| as a fraction of frame bytes | 7.50% |
| as a fraction of durable bytes | 1.06% (646,398 → 653,236 B) |
| side-car bytes fetched per lookup | 1,709.5 B |
| frame bytes fetched per lookup | 1,094.5 B |
| bytes needed per lookup (oracle) | 100.7 B |
| **over-read per lookup** | **993.8 B (90.8% of what it reads)** |

So the survivor reaches **987.7 µs against 14.274 ms**, 14.45× better. That
removes **93.1% of what the ceiling says is removable** (0.9308 of the 0.9989
ceiling), and its own 988 µs is the residual. The residual is measured, not
guessed: 1,094.5 B fetched per lookup against 100.7 B needed, and the side-car
read (1,709.5 B) is now **larger than the frame read**. The next target is the
index read and the block granularity, not the frame.

Equality, on all 61 queries: counts equal 61/61, byte spans equal 61/61, token
ids equal 61/61, read set a superset of the oracle 100% of the time, 0 uncovered
oracle bytes.

### What the flag does not promise

* A partial read verifies the side-car, the frame header cross-check and every
  block region it fetches. It does **not** verify the whole-frame digest. A frame
  corrupted inside a block the query never touches is served correctly and
  silently; the default path raises. This is the same limit
  `FrameSourceStore.get_span` documents, and it is asserted in both directions by
  `test_corrupted_unneeded_region_is_not_verified`.
* The posting cache is bounded at 4,096 `(frame, token)` entries and is not
  measured for memory beyond that bound.
* Only the count path uses it. `find_matches` and receipts are unchanged.

## 8. Tests

`tests/integrated/test_partial_frame.py`, 12 tests, all pass
(`python -m unittest discover -s tests/integrated -p 'test_partial_frame.py'`):

| test | what fails if it breaks |
|---|---|
| `test_partial_count_equals_full_count` | any count difference on 10 queries |
| `test_token_ids_and_spans_are_unchanged` | any span or token-id difference |
| `test_read_set_is_exact_and_covers_the_oracle` | the read set is compared with an **independent** walk of the frame layout, per query per record; a byte too many or too few fails |
| `test_repeated_query_reads_no_frame` | a repeat query that touches the frame again |
| `test_absent_token_reads_no_frame` | an absent token that reads a block |
| `test_corrupted_needed_region_is_rejected` | a corrupted needed byte that is served |
| `test_corrupted_unneeded_region_is_not_verified` | a partial read that claims whole-frame verification, or a default path that stops verifying it |
| `test_index_digest_is_checked` | a side-car edited after the fact |
| `test_index_is_deterministic_and_describes_its_frame` | non-deterministic or misaligned side-cars |
| `test_read_only_reopen_uses_the_same_index` | a store that needs a rebuild to be read |
| `test_default_path_is_unchanged` | the flag leaking into the default path |
| `test_flag_validation` | bad flag values accepted |

The rest of `tests/integrated` also runs: 188 tests, 2 failures, both in
`test_baseline_contract` and both the environment's missing native FTS5 build
(`set CDG_FTS_EXTENSION or SQLITE3_EXT_INCLUDE`), unrelated to this change and
not built here.

## 9. Reproduction

```bash
python3 -m venv .venv-cold
.venv-cold/bin/pip install zstandard==0.25.0        # source store only
.venv-cold/bin/python research/cdg-cold-001/split.py            # §2, §3
.venv-cold/bin/python research/cdg-cold-001/split.py --fadvise  # page cache dropped
.venv-cold/bin/python research/cdg-cold-001/screen.py           # §6
.venv-cold/bin/python research/cdg-cold-001/survivor.py         # §7
.venv-cold/bin/python -m unittest discover -s tests/integrated -p 'test_partial_frame.py'
```

| file | role |
|---|---|
| `data/` | byte-identical copy of the CDG-EXP-001 corpus, digest-checked on load |
| `common.py` | corpus loader, store builder, I/O counters, section split |
| `byte_oracle.py` | the exact byte oracle (§5) |
| `mechanisms.py` | C1, C2, C3 readers and their side-car builders |
| `split.py`, `screen.py`, `survivor.py` | the three measurement stages |
| `results/split.json`, `results/split-fadvise.json`, `results/screen.json`, `results/survivor.json` | authoritative outputs |
| `cdg/partial_frame.py` | the survivor, product code |
| `tests/integrated/test_partial_frame.py` | equality, read-set and integrity tests |

## 10. What this does not establish

1. **Not at the floor.** 987.7 µs is 6.9% of the 99.89% ceiling. The index read
   and block granularity are the remaining cost, and both are measured, not
   estimated.
2. **Warm workloads gain nothing.** 37.29 → 39.25 µs p50 (5% slower): the flag
   re-reads what the default path keeps decoded. The flag is a cold-path
   mechanism, not a replacement.
3. **Whole-frame verification is lost on the partial path.** Stated, tested, and
   limited to the bytes that are actually served.
4. **One corpus, one machine.** 30 revisions of repository Markdown, one Linux
   VM, no CPU pinning, no frequency control. Repeated means on the control moved
   between 15.08 and 15.47 ms and the warm p50 between 26.7 and 29.6 µs across
   runs, so relative ratios are the only stable quantity here.
5. **`find_matches` and receipts are untouched.** They still pay the full decode;
   the span prefix oracle in §5 says what a partial span read would need, and it
   is not implemented.
6. **The side-car is a cache, not a generation artifact.** It is not covered by a
   manifest, has no eviction policy, and is rebuilt on demand if deleted.
