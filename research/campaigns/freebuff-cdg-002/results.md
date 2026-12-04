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
  frame lengths must agree on open.
- `whole`: one Zstandard frame per source; a span read decompresses the whole source.
- `fixed`: independently compressed fixed-size frames (512 B through 64 KiB grid).
- `cdc`: gear-hash content-defined frames, average 4096, min 1024, max 16384, deduplicated by raw
  frame digest across revisions.
- `source_bytes()` verifies the whole-source digest.  `source_span()` verifies only the frames it
  touches and explicitly does not claim whole-source authentication.

Complete durable store, real_git (365,368 source bytes, 11 revisions):

| Mode | Frame size | Durable bytes | Reduction vs raw | Source bytes | Frame payload | Mapping | Frames | Mean bytes read/evidence | Mean decompressed/evidence |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| raw | — | 614,262 | 0.0% | 365,767 | 365,767 | 0 | 0 | 45,202 | 0 |
| whole | — | 393,016 | 36.0% | 144,475 | 141,968 | 2,507 | 11 | 17,170 | 45,202 |
| cdc | 4096 | 333,738 | 45.7% | 85,199 | 76,643 | 8,556 | 34 | 2,633 | 5,687 |
| fixed | 512 | 373,643 | 39.2% | 125,103 | 71,003 | 54,100 | 170 | 348 | 509 |
| fixed | 1024 | 338,198 | 44.9% | 89,657 | 61,268 | 28,389 | 90 | 627 | 1,016 |
| fixed | 4096 | **317,560** | **48.3%** | 69,019 | 60,307 | 8,712 | 34 | 1,958 | 3,873 |
| fixed | 16384 | 338,323 | 44.9% | 89,781 | 85,930 | 3,851 | 19 | 6,140 | 14,278 |
| fixed | 65536 | 393,017 | 36.0% | 144,475 | 141,968 | 2,507 | 11 | 17,170 | 45,202 |

Complete durable store, bips (694,425 source bytes, 32 revisions):

| Mode | Frame size | Durable bytes | Reduction vs raw | Source bytes | Frame payload | Mapping | Frames | Mean bytes read/evidence | Mean decompressed/evidence |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| raw | — | 1,138,911 | 0.0% | 695,577 | 695,577 | 0 | 0 | 24,288 | 0 |
| whole | — | 713,305 | 37.4% | 269,925 | 262,638 | 7,287 | 32 | 9,084 | 24,288 |
| cdc | 4096 | **564,663** | **50.4%** | 121,285 | 104,614 | 16,671 | 50 | 2,564 | 6,022 |
| fixed | 512 | 975,792 | 14.3% | 532,413 | 427,150 | 105,263 | 1,096 | 323 | 510 |
| fixed | 1024 | 846,428 | 25.7% | 403,048 | 346,685 | 56,363 | 559 | 561 | 1,015 |
| fixed | 4096 | 736,390 | 35.3% | 293,010 | 273,927 | 19,083 | 163 | 1,756 | 3,905 |
| fixed | 16384 | 719,531 | 36.8% | 276,150 | 266,495 | 9,655 | 60 | 5,659 | 14,321 |
| fixed | 65536 | 713,306 | 37.4% | 269,925 | 262,638 | 7,287 | 32 | 9,084 | 24,288 |

The target of at least 30% complete durable-byte reduction is met by every compressed mode on
real_git and by CDC/fixed-4K/16K/64K/whole on bips.  Small fixed frames minimize bytes read per
evidence request but pay large mapping costs; CDC is the best all-round storage choice and was
selected before the full-system runs (protocol amendment 1).  The earlier 274,960-byte projection
is superseded by these actual stores.

## 3. P2 feature-equivalent baselines

`benchmarks/integrated/equiv_arms.py` gives every arm the same CDC-4096 `SourceArchive` and a
persisted span mapping.  FTS5 uses the native extension's `xInstCount` for counts and `xInst`
offsets (`phrase_offsets`) over corpus-tokenized text.  The gap arm uses the R300 cursor plus the
same persisted spans.  Every arm provides counts, match starts and original byte spans.  Historical
queries and receipts remain CDG-only capabilities and are reported as unmatched.

Validation (`equiv-real.json` / `equiv-bips.json`): 59 / 60 queries, 727 / 884 unique
occurrences per arm (2,181 / 2,652 match checks across the three arms).  Every arm's counts equal
the independent oracle, every match span re-tokenizes to the query tokens, and all three arms agree
on the exact match sets.  Zero validation failures.

Nine paired blocks, median per-query milliseconds (warm, fixed warm-up, randomized arm/query order):

| Family | Arm | Count p50 | Match p50 | Evidence p50 | Durable bytes |
|---|---|---:|---:|---:|---:|
| real_git | CDG | 0.0187 | 0.0192 | 0.0206 | **333,738** |
| real_git | FTS5 | **0.0145** | 0.0170 | **0.0200** | 453,875 |
| real_git | gap | **0.0120** | **0.0135** | **0.0199** | 393,561 |
| bips | CDG | **0.0220** | **0.0219** | 0.0226 | **564,663** |
| bips | FTS5 | 0.0239 | 0.0280 | **0.0219** | 719,337 |
| bips | gap | 0.0365 | 0.0337 | **0.0199** | 662,399 |

Storage components (same CDC-4096 source store):
- real_git: CDG frames 225,330 + sources 85,199 + vocabulary 18,589 + manifest/receipts/lock 4,620;
  FTS 208,896 + spans 159,744 + sources 85,235; gap 146,523 + spans 159,744 + sources 85,235 +
  manifest 2,059.
- bips: CDG frames 416,728 + sources 121,285 + vocabulary snapshots 15,980 + manifest 10,670;
  FTS 307,200 + spans 290,816 + sources 121,321; gap 244,941 + spans 290,816 + sources 121,321 +
  manifest 5,321.

Findings:
- On real_git the gap cursor is fastest (CDG/gap count ratio 0.641), FTS5 is second, CDG is
  smallest by 15.2% versus gap and 26.5% versus FTS5.
- On bips CDG is fastest: 1.66x over gap and 1.09x over FTS5 for counts; 1.54x/1.28x for matches.
  CDG is 14.8% smaller than gap and 21.5% smaller than FTS5.
- The P4 Pareto table below combines latency from `equiv-*.json` (positional CDG) and
  `shared.json` (compact); those are separate runs and are not a paired comparison.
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
| real_git | positional + CDC | 333,738 | 0% | 0.0175 | 0.0182 | 1.00x | 291 | 3.52 |
| real_git | additive shared + CDC | 348,548 | -4.4% | 0.0179 | 0.0183 | 1.02x | 452 | 3.68 |
| real_git | **compact shared + CDC** | **161,307** | **51.7%** | 0.0439 | 0.0342 | 2.51x | 379 | 3.65 |
| bips | positional + CDC | 564,663 | 0% | 0.0200 | 0.0200 | 1.00x | 559 | 5.14 |
| bips | additive shared + CDC | 569,879 | -0.9% | 0.0188 | 0.0188 | 0.94x | 1,094 | 4.61 |
| bips | **compact shared + CDC** | **206,173** | **63.5%** | 0.0881 | 0.0538 | 4.40x | 1,005 | 3.44 |

The previous compact-arm slowdown was 35-50x.  Additive shared counting is now roughly at positional
speed; compact is 2.5-4.4x slower while removing 52-64% of complete durable bytes.  This is a real
latency/storage Pareto improvement, not a free speedup.  Raw artifact: `shared.json`.

## 5. P4 representation choice

Exploratory Pareto points (median count ms, durable bytes; lower is better).  These come from
separate runs (`shared.json` and `equiv-*.json`) and are not a paired comparison:

- real_git: gap (0.0139, 393,561), CDG positional (0.0175, 333,738), CDG compact (0.0439, 161,307).
  FTS5 (0.0153, 453,875) and additive shared (0.0179, 348,548) are dominated.
- bips: CDG positional (0.0200, 564,663), CDG compact (0.0881, 206,173).  FTS5 and gap are
  dominated by CDG positional on both axes.

No scalar cost was invented.  The defensible deterministic rule is workload-conditional:
retention-heavy, read-light corpora select compact; latency-heavy corpora select positional;
the gap cursor is useful only where its count latency advantage survives (real_git).  A learned or
per-revision selector was not justified by these measurements and was not built.

## 6. Verification actually executed

- `154 tests, OK` under Python 3.12 with zstandard 0.25.0 (`OK (skipped=1)`; the skip is the
  optional zstd-mode test marker in environments without the package; the system interpreter run
  skips the compression tests).
- 100,000 randomized differential comparisons: 35,000 kernels, 45,000 temporal, 10,000 positional
  engines, 6,666 additive shared, 3,334 compact; **0 mismatches**, all negative controls detected,
  11.0 s.  Report `randomized-100k.json`.
- Nine-block equivalent-arm runs: 0 validation failures; 727 and 884 unique verified spans per arm.
- Source-storage grid: exact reconstruction and span checks for every run.
- CLI demo and compact compressed CLI build/query smoke passed.

## 7. Reproduced previous results

- Previous 115 tests remain in the suite and pass; the suite now has 154.
- Previous 100,000-comparison protocol still reaches zero mismatches and now also covers compact.
- Uncompressed positional durable bytes are 614,262 versus the prior 614,167 (95 bytes of
  immutable vocabulary-snapshot accounting); bips 1,138,911 versus 1,138,888.  The difference is
  accounting, not a changed result.
- Prior FTS5/gap counts are reproduced exactly by the new equivalent arms.

## 8. CI

The CDG-FB-001 workflow was inspected.  Its native FTS5 build lacked an include path and therefore
could not be relied on; it now downloads SQLite amalgamation 3.45.1, verifies SHA-256
`5592243caf28b2cdef41e6ab58d25d653dfc53deded8450eb66072c929f030c4`, compiles with `-I`, and adds
the compressed-store, equivalent-arm and compact-shared tracks.  The workflow remains read-only,
action-pinned, bounded to 30 minutes and three runners.  **It was not executed**: no authenticated
GitHub CLI or workflow dispatch is available in this environment.  CI is not reported as passing.

## 9. Negative findings and limitations

- CDG is slower than the gap cursor on real_git (0.64x) and not faster than FTS5 there; the
  full-system 1.25x speed target fails on that family.
- On bips CDG is 1.66x faster than gap but only 14.8% smaller; against FTS5 it is 21.5% smaller but
  only 1.09x faster.  The 1.25x speed and 20% storage targets are not met against one baseline.
- Small fixed frames minimize bytes read but have the worst complete storage because of mapping
  overhead.
- Compact counts are 2.5-4.4x slower than positional; only storage improves.
- Evidence-span latency is dominated by the shared compressed store and shows no CDG advantage.
- No independent confirmation cohort was frozen; real_git and bips are exposed development data.
- No page-cache-cold, power-loss, multi-machine or hosted-CI measurement exists.
- No per-revision selector was implemented; P4 is a measured Pareto analysis.
- The compact format is new and versioned; old stores are never silently reinterpreted.

## 10. Exact next engineering action

Profile compact count on bips at the anchor-selection and per-token verification level, then add a
bounded local-posting skip structure for high-frequency anchor tokens; if that does not bring
compact within 2x of positional, keep compact as the storage-oriented mode and stop optimizing it.
After that, obtain a genuinely independent, prospectively frozen corpus and run the same three-arm
protocol without changing it.
