# CDG-ENG-002 — Pinned receipt vocabulary

Bounded production repair authorised by review round 5 of CDG-ENG-001. It fixes
V1 / OD-5: a receipt issued for a historical generation after the vocabulary grew
carried the engine's current vocabulary digest, so the receipt was issued
successfully and then failed its own verification.

This directory holds the evidence. It is not a Stage 1 campaign and it changes
no other defect.

## 1. Identity

| Item | Value |
| --- | --- |
| Assignment | CDG-ENG-002, pinned-generation receipt vocabulary |
| Branch | `engineering/cdg-eng-002-pinned-receipt-vocabulary` |
| Base commit | `bfb33247dcd78aa05b7b238e72683612f804c922` (main after the PR #167 merge) |
| Base tree | `54af3f72fd98614a16aade23dcf6caa52fcd986d` |
| Production file changed | `cdg/engine.py` only |
| Test file | `engineering/cdg-eng-002/test_pinned_receipt_vocabulary.py` |
| Interpreter | CPython 3.12.3, `zstandard` 0.25.0 |

Exact file digests before and after the change: `evidence/source-identities.txt`.
Environment: `evidence/environment.json`. Commands: `evidence/commands.txt`.
Production diff: `evidence/production.diff`.

## 2. Defect

`Engine._issue_receipt` wrote `body.vocab_sha256 = self._vocab_sha256`, the
digest of the engine's **current** vocabulary. `Engine.verify_receipt` requires
`body.vocab_sha256 == generation_record["vocab_sha256"]`, the digest of the
vocabulary **prefix** that existed at the selected generation. Once the
vocabulary grew, a receipt issued for an earlier generation could never verify,
and `verify_all_receipts()` failed on that record.

**The precise condition.** The defect occurs whenever the selected generation's
vocabulary commitment differs from the engine's mutable vocabulary digest. That
is not only historical issuance: an uncommitted revision that adds new tokens
changes the mutable digest while the selected generation stays current, and
issuance for that current generation then fails as well (case 3). Ordinary
current-generation issuance with no pending vocabulary growth was unaffected,
which is why the committed receipt tests passed. The production correction
covers both failure modes, because it reads the selected generation's commitment
in every case.

## 3. Pre-repair reproduction

The regression test was written first and run against the unmodified base tree.

- `evidence/prerepair-suite.txt` — the full suite: 7 tests, 3 failures,
  2 errors, exit 1.
- `evidence/prerepair-case-r.txt` — case R alone: 1 failure, exit 1.
- `evidence/prerepair-diagnosis.txt` — the cause, measured:

```
generation record vocab_sha256   : b207e657…  (generation 1, vocab_count 4)
recomputed prefix digest         : b207e657…
engine current vocabulary digest : 47c6d620…
issued receipt body vocab_sha256 : 47c6d620…
body == selected generation  ? False
body == engine current vocab ? True
verify_receipt: StaleEvidenceError: receipt vocabulary digest disagrees with its generation
```

Case R fails on the wrong commitment itself, before verification, and the
diagnosis shows the body took the engine's current digest. The failure is caused
by the incorrect vocabulary commitment, not by a test artefact.

Pre-repair results by case: case 1 (current generation, no pending vocabulary)
passed, which shows the ordinary current-generation path was unaffected; cases 2
and 3 failed on the body digest; cases 4 and 5 raised `StaleEvidenceError` from
verification; case 6 passed. Case 3 is the second failure mode: the selected
generation is current, but uncommitted vocabulary growth has already moved the
engine's mutable digest.

## 4. Correction

One expression in `cdg/engine.py::Engine._issue_receipt`:

```diff
-            "vocab_sha256": self._vocab_sha256,
+            "vocab_sha256": self._generations[generation]["vocab_sha256"],
```

With a comment. Nothing else changed: no new field, no schema value, no
migration, no change to `verify_receipt`, `verify_all_receipts` or the receipt
body schema. The receipt body already carries this field; the value now comes
from the generation record that was already selected.

## 5. Acceptance results

The test file is identical in the pre-repair and post-repair runs.

| Case | What it checks | Pre-repair | Post-repair |
| --- | --- | --- | --- |
| R | Historical receipt issued after vocabulary growth verifies | FAIL | ok |
| 1 | Current-generation issuance verifies | ok | ok |
| 2 | Historical issuance verifies immediately and after a reopen | FAIL | ok |
| 3 | Issuance with pending, uncommitted vocabulary verifies | FAIL | ok |
| 4 | Every issued receipt (`active` current, `active` historical, `all_history`) verifies immediately | ERROR | ok |
| 5 | `verify_all_receipts()` succeeds over a clean log of 3 receipts | ERROR | ok |
| 6 | A legacy-defect receipt stays byte-identical and still fails | ok | ok |

Case 6 in this file is the weaker form. The strengthened preservation checks are
in the separate file described in §5.1.

- Post-repair suite: `evidence/postrepair-suite.txt` — 7 tests, OK, exit 0.
- Existing receipt regressions: `evidence/existing-receipts.txt` — 24 tests, OK.
  `evidence/existing-receipts-compact-shared.txt` — 10 tests, OK.

Case R also asserts, directly, that neither the historical nor the current
generation commitment changes when a receipt is issued, and that the receipt log
grows by exactly one record with its earlier bytes unchanged. Case R starts on a
fresh archive, so that prefix is empty and the check says nothing about existing
receipt records. §5.1 covers a nonempty prefix.

Case 6 is a separate fixture, not part of the clean log in case 5. It reproduces
the body the pre-repair release wrote (current vocabulary digest for a historical
generation), keeps it in the log across a later commit and a reopen, and requires
that it stays byte-identical and keeps failing. Its `issued_ns` is one
nanosecond later than the receipt it is copied from, only so that the fixture is
its own record and not a duplicate id; every field verification reads is
otherwise unchanged. **The fixture is constructed, not recovered from a real
archive.** No existing archive was inspected for receipts that V1 already made
unverifiable.

### 5.1 Strengthened preservation evidence (review round 2)

The original test file and its outputs are unchanged, so the before-and-after
evidence above stays valid. The preservation checks that review round 2 asked
for are in a separate file:

- `test_pinned_receipt_vocabulary_preservation.py`
- `evidence/postrepair-preservation.txt` — 2 tests, OK, exit 0.

`test_case_6_strengthened_legacy_defect_preservation` keeps the complete raw
`receipts.log` bytes and the legacy receipt object, then, after a later commit
and a reopen, asserts that the whole log is byte-identical, that the reopened
record has the same body, receipt id and `prev` link, that individual
verification still raises the vocabulary-specific `StaleEvidenceError`, and that
`verify_all_receipts()` still rejects the log.

`test_existing_receipt_bytes_survive_new_issuance` first builds a nonempty valid
receipt-log prefix, then issues another receipt and asserts that the earlier
bytes are preserved exactly and that exactly one record was added. This is the
check that case R cannot make on a fresh archive.

## 6. What this does not claim

- **E5 is upgraded by this repair.** The guarantee matrix records E5 VERIFIED,
  reclassified at `8e7cafa` on the strength of the repair merged at `000b276`
  (annotation, 2026-12-13, on top of `7b89694`). Repairing V1 does not remove
  the other E5 limitations: the receipt log still has no independent expected
  tail (OD-3), a partial trailing record is still an availability limitation
  (V4), receipts are still consistency commitments and not signatures, and a C2
  writer is still excluded.
- No schema change, migration, signature or authenticity claim.
- No claim about OD-1, V2, V3, OD-4 or OD-8. Those remain as recorded in
  `engineering/cdg-eng-001/`.
- Not independent replication: same author, same machine, temporary engine roots
  under `/tmp`. No clean-checkout run and no external corpus.
- The repair was not tested against an archive written by an older release. The
  compatibility argument is structural: the receipt body schema, the receipt id
  construction and the existing generation digests are untouched, and
  `verify_receipt` is unchanged.
- The pre-repair diagnosis script was passed to the interpreter on standard
  input and was **not retained**. `evidence/prerepair-diagnosis.txt` is retained
  output whose original script is missing. It is not reconstructed here, and no
  reconstructed script is presented as the executed source. The case R
  reproduction does not depend on it.

## 7. Budget

Spending $0.00. Execution for this assignment is far below the 30 CPU-minute
ceiling; the whole suite runs in under a second and the two existing receipt
suites in about a second each.

ENG-003 to ENG-007, Stage 1, revision-root implementation, schema changes and
merge are not authorised and were not started. This branch stops at a draft PR
for independent review of the exact head.
