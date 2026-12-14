# CDG-COLD-001 — independent merge review of PR #173

Status: **review complete for `7261568`: ACCEPT WITH CHANGES, clearance not
granted. Re-check of `4901dd7` in §11: ACCEPT, clearance granted.**

- Repository: `Satwik-P28/cdg-evidence-retrieval`
- PR: #173, "CDG-COLD-001: flag-gated partial frame reads (draft, do not merge)"
- Base: `main` at `000b276847fecc9d7f82fe0c10f170e776eee028`
- Head: `7261568708b62fc95d4af1601c1e9526898e5d59`
- Head branch: `research/cdg-cold-001-partial-read`
- Review branch: `review/cdg-cold-001`, cut from the base `000b276`

Mode: read-only. I did not edit the PR branch, did not merge, and did not push to
`main`. The head was checked out in a detached worktree; every mutation test ran
on a throw-away copy.

## 0. Premises I had to correct first

Three facts in the brief do not match the repository. They do not change the
review, but they matter before anyone merges.

1. **The head branch is not `research/cdg-partial-read`.** The PR API reports
   `head.ref = research/cdg-cold-001-partial-read` and
   `head.sha = 7261568708b62fc95d4af1601c1e9526898e5d59`. `git ls-remote origin
   refs/heads/research/cdg-partial-read` returns nothing, and `git fetch origin
   research/cdg-partial-read` fails with "couldn't find remote ref". The head is
   reachable as `refs/pull/173/head`; that ref resolves to the same sha.
2. **The head commit touches five files, not two.** `git show --stat 7261568` is:
   `cdg/engine.py`, `research/cdg-cold-001-partial-read.md`,
   `research/cdg-cold-001/paired.py`,
   `research/cdg-cold-001/results/paired.json`, and
   `tests/integrated/test_partial_frame.py` (+432 / −69).
3. **The PR is much larger than the head commit.** Five commits, 30 files,
   +8,070 / −2 against `main`. The head adds `publish_sidecars()`,
   `prune_sidecars()` and the digest-timing measurement on top of four earlier
   commits.

The PR is open, draft, `mergeable: true`, `mergeable_state: unstable` (this
review does not rely on that state).

## 1. Verdict summary

| # | Question | Mark |
|---|---|---|
| 1 | Code does what the record says (fallback, binding, verification) | **PARTIAL** |
| 2 | Can an unnamed side-car be used? | **PASS** |
| 3 | Are the orphans real, and does prune behave? | **PASS** |
| 4 | Are the timing numbers and their explanation honest? | **PARTIAL** |
| 5 | Tests: 31 pass, 208/2 environmental, four properties protected | **PASS** |
| 6 | Defects the record does not name | **Four found, none corrupts data** |

## 2. Question 1 — does the code do what the record says?

### 2.1 The fallback path — as specified for the four stated cases

`_count_positional` (`cdg/engine.py:1474`) calls `_partial_postings` when
`frame_read="block"`. `_partial_postings` returns `None` only in four cases
(`cdg/engine.py:1607`, `_frame_index`):

1. the manifest has no entry for the frame digest;
2. the entry's `block_records` differs from the engine's `frame_block_records`;
3. the file is missing (`FileNotFoundError`);
4. the file length or SHA-256 differs from the manifest entry.

`None` increments `partial_full_read_fallbacks` and falls through to `_frame()`,
which reads and whole-frame-verifies. Nothing is rebuilt on a read; `_frame_index`
has no write path. The read-only test also asserts that a deleted side-car stays
absent after the query.

I probed each of the four cases on a throw-away store:

| probe | observed |
|---|---|
| manifest `sha256` changed to `000…` | fallback 1, full read, correct count |
| manifest `bytes` changed to 1 | fallback 1, full read, correct count |
| manifest `block_records` changed | fallback 1, full read, correct count |
| manifest `format` changed | store refuses to open: `CorruptionError: manifest frame index format is unsupported` |
| side-car deleted | fallback, full read, file not rebuilt |
| side-car replaced with a valid side-car of another frame | fallback 1, 0 index bytes read, correct count |

The format case is a store-level rejection, not a fallback. That is stricter than
the record but not a data problem.

### 2.2 The manifest binding checks — present and in the right order

`_frame_index` (`cdg/engine.py:1607`) checks, before any frame byte is served:

1. the digest has an entry in `_frame_indexes` (from `manifest.json`);
2. `entry["block_records"] == self._frame_block_records`;
3. `len(data) == entry["bytes"]`;
4. `sha256(data) == entry["sha256"]`.

Then `FrameBlockIndex(path, frame_digest=digest)` compares the side-car's own
identity field with `record["frame_sha256"]`, and rejects a mismatch with "belongs
to another frame". The loader validates the entry's field types at open
(`cdg/engine.py:505–526`). The header digest covers magic, identity and the ten
header fields; the region digest covers `identity ‖ block ‖ offset ‖ span ‖
first token id ‖ region bytes` (`cdg/partial_frame.py:180`).

All four are tested and pass. I also confirmed the block sizes are unsigned 32-bit
in the fixed layout, so the docstring's 112-byte header / 44-byte entry arithmetic
is correct.

### 2.3 Does the partial path verify less than it claims?

No, on the claim it actually makes. Every fetched region is verified against a
digest bound to the committed identity. The frame header is read and cross-checked
against the index (`n_tokens`, `n_distinct`, block size, postings start). The
binary search over entries is treated as a hint; a miss walks forward and raises
after `MAX_BLOCK_ATTEMPTS = 3` (`cdg/partial_frame.py:82`, `:532`). The read-set
test compares the exact fetched ranges against an independent walk of the frame
layout and never touches a span byte.

I tried to construct a case where served bytes are not authenticated:

- a foreign side-car at a named path fails the manifest digest (probe above);
- a foreign frame at a committed path fails the header count check or the region
  digest, because the identity in the digest does not match;
- a byte-identical first block in two frames is still rejected, because the
  region digest includes the identity (covered by `test_transplanted_index_is_
  rejected_even_with_identical_block_bytes`).

The documented limit — the rest of the frame is not verified — is true and is
stated as a contract, not hidden.

### 2.4 Where Q1 is PARTIAL

Two in-process cases break the sentence "anything else falls back to the full read
and verifies the whole frame". Both fail closed; neither returns a wrong answer.

- **Malformed but manifest-named side-car.** If the manifest names a file whose
  SHA-256, byte count and block size all match the entry but whose content is not
  a valid index, `FrameBlockIndex` raises from inside `_frame_index`. The query
  raises `CorruptionError: frame index: bad magic or truncated header` instead of
  falling back. I built this by writing junk, setting the manifest entry to the
  junk's digest and length, and opening a reader: the flagged reader raised, while
  the same store's full read answered `2` correctly. A side-car with mode `000`
  raises `PermissionError` in the same place.
- **Stale index cache across a block-size change.** On a live engine with B=8, I
  ran `publish_sidecars(block_records=16)`. The manifest then named only 16-record
  side-cars and the engine's own B was restored to 8, but the next query used the
  cached 8-record indexes: 0 fallbacks, 0 index bytes read, correct answer. A
  fresh B=8 reader in the same store fell back twice, as it should. The cached
  object is still bound to the immutable frame, so no bad data is served; the
  block-size binding is simply not re-checked.

## 3. Question 2 — can an unnamed side-car be used?

**PASS.** I could not construct it.

- Entries are looked up only by `record["frame_sha256"]` in `_frame_indexes`, which
  is built only from `manifest["frame_indexes"]` at open.
- The path is deterministic: `frame_index/<digest[:2]>/<digest>.pbi`. A file at any
  other path is never opened.
- `_frame_index_cache` is populated only through `_frame_index`, i.e. only after
  the four checks.

Constructed cases:

1. Store built **without** the flag (manifest has no `frame_indexes`), then a
   perfectly valid side-car placed at frame B's path: two queries, **two
   fallbacks, 0 index bytes read**. Not used.
2. Flagged store, B's named file replaced by A's valid side-car: **fallback 1,
   0 index bytes read**, answer equal to the full path.
3. Sequence of 0, 63 and 64-character digests in the manifest: only 64-character
   digests are accepted; bad lengths raise at open.

Caveat: the stale-cache case in §2.4 uses a cached index whose file was replaced
with another block size. The file is still the one the manifest named at the time
it was verified, so this is not an unnamed side-car, but it is the one place where
a live engine does not repeat the block-size check.

## 4. Question 3 — are the orphans real, and does prune behave?

**PASS.** All of it reproduced.

### 4.1 Forced commit failure with a temporary file present

Store with the flag at B=8, two frames. I added a revision, created a real
`<digest>.pbi.tmp` next to a named side-car (as a crash during the atomic write
would), then patched `_write_manifest` to raise `OSError("disk full")` and
committed.

Observed:

- commit failed with the forced error;
- the new frame's `.pbi` **exists** and the `.pbi.tmp` **exists**;
- the new digest is **not** in `manifest.json` (rollback removed the entry);
- every named side-car still exists;
- `prune_sidecars()` returned **2**, removed both files, kept every named file,
  and left `manifest.json` byte-identical.

This matches the record and `test_a_failed_commit_leaves_an_orphan_that_prune_
removes`.

### 4.2 Cannot delete a named side-car by pattern

`prune_sidecars` (`cdg/engine.py:1577`) builds
`wanted = {Path(digest[:2]) / f"{digest}.pbi"}` and skips a file only when its
`relative_to(frame_index)` is **exactly** in that set. There is no glob or prefix
match, so a name that starts with a named digest is not protected and not matched.

Probe with one named digest `d0`:

| file | result |
|---|---|
| `frame_index/<shard>/<d0>.pbi` (named) | kept |
| `frame_index/<shard>/<d0>.pbi.tmp` | removed |
| `frame_index/<shard>/<d0>.pbi.bak` | removed |
| `frame_index/zz/<d0>.pbi` (wrong shard) | removed |
| `frame_index/<d0>.pbi` (no shard) | removed |

`removed = 4`, every named file kept. The pattern is exact, not a prefix, so it
cannot take a named file by accident.

Mutation check: removing the `relative_to(...) in wanted` guard kills
`test_prune_sidecars_removes_unreferenced_and_temporary_files`, as it should.

One design note: prune deletes **every** file under `frame_index` that is not
named, including a `.bak` a person might leave there. That is documented ("walks
`frame_index/` and deletes every file that is not …"), so it is a stated
behaviour, not a defect.

## 5. Question 4 — are the timing numbers honest?

**PARTIAL.** The ratios reproduce. The explanation for the ratio movement does
not.

### 5.1 My re-run

I ran `research/cdg-cold-001/paired.py` unmodified on this VM (Python 3.12.3,
`zstandard 0.25.0` in a throw-away venv), seed 20261214, 4,000 resamples:

| comparison | record | my run |
|---|---|---|
| cold frame, median ratio [95% CI] | 0.06543 [0.05941, 0.07376] | **0.06440 [0.05725, 0.06990]** |
| cold frame, pairs | 240, survivor faster 240/240 | 240, survivor faster **240/240** |
| cold frame means | 16,120.9 / 1,053.7 µs | 11,485.0 / 720.4 µs |
| cold query, median ratio [95% CI] | 0.04973 [0.04114, 0.06136] | **0.05209 [0.04529, 0.06084]** |
| cold query, pairs | 61, survivor faster 61/61 | 61, survivor faster **61/61** |
| cold query means | 72,036.1 / 3,834.7 µs | 45,896.0 / 2,598.0 µs |

The intervals overlap. The paired win is real on this machine. The absolute times
differ by 30–50% from the record, which is the machine offset the record already
warns about.

### 5.2 The digest check is inside the timed read — true

`paired.py` clears `block._clear_frame_index_cache()` and
`block._clear_partial_cache()` before each timed survivor call. `_partial_postings`
then calls `_frame_index`, which reads the side-car file and hashes it before use.
So the check is inside the timed block. This part of the record is correct.

### 5.3 But the two "authentication" measurements do not measure the same thing

Record at the head:

- read + SHA-256 of one side-car: **12.32 µs**, 540 samples, 18 side-cars,
  41,132 B, **1.169%** of the survivor's mean frame read;
- "with the check and without it": **1,189.9 µs vs 1,082.1 µs**, ratio of the
  quoted **means = 1.0996**, but the quoted `paired_ratio_median` is **1.171**
  [1.128, 1.211].

The with/without delta is **107.8 µs**, which is **8.75×** the 12.32 µs read+hash.
My re-run repeats the pattern: read+hash **8.42 µs**; with/without
**703.9 / 645.2 µs**, delta **58.7 µs** (7.0×), ratio of means **1.091**, paired
median **1.099**.

The reason is in `paired.py:206–218`: the "without" arm keeps the index cache
populated, so it skips opening, reading, hashing, header-parsing and re-caching the
side-car. The pair therefore measures **reopening the index**, not the manifest
digest check alone. Presenting 1.171 as "the digest check" overstates that check by
about an order of magnitude. The record's own two numbers are in tension and the
tension is not explained.

### 5.4 The ratio did not move for the reason claimed

The record says: "The ratio rose from 0.0598 to 0.0654 between the two runs, which
is the size of this effect plus machine noise."

That cannot be right:

- `git diff d0af043 7261568 -- cdg/engine.py` shows that `_frame_index` — the
  function that reads and hashes the side-car — is **unchanged**. The digest check
  was already inside the timed read in the 0.0598 run. The last commit added
  `publish_sidecars`, `prune_sidecars` and the timing code, not the check.
- The survivor got **faster**: mean 1,215.03 µs at `d0af043` → 1,053.68 µs at
  `7261568`.
- The ratio of means barely moved: 1,215.03 / 18,523.83 = **0.06559** at
  `d0af043`; 1,053.68 / 16,120.87 = **0.06536** at the head.

So the median-of-pairs ratio moved while the ratio of means stayed flat and the
survivor improved. That is run-to-run distribution and machine noise, not a cost
added by the digest check. A 1.17% effect cannot explain a 9.4% movement in the
median ratio.

**Answer to the question:** the ratios themselves are honest and reproduce; the
sentence that attributes the movement to the digest check is not. The check is
inside the timed read, but it was inside the earlier run too, and the measured
movement is machine noise.

## 6. Question 5 — tests

### 6.1 The file

```
python3 -m unittest discover -s tests/integrated -p 'test_partial_frame.py'
Ran 31 tests in 95.118s
OK
```

31 tests, 31 pass, 0 fail, Python 3.12.3. **Confirmed.**

### 6.2 The wider suite

```
python3 -m unittest discover -s tests/integrated
Ran 208 tests in 263.034s
FAILED (failures=2, skipped=18)
```

The two failures are both in `test_baseline_contract.NativeFts5Contract`:

- `test_native_extension_counts_four_overlapping_instances`
- `test_unicode61_keeps_diacritics_distinct`

Both fail with: "native FTS5 baseline is required: set CDG_FTS_EXTENSION or
SQLITE3EXT_INCLUDE, or set CDG_ALLOW_MISSING_NATIVE=1 for a development-only
skip". I ran the same pattern on the **base** tree (`000b276`, no PR code) and got
the same result: 3 tests, the same 2 failures. They are environmental and
unrelated to this change. **Confirmed.**

Skip count note: my bare interpreter reports **18** skips, not the record's 1. The
difference is 17 `test_compressed_store` tests skipped for "zstandard optional
dependency is not installed", plus 1 `test_external_corpus` test skipped because
the bips clone is absent. The record's reproduction installs `zstandard`, so 1
skip is plausible in its own venv. Not a defect, but the record's "1 skipped"
should say "1 skipped in the reproduction venv" if it is meant as a general
number.

### 6.3 The four new tests, each with its property broken

The four tests added by the head commit are in `SidecarLifecycleTests`. I mutated
`cdg/engine.py` in a copy of the head and ran only the target test. Every mutation
was killed; the copy was restored and verified byte-identical.

| mutation | property broken | result |
|---|---|---|
| `publish_sidecars()` no longer calls `_write_manifest()` | publication is not durable | test fails (error) — killed |
| `publish_sidecars()` no longer drops entries of another block size | old binding survives the replace | test fails (`AssertionError: 0 != 2`) — killed |
| `prune_sidecars()` no longer keeps a manifest-named path | named files are deletable | test fails (`FileNotFoundError` on the `.pbi.tmp` after the named file and its shard are removed) — killed |
| commit rollback keeps `self._frame_indexes = indexes_before` removed | a failed commit leaves a referenced entry | test fails (`digest unexpectedly found in _frame_indexes`) — killed |

The four tests do protect the properties the record claims.

## 7. Question 6 — defects the record does not name

None of these returns a wrong count. They are correctness/robustness gaps in the
contract, in severity order.

**D1 — the fallback does not cover a manifest-named side-car that cannot be
opened.** `_frame_index` catches only `FileNotFoundError` and lets
`CorruptionError` from `FrameBlockIndex` and `OSError` (for example
`PermissionError`) escape. The brief's rule is "anything else falls back to the
full read"; a junk file whose SHA-256 and length match a hand-edited or corrupted
manifest entry, or a side-car with mode `000`, makes the query raise while the
full read would answer. Suggested fix: wrap the constructor in
`try/except (CorruptionError, OSError)` and return `None`. Add a test.

**D2 — the in-process index cache bypasses the block-size binding after
`publish_sidecars()`.** On a live B=8 engine, `publish_sidecars(block_records=16)`
leaves the manifest naming only 16-record files, but `_frame_index` returns the
cached 8-record index before it looks at the entry or the file. Answers stay
correct (the index is bound to the same immutable frame), but the invariant "the
used side-car's block size matches the manifest" is false until the cache is
cleared. Suggested fix: call `_clear_frame_index_cache()` and
`_clear_partial_cache()` after a successful `publish_sidecars()` and after the
commit-time publication. Add a test that reads, republishes at another block size,
and reads again on the same engine.

**D3 — `Engine` accepts a block size that `build_index` rejects.**
`Engine.__init__` checks only `frame_block_records >= 1` (`cdg/engine.py:247`),
while `build_index` requires `1 <= block_records <= 4096`
(`cdg/partial_frame.py:221`). `Engine(root, write=True, frame_read="block",
frame_block_records=5000)` constructs fine, then `commit_generation()` fails late
with `ValueError: block_records must be an int in [1, 4096]`, after the writer has
appended the generation (the rollback does restore state). Suggested fix: import
`MAX_BLOCK_RECORDS` and reject at construction, as `publish_sidecars` already
does.

**D4 — a manifest entry with an unsupported `format` makes the whole store
unopenable, in every mode.** The loader raises
`CorruptionError("manifest frame index format is unsupported")` instead of
ignoring the entry and letting full reads proceed. It cannot happen with a store
written by this version, but it turns a side-car metadata problem into denial of
the default path. Consider treating an unknown format as "no side-car", or state
that a mismatched format is a store-level error. (Record-level decision, not a
code must-fix.)

**Reporting, not code:** the §7 attribution in D1/§5.4, and the "1 skipped"
number in §13. Both are covered above.

## 8. What I could not check

- I did not run the 25.9 MB budget workload, the 36-frame scaling run, or the
  block-tuning workloads; they are expensive and the unit tests that cover the
  same properties pass.
- I did not reproduce the 12,012-pair long-document block tuning.
- I did not test concurrent writers or a real power-loss crash; only the forced
  `_write_manifest` failure, which is what the record claims.
- The absolute timings come from one VM and one run, like the record's.

## 9. Required changes before merge clearance

1. **Record §7:** remove the claim that the 0.0598 → 0.0654 movement is caused by
   the digest check. State that `_frame_index` was unchanged between the two runs,
   that the survivor's mean fell, and that the movement is run-to-run noise. When
   quoting the with/without pair, give the means (1,189.9 / 1,082.1 = 1.100) and
   say what the pair actually includes: reopening and parsing the side-car, not
   only the digest check. Keep 12.32 µs as the read+hash cost.
2. **D1:** fall back on a manifest-named side-car that cannot be opened
   (`CorruptionError`/`OSError`), with a test.
3. **D2:** clear the partial and index caches when the published block size
   changes, with a test.
4. **D3 (recommended):** validate `frame_block_records` against the format maximum
   at construction.

## 10. Verdict

**ACCEPT WITH CHANGES.**

The mechanism is sound. The full read is still the default and the flag is
opt-in. Publication is opt-in and `publish_sidecars()` is the explicit path. The
four binding checks are present and tested. No unnamed side-car can be used, and
no served byte is unauthenticated. The orphan story is real and prune is exact.
The paired speedup reproduces on this machine with the survivor faster in every
pair. The four new tests each fail when their property is broken.

**Merge clearance is not granted for head
`7261568708b62fc95d4af1601c1e9526898e5d59`.** Clearance can be granted on a new
head that contains changes 1–3 and either change 4 or an owner note waiving it.
Nothing in this review authorises a merge of the current head.

## 11. Re-check of `4901dd771d56813e376e591ae96380d226f28d33`

This section re-checks only the four changes §9 required, at the new head. The
§10 verdict stands for `7261568708b62fc95d4af1601c1e9526898e5d59`; §11.9 gives a
separate verdict for `4901dd7` alone.

### 11.1 Head verification

- `GET /repos/Satwik-P28/cdg-evidence-retrieval/pulls/173` returns
  `state=open`, `draft=true`,
  `head.ref=research/cdg-cold-001-partial-read`,
  `head.sha=4901dd771d56813e376e591ae96380d226f28d33`,
  `base.ref=main`, `base.sha=000b276847fecc9d7f82fe0c10f170e776eee028`,
  `commits=6`, `changed_files=30`, `mergeable=true`, `mergeable_state=unstable`.
- `git fetch origin pull/173/head:pr173-head2` resolves to the same sha.
- `git diff --stat 7261568..4901dd7`: 5 files, +207 / −18
  (`cdg/engine.py`, `research/cdg-cold-001-partial-read.md`,
  `research/cdg-cold-001/paired.py`, `results/paired.json`,
  `tests/integrated/test_partial_frame.py`).
- Read in a detached worktree at `4901dd7`. Mutation runs used a second,
  throw-away copy. I did not push to the PR branch.

### 11.2 The four required items

| # | §9 item | Mark |
|---|---|---|
| R1 | §7 attribution corrected, 12.32 µs kept, check still called inside the timed read | **PASS** |
| R2 | a manifest-named but unreadable or malformed side-car falls back | **PASS** |
| R3 | the index and postings caches are cleared when `publish_sidecars()` changes the block size | **PASS** |
| R4 | `frame_block_records` is validated against the format limits at construction | **PASS** |

### 11.3 R1 — is the §7 wording now accurate?

Yes for the substance. The causal claim is gone, and the replacement is supported
by evidence I could check:

- `git diff d0af043 7261568 -- cdg/partial_frame.py` is empty, and the bodies of
  `_frame_index` and `_count_positional` are byte-identical at the two commits
  (`git show d0af043:cdg/engine.py` against `7261568`). So the survivor and the
  timed block were the same code in both runs. §7's "the ratio did not move
  because of the digest check … it is run-to-run distribution and machine noise"
  is therefore correct, and stronger than the record states: identical code
  produced 0.0598 and 0.0654.
- The with/without pair is now described as what it measures. I confirmed the
  timed arms in `paired.py`: the first clears the index cache, the second leaves
  it cached, and both clear the postings cache, so the difference is the reopen
  and re-parse. "Take 12.32 µs as the digest check's own cost" is right;
  1189.89 / 1082.09 = 1.0996, delta 107.8 µs = 8.75 × 12.32 µs.
- The share, the means, the paired median and its interval all match
  `results/paired.json` (12.3189 µs, 0.011691, 1.17072 [1.12837, 1.21114]).
- My re-run numbers that §7 quotes are correct: 0.06440 [0.05725, 0.06990],
  0.05209 [0.04529, 0.06084], means 11,485.0 / 720.4 and 45,896.0 / 2,598.0,
  8.42 µs, 703.9 / 645.2 µs, ratio of means 1.091, paired median 1.099.

Two wording faults remain, both small:

1. **"30–50% lower"** overstates the low end. My absolute times are 28.8%
   (frame default) to 36.3% (query default) lower; the survivor means are 31.6%
   and 32.3% lower. "About 30% lower" is what the numbers say. My own §5.1 says
   the same, so this is my phrase, not the author's.
2. **Four last-digit slips in the §7 table against the record's own
   `results/paired.json`:** frame CI low 0.05942 (file 0.05941), frame CI high
   0.07375 (file 0.07376), query median 0.04974 (file 0.04973), query CI high
   0.06138 (file 0.06136). The table says these are "the numbers to quote", so
   they should match the file they come from.

### 11.4 R2 — can a named side-car that matches digest and size still not fall back?

The fix catches `OSError` on `read_bytes` and `(CorruptionError, OSError)` on
`FrameBlockIndex`, and treats both as "absent". I built the cases the brief
named. Every store had two frames with published side-cars at B=8; each probe
started from a fresh copy.

| probe | result | fell back? |
|---|---|---|
| directory where `<digest>.pbi` should be | count 3, correct | **yes** |
| file mode 000 (process is not root) | count 3, correct | **yes** |
| named path holds junk, entry digest and length updated to match | their test; passes, and fails when the `CorruptionError` catch is removed | **yes** |
| record count one too many, header digest recomputed, manifest updated | `CorruptionError: frame index: entry table exceeds the file`, then full read | **yes** |
| record count one short, header digest recomputed, manifest updated | **count 1 instead of 3, no error** | **no** |
| side-car built at B=4, manifest entry left at `block_records=8` | used, count 3, correct | **no** |
| frame postings byte flipped; side-car unchanged and still parses | `CorruptionError: frame block failed its region digest` | **no** |

The last three are not regressions of the requested fix, but they decide whether
the new docstring sentence is true. `_frame_index` now says a bad side-car "costs
speed, not an error". That holds for a file that cannot be read or does not
parse. It does not hold for:

- **a side-car that parses at open and fails a region check** — this raises from
  the query, as the record's new §15 says;
- **a self-consistent forgery** — dropping one block from the header, recomputing
  the header digest and updating the entry's `sha256`/`bytes` makes the query
  return 1 where the full read returns 3, with no error and no fallback. The
  region digests still pass: each block is genuine, one is simply not listed.
  This needs an edit to `manifest.json`, which is the store's trust root, so it
  is not a new attack surface — but the record should say so once, because its
  own junk test already edits the manifest to make a digest match, and a reader
  can otherwise take the side-car digest as the whole integrity story.

Minor, and also a wording matter: the block-size check in `_frame_index` compares
`entry["block_records"]`, not the file's header. A side-car built at B=4 with an
entry left at 8 is used. Answers stay correct because the header is self-describing
and every region is verified against the frame, but "it was built for this
engine's block size" is checked on a manifest field, not on the file.

Mark for R2: **PASS**. The fallback the brief asked for works, and each new test
is sensitive to it (11.7). The docstring sentence and the missing trust-root note
are corrections to words, listed in 11.8.

### 11.5 R3 — the cache path a live engine takes

Not just the publish call: I filled both caches on a live writer at B=8, then
republished at B=16 and followed the next query.

| step | observation |
|---|---|
| open at B=8, `publish_sidecars()`, count "alpha" | 3, index cache 2, postings cache 2, `partial_memory_used` 1,212 B |
| `publish_sidecars(block_records=16)` | `{frames: 2, published: 2, bytes: 312, pruned: 0}`, both caches 0, `partial_memory_used` 0 |
| `_frame_index(record)` for both active records | `None`, `None` |
| count "alpha" again | 3, `partial_full_read_fallbacks` +2 — the query took the full read, as it must |
| fresh engine opened at B=16 | count 3, `_frame_index` returns an object for both records — the new publication is usable |
| same-size `publish_sidecars()` after a query | cache kept (2), which is right: the files it names are unchanged |

One thing the diff shows that the test cannot: the explicit index-cache clear is
defensive, not load-bearing. `_publish_frame_index` already calls
`_forget_frame_index(digest)` for every digest it rewrites, and a block-size
change rewrites all of them. With the two clear calls deleted the test still
passes its index assertions and fails on `_partial_cache`, which is the real leak:
decoded postings from the old publication would otherwise answer the next query
before `_frame_index` is ever consulted. That is D2 closed.

Also worth one sentence in the `publish_sidecars` docstring: the publishing engine
keeps its own block size, so after publishing at another size it falls back on
every query, and only a reader opened at the new size benefits.

### 11.6 R4 — construction validation

`frame_block_records` is now checked against `MIN_BLOCK_RECORDS`/`MAX_BLOCK_RECORDS`
(1 and 4096, imported from `cdg.partial_frame`). Probed at construction:
0, 4097 and 5000 are rejected with `frame_block_records must be an int in
[1, 4096]`; 1 and 4096 are accepted (the new test does this). `publish_sidecars`
validates its own `block_records` argument the same way. D3 is closed: the value
that was accepted at construction and failed at commit cannot get in.

### 11.7 Tests — my runs, not the author's

- `python3 -m unittest discover -s tests/integrated -p 'test_partial_frame.py'`
  → **Ran 35 tests in 48.486s, OK, no skips**. The author says 35 pass; that is
  what I see. No `s` appears, so the mode-000 test really ran here (the process
  is not root).
- The four new tests fail when their own fix is disabled, on a copy:

  | mutation | test | result |
  |---|---|---|
  | catch `ValueError` instead of `CorruptionError` at open | `…malformed_side_car_falls_back` | error: `CorruptionError: bad magic or truncated header` |
  | catch `ValueError` instead of `OSError` on `read_bytes` | `…unreadable_side_car_falls_back` | error: `PermissionError` |
  | replace the two cache clears with `pass` | `…clears_the_cached_index` | failure: `_partial_cache` still holds two entries |
  | old `frame_block_records < 1` check | `…limited_at_construction` | failure |
- Full suite: discovery finds **212** tests, matching the record. Running
  `test_baseline_contract.py` alone gives 5 tests, **2 failures**, both the native
  FTS5 assertion ("set CDG_FTS_EXTENSION or SQLITE3EXT_INCLUDE"), which is the
  environment, not this change, and which I reproduced on base `000b276` in §6.2.
- The skip paragraph is right. In a bare interpreter here:
  `test_compressed_store.py` → 17 tests, **skipped=17** (no `zstandard`), and
  `test_external_corpus.py` → 1 test, **skipped=1** (no bips clone). 17 + 1 = 18,
  and the record now says that, and says the "1 skip" was its own venv.

### 11.8 What still overstates or misprints

Code: nothing I found changes an answer on a legitimate path.

Text, in order of what a reader would notice:

1. `_frame_index` docstring: "a bad side-car or a hand-edited manifest entry
   costs speed, not an error". Scope it to "cannot be read or does not parse",
   and add the two cases in 11.4 as what they are: a query error, and a silently
   wrong answer when the manifest itself is edited.
2. Record §15 names two damage cases; add the third (self-consistent forgery,
   11.4) and one sentence that `manifest.json` is the trust root.
3. §7 table: the four last-digit values in 11.3, and "30–50%" → "about 30%".
4. `publish_sidecars` docstring: the publishing engine keeps its own size.

Items 1–4 are wording and rounding. None of them needs a new head or a re-review.

### 11.9 Verdict for `4901dd7`

**ACCEPT.**

All four §9 items are done at
`4901dd771d56813e376e591ae96380d226f28d33`: the §7 attribution is corrected and
the replacement explanation is supported by code that did not change; a named
side-car that cannot be read or parsed falls back, with a test that fails when the
fix is removed; a live engine drops both caches when the publication changes
block size, and the next query takes the full read; and the format limits are
enforced at construction. My own run is 35 tests, 35 pass, and 212 discovered in
the wider suite with only the environmental FTS5 failures.

**Merge clearance is granted for `4901dd7`.** The four text corrections in 11.8
should land in the same PR; they change no code path and do not hold the merge.

## 12. Re-check of `69b4e21acf83c6cf4acf650e2bc7a931673bf608`

This section is a fresh review of the seventh commit, which reports a new defect
and fixes it. The §11 clearance for `4901dd7` does not carry over to it. §12.11
gives one verdict for `69b4e21` alone.

### 12.1 Head verification

- `GET /repos/Satwik-P28/cdg-evidence-retrieval/pulls/173` returns
  `state=open`, `draft=true`,
  `head.ref=research/cdg-cold-001-partial-read`,
  `head.sha=69b4e21acf83c6cf4acf650e2bc7a931673bf608`,
  `base.ref=main`, `base.sha=000b276847fecc9d7f82fe0c10f170e776eee028`,
  `commits=7`, `changed_files=30`, `additions=8367`, `deletions=2`,
  `mergeable=true`, `mergeable_state=unstable`.
- `git fetch origin pull/173/head:pr173-head3` resolves to the same sha, and
  `git log --oneline 4901dd7..69b4e21` is one commit,
  `69b4e21 Refuse a cached side-car whose file was replaced under it`
  (2026-12-14T04:28:22Z).
- `git diff --stat 4901dd7..69b4e21`: 4 files, +113 / −5
  (`cdg/engine.py` 17, `cdg/partial_frame.py` 37,
  `research/cdg-cold-001-partial-read.md` 28,
  `tests/integrated/test_partial_frame.py` 36). No file under
  `research/cdg-cold-001/results/` and no measurement script changed, so no
  measured number could have moved.
- Read in a detached worktree at each head. Mutation runs used a third,
  throw-away worktree. I did not push to the PR branch and did not touch `main`.

### 12.2 What the commit does

1. `partial_frame.py` adds `FrameIndexStale(CorruptionError)`.
   `FrameBlockIndex.__init__` records `(st_dev, st_ino, st_size, st_mtime_ns)`
   of the handle it parses the header from.
2. `read_tokens` opens the file again, calls `_check_file_identity` on that
   handle **before the first entry read**, and raises `FrameIndexStale` when the
   tuple differs.
3. `engine.py` catches `FrameIndexStale` in `_partial_postings`, calls
   `_forget_frame_index(digest)`, clears the last-read counters and returns
   `None`, which sends the query to the full read.
4. One new test, `test_a_republish_from_another_connection_does_not_keep_a_stale_index`,
   plus the §13 count updates and a third case in §15.

The check runs on the handle the entries are read from, so it covers a
replacement that happens before `read_tokens` opens the file; a replacement
after that open does not affect the open handle, so the entries stay consistent
with the header. The race is closed for a rename-based republish, and my
concurrent probe agrees (§12.4).

### 12.3 The defect reproduces at `4901dd7` and is gone at `69b4e21`

Two engines on one store, no hand edit: a publisher calls
`publish_sidecars(block_records=…)` while a reader holds a parsed index. Reads
after the republish ask about tokens the reader has not asked about before, so
the answer has to come from the index. Expected counts come from a default
`frame_read="full"` engine on a pristine copy.

| probe (valid store, no hand edit) | `4901dd7` | `69b4e21` |
|---|---|---|
| reader B=32, republish B=1, then `w59`, `tail`, `w55`, `w3 w4` | **0 where the full read answers 1, no error, 0 fallbacks** | 1 / 1 / 1 / 1, 10 fallbacks, index cache dropped |
| reader B=32, republish B=1, republish B=8, same queries | **0 for `w59`, `tail`, `w55`** | 1 / 1 / 1, 10 fallbacks |
| reader B=8, republish B=32 (the other direction) | every query raises `CorruptionError: frame index: truncated entry` | answers right, 10 fallbacks |
| republish at the same block size | nothing written (`published=0`), no fallback | same |
| reader opened after the republish, at the new size | correct, uses the new side-car | same |

So the reported symptom is real and is exactly as described: a smaller block
size makes a longer side-car, the old header's block count bounds the search,
and the token is reported absent with no error. The opposite direction, a
larger block size, has a second symptom on the same code — the old header
addresses entries past the end of the shorter table, and the query raises
`frame index: truncated entry`. §15 describes the silent direction only
(§12.6).

### 12.4 Attempts to defeat the fix

Each row starts from a fresh copy of the same store.

| attempt | result at `69b4e21` |
|---|---|
| replace with a side-car of the **same byte length** and a different block count (`os.replace`, B=32 index padded to the 2,840 B of the cached B=1 file) | fallback, answers right |
| the same, written **in place** with `st_mtime_ns` restored | identity tuple matches, so the check passes; the query raises `CorruptionError: frame block failed its region digest`, never a wrong answer |
| replace **twice** (32 → 1 → 8) | fallback, answers right |
| replace **during reads**: 8 s of queries over 62 tokens, small memory budget, a writer cycling 1/2/8/32/4096/32 | 120,466 queries, 72 republishes, 140,453 fallbacks, **no wrong answer, no exception** |
| replace with an **identical copy** at the same path | 1 fallback, answers right (a false stale: cost, not a wrong answer) |
| **larger** republish from a live cache (B=8 → B=32) | fallback, answers right |
| **smaller** republish (B=32 → B=1) | fallback, answers right |
| unmodified store, 4 passes over 62 tokens | **0 fallbacks**, both indexes stay cached, answers right |
| reader at B=8 while the store publishes at B=32 | 124 fallbacks, answers right |
| cached postings from before a republish | answers unchanged, as they must be: the frame did not change |

The same-length row is worth stating precisely. A **smaller** block size always
makes a **longer** side-car (44 B per extra entry), so the silent mixture — an
old header with fewer blocks than the file has entries — cannot be built at the
same byte length. A same-length replacement can only carry a larger block size,
and that direction over-reads the entry table. The silent defect needs a
different length, and a different length is what a republish produces.

### 12.5 Is the §15 boundary sentence true?

The new text says: *"this needs a republish at another block size while a cache
is live. It was reachable on a valid, unmodified store with no hand edit — a
reader opened before a writer's republish — so it was a correctness defect and
it is fixed in code … A store whose side-cars are published once and never
republished at another size cannot reach it, and a republish through the
engine's own `publish_sidecars()` clears both caches."*

Checked against the code and the probes:

- **"needs a republish at another block size while a cache is live" — true.** A
  frame has one side-car at one path (`frame_index/<2>/<digest>.pbi`), and only
  `publish_sidecars` writes that path. A same-size republish writes nothing
  (`published=0` in my probe) because the manifest entry and the file already
  agree. A commit publishes side-cars for new frames only; an existing frame
  keeps the file its digest already names. So no other legitimate operation
  replaces a side-car under a reader.
- **"reachable on a valid, unmodified store with no hand edit" — true, and I
  reproduced it** with two `Engine` objects on one store, one `publish_sidecars`
  call, and no edits to any file or to `manifest.json`.
- **"a store whose side-cars are published once and never republished at
  another size cannot reach it" — true** in every probe where the publication
  did not change: 0 fallbacks over repeated reads, and the identical-copy case
  needs an external writer.
- **"a republish through the engine's own `publish_sidecars()` clears both
  caches" — true only in the process that calls it.** The call clears the
  calling engine's `_frame_index_cache` and `_partial_cache`; another connection
  is protected by the identity check, as the sentence before it says. One word
  ("in that process") would stop a reader from taking it as a global guarantee.

Two honest limits of the boundary as written:

1. **The paragraph covers the silent direction only.** At `4901dd7` the larger
   direction raised `CorruptionError: frame index: truncated entry` from every
   query, which is a second symptom of the same mixed pair and is also fixed.
   A reader of §15 can conclude that the only failure was silence.
2. **The identity is file metadata, not a content digest.** `(st_dev, st_ino,
   st_size, st_mtime_ns)` catches every replacement the engine makes, because
   `write_frame_index` writes a temporary file and calls `os.replace`, so the
   inode changes. A writer that rewrites the file **in place**, keeps the
   length and restores the mtime escapes the check — it needs a hand edit, and
   in my test it raised the region-digest error rather than answering wrongly,
   which §15 item 3 already names as the outcome of a side-car that fails a
   later check. The record does not claim otherwise; it is a limit worth
   knowing, not a fault in the sentence.

### 12.6 The text fixes from §11.8

- Item 2 (the third damage case) **is done**: §15 names the republish case, its
  mechanism, its symptom and its boundary.
- Items 1, 3 and 4 are **unchanged and still open**, exactly as the PR says:
  the `_frame_index` docstring still ends "so a bad side-car or a
  hand-edited manifest entry costs speed, not an error"; §7 still says "30–50%
  lower"; the four last-digit values in the §7 table are still
  `[0.05942, 0.07375]`, `0.04974`, `0.06138` against the record's own
  `results/paired.json` (`0.0594147`, `0.0737641`, `0.0497333`, `0.0613588`).
  All four are text or rounding; none moves a measurement, and none holds the
  merge.
- §13's "The rest of `tests/integrated` also runs: 213 tests" is a mislabel that
  §11.7 already noted: 213 is the **whole** suite by discovery, 36 of which are
  this file. The new number is right; the word "rest" is not.

### 12.7 Tests — my runs, not the author's

- `python3 -m unittest discover -s tests/integrated -p 'test_partial_frame.py'`
  on `69b4e21` → **Ran 36 tests in 49.767s, OK, no skips.** The author says 36
  pass; that is what I see.
- Discovery over `tests/integrated` finds **213** tests, matching the PR body
  and the record. I ran this file only; I did not re-run all 213 this round. The
  two native-FTS5 failures and the one skip were the environment's at
  `4901dd7` (§11.7) and on base `000b276` (§6.2).
- Both halves of the new fix are load-bearing, on a copy:

  | mutation | new test | result |
  |---|---|---|
  | remove `self._check_file_identity(index_handle)` | `…does_not_keep_a_stale_index` | failure: `0 != 1` |
  | `except FrameIndexStale` → `except ZeroDivisionError` | same test | error: `FrameIndexStale: frame index file was replaced after it was parsed` |

### 12.8 Can a valid, unmodified store still answer wrongly?

No path I could construct at `69b4e21`. The full set I tried:

- a live cache plus a republish in either direction, once or twice, at every
  block size from 1 to 4096, during reads, and with an identical copy;
- a reader whose block size differs from the published one;
- cached postings from before a republish;
- a reader opened before and after a republish;
- a same-length replacement at the same path, by rename and by in-place write.

Every wrong answer and every exception I could produce needed either a hand
edit to a side-car or a replica of the old head. On the fixed head, all of them
either fell back to the full read or, for an in-place rewrite that keeps the
inode, size and mtime, raised the region-digest error that §15 already names.
The price is speed on the fallback path, not an answer.

### 12.9 What still overstates or misprints

Code: nothing I found changes an answer on a legitimate path.

Text:

1. §15: scope the cache-clearing clause to the process that calls
   `publish_sidecars()` (§12.5).
2. §15: add one clause that the larger block size failed with
   `CorruptionError: frame index: truncated entry`, so the paragraph does not
   read as "silence was the only symptom" (§12.3).
3. The four unchanged items in §11.8 and the "rest" wording in §13.
4. The `FrameIndexStale` docstring says "the reader compares the file identity
   it opened with the identity it parsed"; it does compare, and the tuple is
   metadata only. A reader who wants to know how strong that is has to read
   `_check_file_identity`. One clause would make it explicit.

None of these is a correctness claim about a measured number, and none changes
a code path.

### 12.10 What I could not check

- The author's "2 or 3" in §15 ("answered 0 where the full read answered 2 or
  3") is their store's occurrences; my store answered 0 where the full read
  answered 1. I reproduced the class of failure, not their exact counts.
- The full 213-test run. I ran the partial-frame file and counted the rest by
  discovery.
- The author's timing claim that a republish "costs speed, not an error" — the
  speed cost of the identity check is one `fstat` per `read_tokens`; I did not
  measure it and do not quote a number.

### 12.11 Verdict for `69b4e21`

**ACCEPT.**

The defect is real and was reachable on a valid, unmodified store: at
`4901dd771d56813e376e591ae96380d226f28d33` a live reader answered 0 where the
full read answered 1, with no error and no fallback, after another connection
republished the same store at a smaller block size. I reproduced it with two
`Engine` objects and no hand edit, in both the silent direction and the
raising one. At `69b4e21acf83c6cf4acf650e2bc7a931673bf608` every such query
falls back and answers correctly, including during concurrent republishes, at
every block size I tried, for a replacement of the same length, an identical
copy, and a republish in either direction. Each half of the fix is needed, and
the new test fails when either is removed. My own run of the file is 36 tests,
36 pass, no skips, and discovery finds 213.

**Merge clearance is granted for `69b4e21acf83c6cf4acf650e2bc7a931673bf608`.**
The text items in §12.9 should land in the same PR; they move no code path and
do not hold the merge.
