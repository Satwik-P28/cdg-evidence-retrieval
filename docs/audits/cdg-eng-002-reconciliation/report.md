# CDG-ENG-002 reconciliation: what the merged repair does, what the guarantees actually are, and what remains

**Status:** draft for review. Documentation only. No production code, no schema, no
revision-root change, no merge.

**Commit under audit:** `000b276847fecc9d7f82fe0c10f170e776eee028` (`main`, "Merge PR
#168: CDG-ENG-002 pin receipt vocabulary to the selected generation").
**Pre-repair base:** `bfb33247dcd78aa05b7b238e72683612f804c922` (merge of PR #167).
**Tree under audit:** the working tree of `000b276`, unmodified.
**Interpreter:** CPython 3.12.3, `zstandard` 0.25.0, Linux.
**Spend:** 0.00. No corpus, no dataset, no paid resource, no experiment executed.

This report has three parts:

1. the true state after the merged repair, reconstructed by execution;
2. the historical guarantee matrix (`engineering/cdg-eng-001/guarantee-matrix.json`)
   reconciled against tests that exist at this commit;
3. the defects that remain, each with a bounded reproduction.

The probes are in `repro/`. They run against this tree; `probe_p1` and `probe_p2a`
also run against a `bfb3324` worktree to reproduce the pre-repair behaviour.

---

## 1. What CDG-ENG-002 actually repaired

### 1.1 The change

The merged repair is one expression in `cdg/engine.py::Engine._issue_receipt`
(commit `1b26cea`, folded into the merge at `000b276`):

```diff
-            "vocab_sha256": self._vocab_sha256,
+            "vocab_sha256": self._generations[generation]["vocab_sha256"],
```

`evidence/production.diff` in `engineering/cdg-eng-002/` records the same hunk.
`git show 1b26cea -- cdg/engine.py` shows no other production change, and `git show
e47f10e -- cdg/engine.py` is empty: the second commit of the PR is evidence-only.

### 1.2 The defect, stated exactly

| | |
| --- | --- |
| **Input** | A read-then-receipt call sequence: commit generation 1, commit generation 2 with source that adds tokens, then `count_phrase(phrase, Scope.active(1), receipt=True)`. |
| **Wrong behaviour before** | Issuance succeeds and returns a `receipt_id`. The receipt body carries the engine's *mutable* vocabulary digest (`cdg/engine.py:1713` at `bfb3324`), not the selected generation's vocabulary-prefix commitment. `verify_receipt` then compares the body against `generation_record["vocab_sha256"]` and raises `StaleEvidenceError: receipt vocabulary digest disagrees with its generation`. `verify_all_receipts()` fails on the same record, so the whole log stops verifying. |
| **Correct behaviour after** | Issuance writes the selected generation's commitment. The same receipt verifies immediately, after a reopen, and inside `verify_all_receipts()`. |
| **Test that pins it** | `engineering/cdg-eng-002/test_pinned_receipt_vocabulary.py:109` `test_case_r_historical_receipt_issued_after_vocabulary_growth_verifies`. It asserts the body digest equals the generation commitment (`:130`), that no generation commitment changed, that the log grew by exactly one record, and that `verify_receipt` then succeeds. |

The failure condition is not "the generation is historical". It is "the selected
generation's vocabulary commitment differs from the engine's mutable vocabulary
digest". Case 3 (`:174`) covers the other way to reach that condition: an
uncommitted revision has already added tokens to the mutable vocabulary, the
selected generation is still current, and the pre-repair body took the mutable
digest.

`cdg/engine.py:1741` (`verify_receipt`) was not changed, and neither was
`cdg/receipts.py`. The receipt body schema, the receipt id construction and the
generation digests are untouched.

### 1.3 Reproduction with committed code

Pre-repair tree: `git worktree add /tmp/cdg-prerepair bfb3324`, then the committed
test file copied in unchanged.

```
$ python -m unittest engineering/cdg-eng-002/test_pinned_receipt_vocabulary.py -v
FAIL: test_case_3_pending_vocabulary_changes_verify
  AssertionError: '6b15317e…' != '47c6d620…' : the receipt must carry the selected generation's vocabulary digest
FAIL: test_case_r_historical_receipt_issued_after_vocabulary_growth_verifies
  AssertionError: '47c6d620…' != 'b207e657…' : the receipt must carry the selected generation's vocabulary digest
Ran 7 tests — FAILED (failures=3, errors=2), exit 1
```

The two digests are the whole defect: `47c6d620…` is the engine's current
vocabulary; `b207e657…` is generation 1's commitment.

At `000b276` the same file, plus the preservation file and the ENG-001 binding file:

```
$ python -m unittest engineering/cdg-eng-002/test_pinned_receipt_vocabulary.py \
      engineering/cdg-eng-002/test_pinned_receipt_vocabulary_preservation.py \
      engineering/cdg-eng-001/test_cross_component_evidence_binding.py
Ran 12 tests — OK, exit 0
```

Public-API reproduction, with no private attribute read
(`repro/probe_p1_prerepair_public_api.py`):

```
bfb3324:  receipt issued: True generation: 1 total: 2
          verify_receipt RAISED StaleEvidenceError: receipt vocabulary digest disagrees with its generation
          verify_all_receipts RAISED StaleEvidenceError: receipt vocabulary digest disagrees with its generation
000b276:  receipt issued: True generation: 1 total: 2
          verify_receipt -> {'generation': 1, 'results': 1, 'occurrences': 2, 'verified': True}
          verify_all_receipts -> 1
```

The repair is real, it is at the right place, and the test that pins it fails
before and passes after.

### 1.4 How the repair is narrower than its description

The production correction is complete for **new issuance**. It is narrower than
"V1 is fixed" in four ways. The first three are admitted by its own README; the
fourth is measured here and is not.

1. **Existing archives are not reconciled.** The README (§5, §6) says no archive was
   inspected for receipts that V1 already made unverifiable, and that the
   compatibility argument is structural and untested against an archive written by
   an older release. Reproduced: `repro/probe_p2a` builds an archive with `bfb3324`
   that contains a pre-repair receipt; `repro/probe_p2b` opens it with `000b276`.

   ```
   open with repaired tree: ok, generation 2
   receipt still in log: True
   verify_receipt RAISED StaleEvidenceError: receipt vocabulary digest disagrees with its generation
   verify_all_receipts RAISED StaleEvidenceError: receipt vocabulary digest disagrees with its generation
   writable reopen verify_all_receipts RAISED StaleEvidenceError: ...
   new receipt still issuable: True
   verify of the new receipt -> True
   ```

   So: new receipts are correct; the old record is still unverifiable; the log as a
   whole still cannot be verified; and `verify_all_receipts()` has no
   quarantine, skip, report or migration path. The repair stops the bleeding. It
   does not restore E5 on any archive written by the pre-repair release. That is
   defect D4 below.

2. **E5 is not upgraded, by decision.** The matrix entry stays VIOLATED, and this
   report keeps E5 short of VERIFIED for the receipt-log reasons in §3, not only
   because a reviewer has not yet updated a JSON file.

3. **The defect report was cleaned up, not the defect class.** The repair fixes one
   write path. It does not add a test that every receipt field comes from a
   committed record, so the same class of mistake (a body field read from mutable
   engine state instead of the pinned generation) is not covered by construction.
   Point 1 of §3 lists where such fields exist and which of them are pinned.

4. **The case 6 fixture is constructed, not recovered** (README §5), and its
   `issued_ns` is moved by one nanosecond so that it becomes its own record. That is
   honest in the README, but it means the preservation evidence pins "the repaired
   engine does not rewrite a bad record", not "a bad record written by the old
   release survives a repair". Probe P2 covers the second statement: the old
   record survives byte-for-byte and keeps failing.

What the repair does **not** claim, and does not do: no signature, no authenticity,
no schema value, no migration, no change to `verify_receipt`, no change to the
receipt-log format, no reclassification of E5, no work on V2, V3, OD-3, OD-4 or
OD-8.

---

## 2. Guarantee matrix, reconciled at `000b276`

Source of the eight guarantee identities: `engineering/cdg-eng-001/integrity-contract.md`
and `engineering/cdg-eng-001/guarantee-matrix.json` (schema
`cdg-eng-001-guarantee-matrix/3`, base commit `90edf144`).

**State vocabulary used here:** `VERIFIED`, `PARTIAL`, `UNVERIFIED`, `NOT
APPLICABLE`. The historical matrix also used `VIOLATED`. That state is folded into
`PARTIAL` here, because the four states above are the ones this reconciliation is
asked to use: a guarantee with a reproduced counterexample is marked `PARTIAL` and
its gap cell starts with the word **VIOLATED** so nothing is hidden by the merge.

| # | Guarantee | State at `000b276` | Grounding test(s) at this commit | Gap that limits the state |
| --- | --- | --- | --- | --- |
| E1 | Committed generation immutability | **PARTIAL** | `tests/integrated/test_engine.py:97` (view is pinned), `tests/integrated/test_persistence.py:49` (old generation readable after a vocabulary-only crash), `:97` (snapshot not replaced), `tests/integrated/test_compressed_store.py:77` (historical generation and reopen) | **VIOLATED.** The committed object is the generation summary only: `cdg/engine.py:644` (`_generation_digest`) covers `gid`, `active`, `max_seq`, `vocab_sha256`, `vocab_count`. Revision records, document `reference`, on-disk record order, `created_ns` and `label` are not committed. D1 (`repro/probe_p6`), D5 (`repro/probe_p8`), D6 (`repro/probe_p5`) are accepted edits. |
| E2 | Byte-exact source reconstruction | **PARTIAL** | `tests/integrated/test_source_store.py:21,35,47`, `tests/integrated/test_compressed_store.py:53`, `tests/integrated/test_receipts.py:49`, `engineering/cdg-eng-001/test_cross_component_evidence_binding.py:117` | Byte identity is per *digest*, not per *revision*. D1 makes `source_bytes` return exact bytes for the digest the record now names, which are not the revision's original bytes (`repro/probe_p6`: spans `(4, 9), (15, 20)` while the bytes are `b"blue red"`). A missing frame is unrecoverable (`repro/probe_p9`). |
| E3 | Bounded decoding of independently compressed frames | **PARTIAL** | `tests/integrated/test_compressed_store.py:91` (fixed frames read only the covering frames), `:106` (whole mode by design), `:117` (CDC dedup) | One mode family and one frame size are covered (512-byte and 4 KiB in the committed cases). The frame count assertions read internal counters, so they test accounting, not device I/O. `Engine.source_span` (`cdg/engine.py`) documents that it does not authenticate the whole source, and there is no decode-amplification bound across a history. |
| E4 | Oracle-equivalent lexical counts and byte spans | **PARTIAL** | `tests/integrated/test_oracle.py:15,44,57`, `tests/integrated/test_differential.py:13` (printed 29,481 boundary cases, observed), `tests/integrated/test_baseline_contract.py:53,97` (native, ran here), `tests/integrated/test_engine.py:208`, `tests/integrated/test_compact_shared.py:50` | **VIOLATED.** D1 returns a count and spans that no longer slice the bytes the same call path can fetch (`repro/probe_p6`). The span oracle is not fully independent: `cdg/oracle.py` `spans()` consumes production token objects, so span expectations reuse production offsets. |
| E5 | Historical receipt replay after subsequent commits | **PARTIAL** | `tests/integrated/test_receipts.py:49,59,151,200,254`, `tests/integrated/test_compact_shared.py:203`, `engineering/cdg-eng-001/test_cross_component_evidence_binding.py:117`, `engineering/cdg-eng-002/test_pinned_receipt_vocabulary.py:109` (V1 regression, passes here) | **VIOLATED.** V1 is repaired for new issuance. Still: D2 complete-suffix deletion of valid records is undetected (`repro/probe_p3`); D3 a partial trailing record makes the archive unopenable (`repro/probe_p4`); D4 receipts written by the pre-repair release still make `verify_all_receipts()` fail with no reconciliation path (`repro/probe_p2b`). `test_receipts.py:254` tests *verification* of a forged digest, not *issuance*, which is why V1 escaped. |
| E6 | Atomic publication under the declared interruption model | **PARTIAL** | `tests/integrated/test_persistence.py:49,72,108,128` (manifest stages), `:135` `WriterLockTests` with `:145,:166` | **No confirmed defect; one upgrade to the recorded risk.** In this version the load-before-lock window has no writable side effect: the manifest is replaced atomically and the writable source store is opened only after the lock, so the window could not be made to produce a wrong outcome (`repro/probe_p7`). The real recovery hole is D3: the receipt append is not part of the generation transaction, and a torn receipt tail stops every reopen, read or write (`repro/probe_p4`). Power loss is not modelled. |
| E7 | Detection of source, index and manifest corruption | **PARTIAL** | `tests/integrated/test_receipts.py:123,134,217`, `tests/integrated/test_compressed_store.py:241,254,307,319`, `tests/integrated/test_source_store.py:47`, `tests/integrated/test_persistence.py:232,244`, `engineering/cdg-eng-001/test_cross_component_evidence_binding.py:160` | Detection of *byte* corruption is verified: flipped payload, truncated committed source, missing frame, edited `max_seq`, moved `seq`, edited receipt body are all rejected (`repro/probe_p9`). Detection of *metadata inconsistency* is not: D1 and D5 are accepted at open, and D6 is accepted silently. |
| E8 | Clean-checkout reproduction | **PARTIAL** | `tests/test_reproduce_runner.py` (61 cases), `tests/test_strict_evidence_integrity.py` (26 cases), `scripts/reproduce.sh` + `requirements-repro.lock`; clean-worktree run in §2.1 and `repro/e8-reproduce.txt` | A clean checkout now passes the documented entry point (9/9 required checks, `permitted-omissions`), which closes the *recorded* gap (ENG-001's evidence was a dirty-worktree run). It stays PARTIAL because one record probe is `MISSING ARTIFACT` (R30), one case is a permitted omission and not a pass (the pinned BIPs clone), and five figures need data that is not committed. The run proves the committed-artifact path, not the numbers. |

Counts at this commit: **0 VERIFIED, 8 PARTIAL, 0 UNVERIFIED, 0 NOT APPLICABLE**.

### 2.1 E8 measured here

A detached worktree of `000b276` (`git worktree add --detach /tmp/cdg-clean 000b276`)
was used, so the checkout is clean and the run is not the author's working tree.
Native tier enabled from the checksum-pinned amalgamation:

```
curl the pinned sqlite-amalgamation-3450100.zip, sha256sum -c  -> OK
SQLITE3EXT_INCLUDE=/tmp/sqlite-amalgamation-3450100 \
  PYTHONPATH=.:tests/integrated python -m unittest discover -s tests/integrated -p 'test_*.py'
Ran 177 tests in 7.152s — OK (skipped=1)
```

Without `SQLITE3EXT_INCLUDE` the same 177 cases run and exactly two fail
(`FAILED (failures=2, skipped=1)`), which reproduces the fail-closed behaviour the
ENG-001 record describes.

`./scripts/reproduce.sh --json …` in the same clean detached worktree (full output
retained in `repro/e8-reproduce.txt`):

```
  git          000b276847fecc9d7f82fe0c10f170e776eee028 (clean worktree)
  required checks:  9/9 passed
  permitted omissions: 1 declared (not verified): integrated-native (1 authorised skip)
  record probe:     round-30-inputs -> MISSING ARTIFACT
  figures:          19 reproduced, 1 missing artifact, 1 partially verified,
                    5 not reproducible without data
RESULT: pass with permitted omissions
```

So the specific limitation ENG-001 recorded — "no clean-checkout evidence is
retained, the documented entry point ran in the author's working tree" — is closed
by this audit, and E8 is marked PARTIAL rather than UNVERIFIED. It is not VERIFIED:
the permitted omission is explicitly not evidence that the omitted contract holds,
R30 cannot be authenticated from this checkout, and five figures need data that is
not committed.

Why E8 cannot be stronger than `PARTIAL`/`UNVERIFIED` from this repository alone:
the external BIPs corpus case needs a pinned external clone, one figure is
`MISSING ARTIFACT`, and five figures need data that is not committed. A clean run
proves the committed-artifact path works. It does not prove the numbers.

---

## 3. Remaining defects

Nine areas were probed. Each verdict below is either a **confirmed defect** with a
reproduction, or an explicit "no defect triggered" with the measurement that
supports it. A gap that could not be triggered is marked **suspected** and is not
counted as a defect.

Severity classes: **correctness** (a wrong or unverifiable result is returned or
accepted), **availability** (a valid archive stops being usable), **performance**.

### D1. Revision-record rebinding is accepted and served — CORRECTNESS

- **Area:** revision-record commitments, historical source binding.
- **Guarantee:** E1, E2, E4, E7.
- **Reproduction:** `repro/probe_p6_revision_rebinding.py`.
- **Edit:** set `documents.alpha.revisions[id=a1].source_sha256` in `manifest.json`
  to the digest of the replacement revision's bytes. No commitment is recomputed;
  nothing is recomputed because nothing covers this field.
- **Observed:**

  ```
  open accepted the edited revision record
  count reported: 2 spans: ((4, 9), (15, 20))
  source_bytes returns: b'blue red'
  span slices re-tokenize to: [('red',), ()]
  receipt path RAISED StaleEvidenceError: source digest changed
  ```

  `find_matches` reports two occurrences of `green` for a revision whose bytes now
  contain none. The receipt path catches it; the query path does not.
- **Pinned by a committed test:** `engineering/cdg-eng-001/test_cross_component_evidence_binding.py:185`
  is a deliberate characterisation test. It passes at this commit, which is a
  machine-checked statement that the gap exists.
- **Class:** C1 (inconsistent metadata, no commitment recomputation). A C2 writer
  that also recomputes every commitment is out of scope.
- **Why it counts:** the spans and the bytes are produced by the same engine from
  the same published state, and they disagree. That is the definition of a
  correctness defect, not a limitation.

### D2. Complete-suffix deletion of receipt records is undetected — CORRECTNESS

- **Area:** receipt verification; the receipt-log tail.
- **Guarantee:** E5.
- **Reproduction:** `repro/probe_p3_log_suffix_truncation.py`.
- **Edit:** truncate `receipts.log` to its first complete record after three receipts
  were issued and verified.
- **Observed:**

  ```
  verify_all_receipts before -> 3
  log lines: 3 bytes: 2587
  after deleting the last 2 complete records: bytes: 821
  reopen: ok, verify_all_receipts after -> 1
  deleted receipt ids absent from the log: True
  ```

  The chain is internally consistent, so the log verifies with two valid receipts
  missing. This is OD-3 in the historical record, listed there as a limitation.
  It is a confirmed defect here: the log is offered as evidence that history was
  not rewritten, and a deletion of the tail leaves no trace.
- **Recorded status in ENG-001:** OD-3, "no independent expected tail". Not a new
  discovery. It is counted here because it is reproducible with committed code.

### D3. A partial trailing receipt record makes the archive unusable — AVAILABILITY

- **Area:** partial receipt-log tails; transaction and crash recovery.
- **Guarantee:** E5, E6, E7.
- **Reproduction:** `repro/probe_p4_partial_receipt_tail.py`.
- **Input:** one valid receipt, then `receipts.log += b'{"body":{"engine":"cdg-engin'`
  — the shape an interrupted append leaves behind.
- **Observed:**

  ```
  open write=False: RAISED ReceiptVerificationError: receipt log ends with a partial record
  open write=True:  RAISED ReceiptVerificationError: receipt log ends with a partial record
  log bytes unchanged (no repair path ran): True
  complete records still on disk: 1
  ```

- **Mechanism:** `cdg/receipts.py:150` `ReceiptLog._load` raises, and
  `cdg/receipts.py:153` is the exact line. `Engine.__init__` constructs the
  `ReceiptLog` inside the open path, so the exception escapes the constructor.
  `Engine.close()` cannot run; no read, no query, no commit and no repair is
  possible. The complete records are still on disk and unreadable.
- **Why this is more than the recorded V4:** V4 says "the log stops being
  verifiable from that point" and calls it availability, not integrity. The
  measured behaviour is stronger: the whole archive stops opening, for readers and
  for the writer, and there is no supported way back. `SourceStore` already
  implements exactly the recovery policy the receipt log lacks — ignore a trailing
  partial record on a read-only open, truncate it on a writable open
  (`cdg/source_store.py:70`) — and the two stores are in the same crash model.
- **Severity:** availability, high. It needs no corruption, no attacker and no
  unusual call sequence. A crash during `ReceiptLog.append`
  (`cdg/receipts.py:175`) is enough.

### D4. Receipts written by the pre-repair release stay unverifiable, with no reconciliation path — CORRECTNESS

- **Area:** receipt verification; the boundary between the two releases.
- **Guarantee:** E5.
- **Reproduction:** `repro/probe_p2a_make_legacy_archive.py` (on a `bfb3324`
  worktree) then `repro/probe_p2b_verify_legacy_archive.py` (on `000b276`).
- **Observed:** §1.4 item 1. The archive opens, the bad record is still in the log,
  `verify_receipt` and `verify_all_receipts` still fail, new receipts are correct.
- **Why it counts:** the merged repair only prevents new bad records. Any archive
  written by the pre-repair release keeps an unverifiable record, and
  `verify_all_receipts()` returns no count, no list and no partial result for it.
  The guarantee "a receipt that was issued successfully can be verified" is still
  false for those archives, and there is no way to ask which records are affected.
- **Bounded:** the fix is policy, not cryptography — a per-record report and an
  explicit quarantine set. It needs authorisation because it changes what
  `verify_all_receipts()` promises.

### D5. Document reference and on-disk record order are not committed — CORRECTNESS (low)

- **Area:** document reference integrity.
- **Guarantee:** E1, E4, E7.
- **Reproduction:** `repro/probe_p8_document_reference.py`.
- **Part (a), the good case:** a pure edit of `documents.alpha.reference` is
  rejected — `CorruptionError: document 'alpha' reference is not its first live
  revision` (`cdg/engine.py:626`). Enforcement is by recomputation, not by
  commitment.
- **Part (b), the defect:** the same enforcement is satisfied by reordering the
  revision array so the edited reference *is* the first live entry. The active map
  still matches, so `_load` accepts it, and the reference anchor changes:

  ```
  (b) stored order: ['a1', 'a2', 'a3'] reference: a1
  (b) reorder + reference edit: ADMITTED; reference now a2
  (b) after gen 1 positional 1
  (b) after gen 1 shared RAISED UnsupportedOperation: revision has no shared index
  (b) after gen 2 positional 1
  (b) after gen 2 shared 1
  ```

  Before the edit, `count_phrase(..., strategy="shared")` at generation 1 returned
  1. After it, the same published query raises `UnsupportedOperation`. The counts
  that do answer are unchanged in this fixture, so the demonstrated harm is refusal
  plus a silently changed anchor, not a wrong number.
- **Mechanism:** `_manifest()` writes records sorted by `seq`
  (`cdg/engine.py`), but nothing on the load path checks that order, and no
  commitment covers `documents[*].reference` or the record order. `_check_references`
  (`cdg/engine.py:626`) and the active-map check derive their answer from the
  array order they are given.
- **Severity:** correctness, low. It corrupts the anchor and can deny a published
  query. It cannot produce a wrong count in this fixture.

### D6. Generation `created_ns` and `label` are outside the generation digest — CORRECTNESS (low)

- **Area:** generation identity.
- **Guarantee:** E1.
- **Reproduction:** `repro/probe_p5_uncommitted_generation_fields.py`.
- **Observed:**

  ```
  generation 1 before: created_ns=1797045605172936904 label='original' digest=306247ff…
  generation 1 after : created_ns=1 label='rewritten' digest=306247ff…
  open raised nothing; digest unchanged: True
  GenerationView.created_ns reports the edited value: True
  a receipt issued before the edit still verifies: True
  ```

- **Why it counts:** `GenerationView.created_ns` is published API, and a receipt
  pins `generation_digest` as its identity claim while the generation's own
  creation time can be rewritten without changing that digest. Low severity
  because nothing in the engine's correctness depends on `created_ns`. It matters
  for any future argument that "the generation digest identifies the generation".

### No defect triggered in these areas

| Area | Probe | Observation | Verdict |
| --- | --- | --- | --- |
| Storage corruption detection | `repro/probe_p9` | flipped payload → `CorruptionError`; truncated committed source → `CorruptionError`; missing frame → `CorruptionError`; edited `max_seq` → `CorruptionError: generation 1 digest mismatch`; moved `seq` → `CorruptionError: active map is inconsistent`; edited receipt body → `ReceiptVerificationError: total_count …` | **No defect found.** Detection of byte corruption and of generation-summary inconsistency is solid. Metadata that no commitment covers is D1/D5/D6. |
| Concurrent writer behaviour | `repro/probe_p7` | second writer in-process → `StorageError`; second writer in another process → `StorageError`; manifest untouched by the losing writer; a reader does not see a pending revision | **No defect triggered.** The load-before-lock ordering (V3) is real in the source: `cdg/engine.py:370` `_load()` runs before `cdg/engine.py:752` `_acquire_writer_lock()`. But in this version the load has no writable side effect and the manifest is replaced atomically, so the window could not be made to produce a wrong outcome. **Suspected, not proven.** It stays a hardening item, which is why the design in `docs/design/writer-lock-ordering.md` takes it first. |
| Transaction and crash recovery (generation) | committed tests | `test_persistence.py:49,72,108,128` pass; a failed publish rolls back the generation list and can be retried | **No new defect.** The receipt append is the uncovered part; see D3. |
| Partial receipt-log tails | `repro/probe_p4` | archive unopenable, read and write, no repair | **Confirmed as D3.** Also the only *crash-recovery* defect found: every other persistence path has a recovery story, and this one does not. |

### Suspected gaps, not counted as defects

- **Reader sees a torn receipt tail during a writer's append.** Not attempted; it is
  the same mechanism as D3, one process away.
- **Compressed-store frame bookkeeping vs device I/O.** The committed assertions read
  internal counters. Measuring real I/O would need an experiment, which is out of
  scope here.
- **`_install_blob` accepts an existing blob by size only** (`cdg/engine.py`). A
  same-size, different-content blob installed by an earlier failed writer would be
  accepted at install time and rejected at decode time. Not triggered: it needs a
  pre-existing corrupted blob, which is C1 corruption of a content-addressed file,
  and the read path rejects it.

---

## 4. Design proposals

Two designs, in the order the task requires: writer-lock ordering first, then the
highest correctness-risk-per-line item that can be done without a schema or
revision-root change. Full proposals:

- `docs/design/writer-lock-ordering.md` (D0 / V3, hardening; no demonstrated failure)
- `docs/design/receipt-log-tail-recovery.md` (D3, confirmed availability defect)

D1 (revision-record commitments) is the highest correctness risk in this report, and
it **cannot** be designed to completion here: every fix commits the revision record
set, which is a revision-root change. It is stopped at the design stage, as
required, in `docs/design/README.md`.

---

## 5. Evidence and limits

| Claim | How it was checked |
| --- | --- |
| Pre-repair failure | `bfb3324` worktree, committed test file unchanged, 3 failures / 2 errors |
| Post-repair behaviour | `000b276`, 12 tests OK (7 + 2 + 3) |
| Repair is one expression | `git show 1b26cea -- cdg/engine.py`; `evidence/production.diff` |
| V1 case 3 (pending vocabulary) | pre-repair failure at `test_case_3`, `6b15317e… != 47c6d620…` |
| D1 | `repro/probe_p6` + passing characterisation test at `engineering/cdg-eng-001/…:185` |
| D2, D3, D4, D5, D6 | `repro/probe_p3`, `p4`, `p2a`+`p2b`, `p8`, `p5` |
| No-defect areas | `repro/probe_p7`, `repro/probe_p9` |
| Integrated suite | 177 tests OK (skipped=1) with the native extension; 2 design failures without it |
| E8 | clean detached worktree at `000b276`; `repro/e8-reproduce.txt`; result `permitted-omissions`, 9/9 required checks |

Limits of this report:

1. One machine, one interpreter (CPython 3.12.3, Linux), same author as the merged
   work. Everything here is reproducible from committed code; nothing is
   independently replicated.
2. All probes run as C0/C1 local access. No distributed writer, no power loss, no
   `fsync`-level fault injection, no malicious actor. C2 remains out of scope.
3. The probes that edit `manifest.json` write canonical JSON back. That changes the
   file's bytes (it is re-serialised), which is exactly what the C1 model allows.
4. D2, D3 and D4 are recorded for the first time as defects rather than
   limitations, but none of them is a new *discovery*: OD-3 and V4 in
   `engineering/cdg-eng-001/` describe the mechanism. What is new is the
   reproduction, the measured blast radius of D3, and D4's cross-release result.
5. No performance measurement was taken, so no performance severity is claimed.

## 6. What this report does not do

No production repair, no schema value, no revision-root change, no receipt-format
change, no reclassification of E5 in `guarantee-matrix.json`, no merge, no
authorisation for ENG-003…ENG-007. The closed research campaigns listed in the task
are untouched, and no experiment was executed. No old draft PR was modified.
