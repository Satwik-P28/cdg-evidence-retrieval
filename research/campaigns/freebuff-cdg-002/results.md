# CDG-FB-002 — storage integrity, compression and exact temporal index results

Status: **development evidence**, not independent replication.  No superiority claim is made.
Base campaign head `77e42b584f76f74f306b8eee3ac4a237e8181463`; work continues on
`freebuff/6f1f2d6c0382beb73a39b972`.

## 1. P0 persistence and correctness audit

### Confirmed bugs and fixes

1. **Vocabulary/manifest publication order.** `commit_generation` wrote `vocab.bin` before the
   manifest.  A process killed in that window left the old manifest pointing at a vocabulary whose
   digest no longer matched, making every old generation unreadable.  Vocabulary is now stored as
   immutable content-addressed snapshots under `vocab/<sha256>.bin`; the manifest names the
   snapshot and `vocab.bin` is only a legacy fallback.  The failing process-kill regression is
   `test_crash_after_vocab_before_manifest_leaves_old_generation_readable`: a child exits 97 after
   writing the new snapshot, the parent reopens generation 1, reads its old phrase, sees the new
   phrase absent, then recovers and commits generation 2.
2. **Silent non-POSIX writer fallback.**  A writable engine without `fcntl` used to continue
   without a lock.  It now raises `StorageError`; two real processes are tested
   (`test_second_process_writer_is_rejected`, second child exits 3).  The lock is acquired before
   any writable source adapter is constructed, so a losing writer cannot truncate the winner's
   interrupted tail (`test_losing_writer_cannot_mutate_the_winner_source_tail` asserts the pack is
   byte-identical after rejection).
3. **Interrupted source tail made the store unopenable.**  Read-only opens ignored an incomplete
   trailing record but rejected a complete unreferenced torn record.  They now ignore both when
   the complete record's digest is not referenced by committed state; writable opens truncate to
   the last valid record.  A committed source that is missing, truncated or payload-corrupt is
   still fatal, checked on open (`test_committed_complete_torn_record_is_rejected_on_open`);
   `test_unreferenced_complete_torn_record_is_ignored_then_repaired` covers recovery.  The
   compressed frame pack and mapping index use the same last-record recovery rule; a committed
   frame that disappears is caught by the mapping check.  A complete orphan record remains
   unservable and is not mistaken for committed evidence.
4. **Receipt completeness.**  Regression tests now cover omitted revisions, duplicate entries,
   invalid generation references, incorrect range boundaries, corrupted source bytes, forged span
   digests, reordered (order-insensitive but otherwise exact) entries, tokenizer fingerprint
   mismatch, wrong generation vocabulary identity and tombstoned/out-of-scope revisions.  Frame
   digests may be `null` only for compact revisions; all other receipts retain full frame identity.

These are **process-interruption** tests.  `_atomic_write` fsyncs the temporary file, replaces it,
and fsyncs the parent directory; source/frame/index appends fsync before publication.  That is the
documented ordering, not evidence of power-loss safety on every filesystem.

## 2. P1 query-capable compressed source storage

Implementation: `cdg/compressed_store.py` and `cdg/source_store.py`.

- Frame pack records carry both a compressed-payload SHA-256 and a raw-frame SHA-256.
- Source mappings are JSON records with a per-record SHA-256; source length and the concatenated
  frame lengths must agree on open.  The manifest also persists a per-source canonical mapping
  digest; a mapping swapped between two committed sources is rejected on open.  Without that
  field (stores written before this audit) the mapping is only checksummed, not bound to the
  manifest, and that compatibility limit is explicit.
- `Engine.source_bytes`/`source_span` accept only digests referenced by a committed live revision;
  an unpublished orphan blob is not served.
- `whole`: one Zstandard frame per source; a span read decompresses the whole source.
- `fixed`: independently compressed fixed-size frames (512 B through 64 KiB grid).
- `cdc`: gear-hash content-defined frames, average 4096, min 1024, max 16384, deduplicated by raw
  frame digest across revisions.
- `source_bytes()` verifies the whole-source digest.  `source_span()` verifies only the frames it
  touches and explicitly does not claim whole-source authentication.

Complete durable store, real_git (365,368 source bytes, 11 revisions):

| Mode | Frame size | Durable bytes | Reduction vs raw | Source bytes | Frame payload | Mapping | Frames | Mean bytes read/evidence | Mean decompressed/evidence |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| raw | — | 614,562 | 0.0% | 365,767 | 365,767 | 0 | 0 | 45,202 | 0 |
| whole | — | 393,998 | 35.9% | 144,475 | 141,190 | 2,507 | 11 | 17,170 | 45,202 |
| cdc | 4096 | 334,720 | 45.5% | 85,199 | 74,290 | 8,556 | 34 | 2,633 | 5,687 |
| fixed | 512 | 374,625 | 39.0% | 125,103 | 59,267 | 54,100 | 170 | 348 | 509 |
| fixed | 1024 | 339,180 | 44.8% | 89,657 | 55,051 | 28,389 | 90 | 627 | 1,016 |
| fixed | 4096 | **318,542** | **48.2%** | 69,019 | 57,954 | 8,712 | 34 | 1,958 | 3,873 |
| fixed | 16384 | 339,305 | 44.8% | 89,781 | 84,604 | 3,851 | 19 | 6,140 | 14,278 |
| fixed | 65536 | 393,999 | 35.9% | 144,475 | 141,190 | 2,507 | 11 | 17,170 | 45,202 |

Complete durable store, bips (694,425 source bytes, 32 revisions):

| Mode | Frame size | Durable bytes | Reduction vs raw | Source bytes | Frame payload | Mapping | Frames | Mean bytes read/evidence | Mean decompressed/evidence |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| raw | — | 1,139,736 | 0.0% | 695,577 | 695,577 | 0 | 0 | 24,288 | 0 |
| whole | — | 716,114 | 37.2% | 269,925 | 260,399 | 7,287 | 32 | 9,084 | 24,288 |
| cdc | 4096 | **567,472** | **50.2%** | 121,285 | 101,157 | 16,671 | 50 | 2,564 | 6,022 |
| fixed | 512 | 978,601 | 14.1% | 532,413 | 351,531 | 105,263 | 1,096 | 323 | 510 |
| fixed | 1024 | 849,237 | 25.5% | 403,048 | 308,113 | 56,363 | 559 | 561 | 1,015 |
| fixed | 4096 | 739,199 | 35.1% | 293,010 | 262,679 | 19,083 | 163 | 1,756 | 3,905 |
| fixed | 16384 | 722,340 | 36.6% | 276,150 | 262,324 | 9,655 | 60 | 5,659 | 14,321 |
| fixed | 65536 | 716,115 | 37.2% | 269,925 | 260,399 | 7,287 | 32 | 9,084 | 24,288 |

The "Source bytes" column is the raw append-only record total (payload plus 1-byte tag, 32-byte\ndigest and varint length per record); unique payload bytes are 365,368 for real_git and 694,425 for\nbips.  Durable bytes include the manifest, mapping digests, frame/index records and vocabulary\nsnapshots, not just the columns shown.\n\nThe target of at least 30% complete durable-byte reduction is met by every compressed mode on
real_git and by CDC/fixed-4K/16K/64K/whole on bips (512/1K frames miss the 30% bips target).  Small fixed frames minimize bytes read per
evidence request but pay large mapping costs; CDC is the best all-round storage choice and was
selected before the full-system runs (protocol amendment 1).  The earlier 274,960-byte projection
is superseded by these actual stores.

## 3. P2 feature-equivalent baselines

`benchmarks/integrated/equiv_arms.py` gives every arm the same CDC-4096 `SourceArchive` and a
persisted span mapping.  FTS5 uses the native extension's `xInstCount` for counts and `xInst`
offsets (`phrase_offsets`) over corpus-tokenized text, with `unicode61 remove_diacritics 0` so
accented and unaccented tokens remain distinct.  The gap arm uses the R300 cursor plus the same
persisted spans.  Every arm provides counts, match starts and original byte spans.  Validation now
compares each returned span set to the oracle's exact `(start, end)` set, not merely re-tokenized
text.  Historical queries and receipts remain CDG-only capabilities and are reported as unmatched.

Validation (`equiv-real.json` / `equiv-bips.json`): 59 / 60 queries, 727 / 884 unique
occurrences per arm (2,181 / 2,652 match checks across the three arms).  Every arm's counts equal
the independent oracle, every match span re-tokenizes to the query tokens, and all three arms agree
on the exact match sets.  Zero validation failures.

Nine paired blocks, median per-query milliseconds (warm, fixed warm-up, randomized arm/query order):

| Family | Arm | Count p50 | Match p50 | Evidence p50 | Durable bytes |
|---|---|---:|---:|---:|---:|
| real_git | CDG | 0.0239 | 0.0253 | 0.0277 | **334,720** |
| real_git | FTS5 | 0.0200 | 0.0217 | 0.0288 | 453,875 |
| real_git | gap | **0.0162** | **0.0164** | **0.0286** | 393,561 |
| bips | CDG | **0.0236** | **0.0231** | 0.0242 | **567,472** |
| bips | FTS5 | 0.0261 | 0.0297 | **0.0237** | 719,337 |
| bips | gap | 0.0422 | 0.0372 | 0.0228 | 662,399 |

Storage components (same CDC-4096 source store):
- real_git: CDG frames 225,330 + sources 85,199 + vocabulary snapshots 18,589 + manifest 5,602;
  FTS 208,896 + spans 159,744 + sources 85,235; gap 146,523 + spans 159,744 + sources 85,235 +
  manifest 2,059.
- bips: CDG frames 416,728 + sources 121,285 + vocabulary snapshots 15,980 + manifest 13,479;
  FTS 307,200 + spans 290,816 + sources 121,321; gap 244,941 + spans 290,816 + sources 121,321 +
  manifest 5,321.

Findings:
- On real_git the gap cursor is fastest (CDG/gap count ratio 1.48x slower for CDG), FTS5 is
  second, CDG is smallest by 15.0% versus gap and 26.3% versus FTS5.
- On bips CDG is fastest: 1.79x over gap and 1.11x over FTS5 for counts; 1.61x/1.29x for matches.
  CDG is 14.3% smaller than gap and 21.1% smaller than FTS5.
- The P4 table uses positional/additive/compact/adaptive from the paired `shared.json` blocks;
  its gap point is from the separate equivalent-arm run and is labeled as context.
- No single baseline wins both families, and no arm wins speed and 20% storage against the same
  strongest baseline simultaneously.  This is a corpus-dependent Pareto result.
- Evidence-span reads are nearly equal because all arms use the same compressed store; CDG does
  not get a stronger archive than FTS5 or gap.

## 4. P3 compact shared representation

The anchor-posting candidate generator (`SharedIndex.count_anchor`/`match_starts`) partitions
valid starts into fully copied windows (endpoint rows) and non-copied candidates (local postings
plus translated reference occurrences), verifies the complete phrase, and proves completeness
because every non-copied match has an anchor occurrence at the chosen offset.  The adversarial
all-frequent-token case is tested and exact, though it offers no candidate reduction.

The compact engine mode persists only the reference frame and each non-reference revision's
alignment/local postings; it has no non-reference frame.  Counts, matches, spans, history,
incremental commits, reopening and receipts all work.  Spans are reconstructed from the revision's
own verified source bytes: the first implementation mapped copied tokens to reference spans and a
regression with shifted bytes caught the error.  Token equality never implies byte equality.

| Family | Configuration | Durable bytes | Reduction vs positional | Count p50 | Match p50 | Count slowdown | Build ms | Reopen ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| real_git | positional + CDC | 334,720 | 0% | 0.0257 | 0.0250 | 1.00x | 336 | 6.32 |
| real_git | additive shared + CDC | 349,530 | -4.4% | 0.0257 | 0.0256 | 1.00x | 545 | 4.67 |
| real_git | **compact shared + CDC** | **162,289** | **51.5%** | 0.0632 | 0.0476 | 2.46x | 503 | 5.99 |
| real_git | adaptive (threshold 0.10) | 177,085 | 47.1% | 0.0512 | 0.0393 | 1.99x | 705 | 4.42 |
| bips | positional + CDC | 567,472 | 0% | 0.0229 | 0.0222 | 1.00x | 814 | 3.73 |
| bips | additive shared + CDC | 572,688 | -0.9% | 0.0225 | 0.0219 | 0.98x | 1,499 | 4.11 |
| bips | **compact shared + CDC** | **208,982** | **63.2%** | 0.1016 | 0.0619 | 4.45x | 1,402 | 9.76 |
| bips | adaptive (threshold 0.10) | 208,981 | 63.2% | 0.1006 | 0.0620 | 4.40x | 1,106 | 4.05 |

The previous compact-arm slowdown was 35-50x.  Additive shared counting is now roughly at positional
speed; compact is 2.5-4.5x slower while removing 52-63% of complete durable bytes.  The adaptive
rule keeps that storage reduction with a 1.99x count slowdown on real_git (5 of 11 revisions compact,
6 full frames), but on bips it selects the same split as full compact and gains nothing.  This is a
real latency/storage Pareto improvement, not a free speedup.  Raw artifact: `shared.json`.

## 5. P4 representation choice

Pareto points (median count ms, durable bytes; lower is better).  Positional/additive/compact/
adaptive come from one paired block design (`shared.json`); gap is from the separate equivalent-arm
run and is shown for context, not as a paired comparison:

- real_git (paired shared run): positional (0.0257, 334,720), adaptive (0.0512, 177,085), compact
  (0.0632, 162,289), additive (0.0257, 349,530).  Adaptive lies between positional and compact:
  no constant representation dominates it.  Gap (0.0162, 393,561) is faster but larger (separate run).
- bips: adaptive and compact both select 28 compact + 4 full records and produce the same
  ~209 KB store and ~0.10 ms count; adaptive offers no benefit there.  Positional (0.0229,
  567,472) is faster and FTS5/gap are dominated on storage but not latency.

The deterministic rule is: compact a non-reference revision when its token count is at least 32
and its local-token fraction is at most 0.10; otherwise retain a full frame.  The local fraction
is computed from the alignment already required for shared mode; feature extraction is therefore
charged in build time, and the manifest records the threshold.  This is a measured mixed
representation, not a per-query oracle.  It improves the real_git frontier but is a negative result
on bips.

No scalar byte/nanosecond cost was invented.  A learned selector was not justified: the fixed
local-fraction rule already lands on the real_git frontier, while bips shows no adaptive gain.
The gap cursor is useful only where its count-latency advantage survives (real_git).  P4 remains a
simple deterministic rule plus a measured frontier, not workload-weighted optimization; update and
peak-RSS costs are not in the objective because they were not measured per representation.

## 6. Verification actually executed

- `157 tests, OK` under Python 3.12 with zstandard 0.25.0 and the native FTS5 extension.  The
  system interpreter without those optional builds reports `OK (skipped=16)`; no test fails there.
- 100,000 randomized differential comparisons: 35,000 kernels, 45,000 temporal, 9,000 positional
  engines, 6,000 additive shared, 3,000 compact, 1,000 CDC-compressed-source, 1,000 adaptive;
  **0 mismatches**, all negative controls detected, 10.9 s.  Report `randomized-100k.json`.
- Nine-block equivalent-arm runs: 0 validation failures; 727 and 884 unique verified spans per arm.
- Source-storage grid: exact reconstruction and span checks for every run.
- CLI demo and compact compressed CLI build/query smoke passed.

## 7. Reproduced previous results

- Previous 115 tests remain in the suite and pass; the suite now has 157.
- Previous 100,000-comparison protocol still reaches zero mismatches and now covers compact,
  CDC-compressed-source and adaptive engines.
- Uncompressed positional durable bytes are 614,562 versus the prior 614,167; bips 1,139,736
  versus 1,138,888.  The difference is added manifest accounting (immutable vocabulary snapshot
  plus the nullable per-source mapping digest field), not a changed index result.
- Prior FTS5/gap counts are reproduced exactly by the new equivalent arms.

## 8. CI

The CDG-FB-001 workflow was inspected.  Its native FTS5 build lacked an include path and therefore
could not be relied on; it now downloads SQLite amalgamation 3.45.1, verifies SHA-256
`5592243caf28b2cdef41e6ab58d25d653dfc53deded8450eb66072c929f030c4`, compiles with `-I`, and adds
the compressed-store, equivalent-arm and compact-shared tracks.  The workflow remains read-only,
action-pinned, bounded to 30 minutes and three runners.  **It was not executed**: no authenticated
GitHub CLI or workflow dispatch is available in this environment.  CI is not reported as passing.

## 9. Negative findings and limitations

- CDG is slower than the gap cursor on real_git (0.68x) and not faster than FTS5 there; the
  full-system 1.25x speed target fails on that family.
- On bips CDG is 1.79x faster than gap but only 14.3% smaller; against FTS5 it is 21.1% smaller
  but only 1.11x faster.  The 1.25x speed and 20% storage targets are not met against one baseline.
- Small fixed frames minimize bytes read but have the worst complete storage because of mapping
  overhead.
- Compact counts are 2.46x (real_git) and 4.45x (bips) slower than positional; only storage
  improves.  Adaptive is 1.99x on real_git and 4.40x on bips.
- Evidence-span latency is dominated by the shared compressed store and shows no CDG advantage.
- FTS5's `unicode61` tokenizer is configured to preserve diacritics but is still not a general
  NFKC + casefold tokenizer; the equivalence claim covers the validated corpus vocabulary, not
  arbitrary Unicode text.
- No independent confirmation cohort was frozen; real_git and bips are exposed development data.
- No page-cache-cold, power-loss, multi-machine or hosted-CI measurement exists.
- P4 is a deterministic per-revision rule plus a measured Pareto analysis, not a learned or
  workload-weighted selector; update and RSS costs are not in the objective.
- The compact format is new and versioned; old stores are never silently reinterpreted.

## 10. Exact next engineering action

Profile compact count on bips at the anchor-selection and per-token verification level, then add a
bounded local-posting skip structure for high-frequency anchor tokens; if that does not bring
compact within 2x of positional, keep compact as the storage-oriented mode and stop optimizing it.
After that, obtain a genuinely independent, prospectively frozen corpus and run the same three-arm
protocol without changing it.
