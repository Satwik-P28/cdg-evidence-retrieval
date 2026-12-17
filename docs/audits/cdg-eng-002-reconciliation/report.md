# CDG-ENG-002 reconciliation: what the merged repair does, what the guarantees actually are, and what remains

**Status:** draft for review, correction round 1. Documentation only. No production
code, no schema, no revision-root change, no merge.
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
3. what remains, each item with a bounded reproduction and an explicit contract
   status.

The probes are in `repro/`. They run against this tree; `probe_p1` and `probe_p2a`
also run against a `bfb3324` worktree to reproduce the pre-repair behaviour.

**Correction round 1.** This version applies review findings EGR-B1 to EGR-B7. It
does not change any measured result. It separates three things that the first draft
mixed: the historical contract classification, the evidence coverage measured here,
and the reproduced counterexamples. One reviewed item is corrected as an
wording correction and not a change of state: E8 was already `PARTIAL` (§2.3).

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
before and passes after. This is V1 in the historical record, and V1 is **C0**: an
ordinary call sequence, no corruption, no edit. The repair closes V1 for new
issuance.

### 1.4 How the repair is narrower than its description

The production correction is complete for **new issuance**. It is narrower than
"V1 is fixed" in four ways. The first three are admitted by its own README; the
fourth is measured here.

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

   Stated narrowly, which is what P2 supports: an archive that **contains a receipt
   affected by V1** keeps that invalid record after the repair, and the log as a
   whole still cannot be verified. P2a writes the record with the pre-repair
   release; P2b checks that the stored receipt id is still present and still fails
   verification. P2b does **not** compare the original receipt bytes, the complete
   receipt body, or the log prefix against their pre-repair values, so P2 is
   evidence of continued presence and continued verification failure, not of
   byte-for-byte preservation. (The separate ENG-002 preservation fixture in
   `test_pinned_receipt_vocabulary_preservation.py` makes a byte-preservation
   argument about the repaired engine not rewriting a bad record; it is a different
   fixture and is not attributed to P2.)

   What is absent is narrower than "there is no way to identify affected records":
   there is **no supported aggregate reconciliation or per-record reporting
   facility**. A reader can call `verify_receipt` on one id and see the failure.

   So: new receipts are correct; the old record is still unverifiable; the log as a
   whole still cannot be verified; and `verify_all_receipts()` has no quarantine,
   skip, report or migration path. The repair stops the bleeding. It does not
   restore E5 on archives that contain V1-affected receipts. That is D4 below. It
   does not follow that every pre-repair archive is affected: only archives that
   contain a receipt issued under the condition in §1.2 are.

2. **E5 is not reclassified, by decision.** The historical matrix keeps E5
   **VIOLATED** for V1, and this report does not change it. Two facts are recorded
   separately: V1 for new issuance is repaired at `000b276`, and receipts already
   written under V1 remain invalid (D4). Neither fact upgrades E5 to VERIFIED.

3. **The defect report was cleaned up, not the defect class.** The repair fixes one
   write path. It does not add a test that every receipt field comes from a
   committed record, so the same class of mistake (a body field read from mutable
   engine state instead of the pinned generation) is not covered by construction.
   The fields that are pinned are the ones `verify_receipt` compares; §2.2 and §3
   record the metadata fields that no commitment covers at all.

4. **The case 6 fixture is constructed, not recovered** (README §5), and its
   `issued_ns` is moved by one nanosecond so that it becomes its own record. That is
   honest in the README, but it means that fixture pins "the repaired engine does
   not rewrite a bad record", not "a record written by the old release survives a
   repair unchanged". P2 covers the second question only in the narrower sense in
   point 1: the record is still present and still fails.

What the repair does **not** claim, and does not do: no signature, no authenticity,
no schema value, no migration, no change to `verify_receipt`, no change to the
receipt-log format, no reclassification of E5, no work on V2, V3, OD-3, OD-4 or
OD-8.

---

## 2. Guarantee matrix, reconciled at `000b276`

Source of the eight guarantee identities: `engineering/cdg-eng-001/integrity-contract.md`
and `engineering/cdg-eng-001/guarantee-matrix.json` (schema
`cdg-eng-001-guarantee-matrix/3`, base commit `90edf144`).

### 2.1 The classification rule used here

Three different things are kept apart in this section, because the first draft of
this report conflated them (review finding EGR-B1):

| Layer | What it is | Where it comes from | Changed by this audit? |
| --- | --- | --- | --- |
| **Historical classification** | The state CDG-ENG-001 committed for each guarantee, including its `VIOLATED` entries and its `OD-*` limitations | `guarantee-matrix.json` and `fault-model.md` at `90edf144` | **No.** Not one value is changed. |
| **Evidence coverage at `000b276`** | What the tests that exist at this commit actually demonstrate, cited to file and line | The committed suites, read and run here | Described, not reclassified |
| **Reproduced behaviour** | Each probe's measured result | `repro/probe_*`, this audit | Recorded and classified against the historical contract |

Rules that follow from that:

- **This audit cannot make an excluded condition a violation.** The fault model
  excludes three conditions by name: complete-suffix deletion of the receipt log
  (OD-3, `fault-model.md` §3 exclusion 9), recovery from an interrupted receipt
  append (V4, exclusion 10), and a second writer that reaches the lock after both
  writers have loaded (V3, exclusion 11, under trust assumption T2). This audit can
  show that a limitation matters and measure how far it reaches. It cannot
  retroactively turn it into a broken promise. Where that applies, the item below
  says **"excluded limitation"**, not "violated guarantee".
- **The four-state vocabulary is presentation only.** This reconciliation is asked
  to use `VERIFIED`, `PARTIAL`, `UNVERIFIED`, `NOT APPLICABLE`. The historical
  matrix also used `VIOLATED`, and its own value for E5 is `VIOLATED`. The
  historical value is shown in its own column, unchanged. In the four-state column
  a guarantee with a reproduced counterexample is `PARTIAL` and its gap cell says
  **VIOLATED (historical)** so nothing is hidden by the merge.
- **Counts in the two vocabularies are not comparable.** See §2.4.

### 2.2 The matrix

| # | Guarantee | Historical (matrix at `90edf144`) | Four-state at `000b276` | Grounding test(s) at this commit | Sub-invariants carried forward, and the gap that limits the state |
| --- | --- | --- | --- | --- | --- |
| E1 | Committed generation immutability | PARTIAL (V2) | **PARTIAL** — **VIOLATED (historical)** sub-invariant: revision-record binding | `tests/integrated/test_engine.py:97` (view is pinned), `tests/integrated/test_persistence.py:49` (old generation readable after a vocabulary-only crash), `:97` (snapshot not replaced), `tests/integrated/test_compressed_store.py:77` (historical generation and reopen) | Two sub-invariants, not one. **(a) Committed projection stability:** the generation summary and the selected projection stay stable across later commits and a reopen — supported. **(b) Uncommitted metadata identity:** revision records, document `reference`, on-disk record order, `created_ns` and `label` are not committed, because `cdg/engine.py:644` (`_generation_digest`) covers only `gid`, `active`, `max_seq`, `vocab_sha256`, `vocab_count` — not supported; D1 (`repro/probe_p6`), D5 (`repro/probe_p8`), D6 (`repro/probe_p5`) are accepted edits. D1 and D5 are violations of a claimed sub-invariant; D6 is a coverage limitation of the same commitment, not a violation (§2.6). |
| E2 | Byte-exact source reconstruction | PARTIAL (V2) | **PARTIAL** — **VIOLATED (historical)** at the binding precondition | `tests/integrated/test_source_store.py:21,35,47`, `tests/integrated/test_compressed_store.py:53`, `tests/integrated/test_receipts.py:49`, `engineering/cdg-eng-001/test_cross_component_evidence_binding.py:117` | **(a) Digest-bound reconstruction:** every returned payload hashes to the digest that was requested — supported. **(b) Original-revision binding:** the bytes returned are not necessarily the revision's own bytes. D1 makes `source_bytes` return exact bytes for the digest the record now names (`repro/probe_p6`: spans `(4, 9), (15, 20)` while the bytes are `b"blue red"`) — not supported. A missing frame is unrecoverable (`repro/probe_p9`). |
| E3 | Bounded decoding of independently compressed frames | PARTIAL | **PARTIAL** | `tests/integrated/test_compressed_store.py:91` (fixed frames read only the covering frames), `:106` (whole mode by design), `:117` (CDC dedup) | Three carried-forward limits: one mode family and one frame size are covered (512-byte and 4 KiB in the committed cases); the frame-count assertions read internal counters, so they test accounting, not device I/O; `Engine.source_span` documents that it does not authenticate the whole source. Two items the first draft dropped: **the source and frame store has no independent format-version gate** (recorded `null` in `format_identities`), so a future format change has no compatibility check of its own; and **compressed modes need the optional `zstandard` dependency**, so E3 is vacuous in an environment without it (`fault-model.md` §3 exclusion 7). There is no decode-amplification bound across a history. |
| E4 | Oracle-equivalent lexical counts and byte spans | PARTIAL (V2) | **PARTIAL** — **VIOLATED (historical)** sub-invariant: spans against the named source | `tests/integrated/test_oracle.py:15,44,57`, `tests/integrated/test_differential.py:13` (printed 29,481 boundary cases, observed), `tests/integrated/test_baseline_contract.py:53,97` (native, ran here), `tests/integrated/test_engine.py:208`, `tests/integrated/test_compact_shared.py:50` | **(a) Counts and spans agree with the oracle for valid bindings:** supported. **(b) Spans slice the bytes the same call path can fetch:** D1 returns a count and spans that no longer slice those bytes (`repro/probe_p6`). Two coverage limits are carried forward, narrower than the first draft: **native parity is narrow** — the committed tests assert one instance-count case directly and the wider claim rests on the differential suite; and **span expectations are only partly independent** — `cdg/oracle.py` `spans()` consumes production token objects, so span expectations reuse production offsets. |
| E5 | Historical receipt replay after subsequent commits | **VIOLATED** (V1) | **PARTIAL** — historical `VIOLATED` retained | `tests/integrated/test_receipts.py:49,59,151,200,254`, `tests/integrated/test_compact_shared.py:203`, `engineering/cdg-eng-001/test_cross_component_evidence_binding.py:117`, `engineering/cdg-eng-002/test_pinned_receipt_vocabulary.py:109` (V1 regression, passes here) | Five sub-invariants, kept apart: **(a) repaired issuance** — V1 is fixed for new receipts at `000b276`, pinned at `:109`; **(b) affected legacy receipts** — invalid records written under V1 stay invalid after the repair, with no reconciliation path (D4, `repro/probe_p2b`); **(c) chain consistency** — an edited body, a broken `prev` or an altered intermediate record is rejected (`test_receipts.py:254` rejects a forged digest at *verification*, which is why V1 escaped); **(d) completeness** — complete-suffix deletion of valid records is undetected (D2, OD-3, excluded limitation); **(e) availability** — a partial trailing record makes the archive unopenable (D3, V4, excluded limitation). Historical `VIOLATED` stays traceable for (a). |
| E6 | Atomic publication under the declared interruption model | PARTIAL (V3, F9) | **PARTIAL** | `tests/integrated/test_persistence.py:49,72,108,128` (manifest stages), `:135` `WriterLockTests` with `:145,:166` | Two carried-forward limits, and one measured availability failure. **OD-2 stays open:** only the manifest, shared-blob and source-tail stages are injected; the documented five-stage injection belongs to other implementations. **The stale-state interleaving is not tested:** `_load()` (`cdg/engine.py:370`) runs before `_acquire_writer_lock()` (`cdg/engine.py:752`), and P7 does not exercise a writer that loads, then takes the lock after another writer published and released it. That stays an **unresolved inspected risk (V3)** — see §3 and the design note. Measured: a torn receipt tail prevents a **fresh** read-only open and a **fresh** writable open (D3, `repro/probe_p4`). Already-open engines were not examined, so this is not a claim about every read or write. Power loss is not modelled. |
| E7 | Detection of source, index and manifest corruption | PARTIAL (V1, V2) | **PARTIAL** — historical `PARTIAL` retained | `tests/integrated/test_receipts.py:123,134,217`, `tests/integrated/test_compressed_store.py:241,254,307,319`, `tests/integrated/test_source_store.py:47`, `tests/integrated/test_persistence.py:232,244`, `engineering/cdg-eng-001/test_cross_component_evidence_binding.py:160` | **(a) Byte-corruption detection in the tested cases:** flipped payload, truncated committed source, missing frame, edited `max_seq`, moved `seq`, edited receipt body are all rejected (`repro/probe_p9`). This is a diagnostic probe over six constructed cases; it is not an exhaustive machine-enforced corruption specification, and it does not verify that every byte of every file is covered by a check. **(b) Metadata-inconsistency detection:** D1 and D5 are accepted at open, D6 is accepted silently. **(c) The V1 issuance sub-invariant is reconciled:** V1 was a self-inflicted detection failure, and it is repaired for new issuance at `000b276`; the historical finding stays recorded. **(d) The malformed-metadata rejection policy is still outstanding:** malformed metadata surfaces through several exception types, and normalisation is proposed as ENG-006, not done. |
| E8 | Clean-checkout reproduction | PARTIAL | **PARTIAL** — one limitation closed inside the state | `tests/test_reproduce_runner.py` (61 cases), `tests/test_strict_evidence_integrity.py` (26 cases), `scripts/reproduce.sh` + `requirements-repro.lock`; clean-worktree run in §2.3 and `repro/e8-reproduce.txt` | **Closed:** the *recorded* gap "no clean-checkout evidence is retained; the documented entry point ran in the author's working tree" is closed — a clean detached worktree now passes the documented entry point (9/9 required checks, `permitted-omissions`). **Not closed, so the state does not move:** one record probe is `MISSING ARTIFACT` (R30), one case is a permitted omission rather than a pass (the pinned BIPs clone), five figures need data that is not committed, and version-pinned dependencies are not hash-pinned artifacts. E8 was already `PARTIAL` in the matrix, so this closes one limitation **inside** that classification. It is not a classification upgrade. |

### 2.3 E8 measured here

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

So the specific limitation ENG-001 recorded is closed by this audit. The matrix
entry was already `PARTIAL`, not `UNVERIFIED`, which is why this is a limitation
closed inside a classification and not a classification upgrade. It is still not
`VERIFIED`: the permitted omission is explicitly not evidence that the omitted
contract holds, R30 cannot be authenticated from this checkout, and five figures
need data that is not committed.

Why E8 cannot be stronger than `PARTIAL` from this repository alone: the external
BIPs corpus case needs a pinned external clone, one figure is `MISSING ARTIFACT`,
and five figures need data that is not committed. A clean run proves the
committed-artifact path works. It does not prove the numbers. Dependencies are
pinned by version in `requirements-repro.lock`, which is weaker than a hash pin for
the artifacts themselves.

### 2.4 Counts, in two vocabularies

- **Four-state reconciliation at `000b276`:** 0 VERIFIED, 8 PARTIAL, 0 UNVERIFIED,
  0 NOT APPLICABLE.
- **Historical matrix at `90edf144`, unchanged:** 1 VIOLATED (E5), 7 PARTIAL.

These are not two measurements of the same thing. The historical column records a
promise that was broken; the four-state column records how much of each guarantee
this audit could ground in tests that exist now. Nothing in this report edits
`guarantee-matrix.json`.

### 2.5 CV-1, the selected cross-component invariant

`integrity-contract.md:229` defines **CV-1**: for a receipt `R` issued at
generation `g` for phrase `P`, and for every certified `(document_id,
revision_id)` and span `(start, end)` — `R` still verifies at `g` after later
generations commit a replacement and a deletion and after a read-only reopen; the
entry's revision is still the one the pinned scope selects, with unchanged
`source_sha256` and `frame_sha256`; `source_bytes` hash-verifies and equals the
original bytes; the span re-tokenizes to the phrase with the independent oracle;
and the count equals the oracle count. CV-1 joins E1, E2, E4, E5 and E7.

Reconciliation of CV-1, clause by clause:

| CV-1 clause | Support at `000b276` | Limit |
| --- | --- | --- |
| 1. `R` verifies at `g` after a later replacement, a deletion and a read-only reopen | **Supported** for the bounded case. `engineering/cdg-eng-001/test_cross_component_evidence_binding.py:117` builds generation 1, issues a receipt, commits generation 2 with a replacement and a deletion, reopens, and   `verify_receipt` returns `verified: True`, `generation: 1`, `occurrences: 4`. The receipt is issued at the then-current generation, before the replacement and deletion. | The test issues at the then-current generation and then advances, so it exercises **replay**, not issuance (`integrity-contract.md:248`). It therefore does not exercise V1, and the V1 repair (ENG-002, `:109`) is **not** evidence for this clause. It does not cover issuance for a historical generation after vocabulary growth — that is exactly V1, and it is covered by a different test. |
| 2. The revision is still the one the pinned scope selects, with unchanged digests | **Supported only for valid bindings.** The same test asserts the pinned scope still names `a1`/`b1` with their original digests. | D1 (`repro/probe_p6`) shows the **broader binding premise is not enforced under C1**: an edited `source_sha256` is accepted at open, and the pinned scope then selects the same revision id with a changed digest. **Clause 2 itself then fails**, because it requires `source_sha256` and `frame_sha256` to be unchanged; clauses 3 and 5 fail in consequence. Those digest checks live inside `verify_receipt`, not at open, so they protect the receipt path and not the query path. |
| 3. `source_bytes` hash-verifies and equals the original bytes | **Supported for the receipt path** (`read_evidence` returns the original literals; the test asserts `a1 != A2`). | Not supported for the general query path under C1: D1 returns a count and spans for bytes that contain none of the phrase. |
| 4. The span re-tokenizes to the phrase (independent oracle) | **Supported**, checked per span in the test. The expected spans are literals, and each returned byte slice is re-tokenized with `oracle.tokenize_reference` at `engineering/cdg-eng-001/test_cross_component_evidence_binding.py:117-152`, so this control does not use `oracle.spans()`. | **None for this control.** E4's broader span-expectation limit still stands — `cdg/oracle.py` `spans()` consumes production token objects — but it does not apply to this assertion, which is why the limit is recorded under E4 and not here. |
| 5. The count equals the oracle count on the bytes | **Supported** by the test on the original bytes. | Same C1 limit as clause 3. |

**Conclusion for CV-1.** The committed case supports CV-1 in the bounded
valid-binding replay scenario it constructs. D1 shows that CV-1's binding premise
is not enforced more widely, and ENG-002 closes the separate V1 issuance defect for
new receipts without touching CV-1's replay case. A collection of passing component
tests does not establish the full cross-component guarantee: CV-1 is supported as
a bounded replay property, and its second clause is the one that fails directly
under C1, with clauses 3 and 5 failing in consequence. Clause 1 is evidence about
replay only, not about V1.

### 2.6 Contract status of each reproduced behaviour

This table is the one the first draft lacked. It does not replace §3, which gives
the reproductions.

| Item | Reproduced behaviour | Historical contract status | What it does **not** establish |
| --- | --- | --- | --- |
| D1 | Revision rebinding accepted at open; query serves spans that disagree with the bytes; the earlier receipt rejects the changed binding | **Violation** of a claimed sub-invariant under C1 — V2 (E1, E2, E4, E7) | It does not show that every metadata field is accepted; it shows this binding is not committed |
| D2 | Complete-suffix deletion of valid receipt records is undetected | **Excluded limitation** — OD-3, `fault-model.md` §3 exclusion 9. Not a broken promise | It does not show intermediate-record deletion is undetected (F7 covers that) |
| D3 | A partial trailing receipt record prevents a fresh read-only open and a fresh writable open | **Excluded limitation / availability failure** — V4, exclusion 10. No tail-recovery policy is declared | It does not show that an already-open reader fails, that power loss does this, or that a promised recovery policy was violated |
| D4 | Receipts written under V1 stay invalid after the repair, with no aggregate reconciliation | **Residual of V1**, which was a C0 violation and is repaired for new issuance | It does not show that every pre-repair archive is affected — only archives containing a V1-affected receipt |
| D5 | A document `reference` edit is admitted when the record array is reordered; a published query then refuses | **Violation** of a claimed sub-invariant under C1 (V2 family; the reference field is named in F10) | It does not show a wrong numerical count; the counts that answer are unchanged in this fixture |
| D6 | `created_ns` and `label` can be rewritten without changing the generation digest | **Metadata commitment-coverage limitation** under C1 (F10/OD-1 shape; neither field is named in F10). **No violation of the existing E1 contract is established:** E1 defines a committed projection and limits the generation commitment's coverage, and these two fields are outside that coverage by design | It does not show that the revision set, lexical counts or spans changed |

---

## 3. What remains: defects, limitations and unresolved risks

Nine areas were probed. Each verdict is a **reproduced behaviour** with a
reproduction, plus its **contract status** under the historical fault model, or an
explicit "not triggered" with the measurement that supports it. A gap that could
not be triggered is marked **suspected** and is not counted as a defect.

Severity classes: **correctness** (a wrong or unverifiable result is returned or
accepted), **availability** (a valid archive stops being usable), **performance**.

### D1. Revision-record rebinding is accepted and served — CORRECTNESS — VIOLATION (C1, V2)

- **Area:** revision-record commitments, historical source binding.
- **Guarantee:** E1, E2, E4, E7.
- **Reproduction:** `repro/probe_p6_revision_rebinding.py`.
- **What the probe does:** it builds two generations, edits
  `documents.alpha.revisions[id=a1].source_sha256` in `manifest.json` to the digest
  of the replacement revision's bytes, recomputes no commitment, reopens, and then
  compares what the query path returns against the bytes of the newly named
  digest. Nothing covers that field, so nothing is recomputed.
- **Observed:**

  ```
  open accepted the edited revision record
  count reported: 2 spans: ((4, 9), (15, 20))
  source_bytes returns: b'blue red'
  span slices re-tokenize to: [('red',), ()]
  receipt path RAISED StaleEvidenceError: source digest changed
  ```

  `find_matches` reports two occurrences of `green` for a revision whose bytes now
  contain none, and neither certified span yields the phrase. The receipt path
  catches it; the query path does not.
- **Pinned by a committed test:** `engineering/cdg-eng-001/test_cross_component_evidence_binding.py:185`
  is a deliberate characterisation test. It passes at this commit, which is a
  machine-checked statement that the gap exists.
- **Class:** C1 (inconsistent metadata, no commitment recomputation). A C2 writer
  that also recomputes every commitment is out of scope.
- **Contract status:** the result is decisive. The spans and the bytes are produced
  by the same engine from the same published state, and they disagree. E1, E2, E4
  and E7 each claim a sub-invariant here, and it fails. That is a correctness
  defect, not a limitation.

### D2. Complete-suffix deletion of receipt records is undetected — LIMITATION, NOT A VIOLATION (OD-3, exclusion 9)

- **Area:** receipt verification; the receipt-log tail.
- **Guarantee:** E5 — but the condition is excluded from the contract.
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
  missing.
- **Contract status:** **excluded limitation.** `fault-model.md` §3 exclusion 9
  excludes complete-suffix deletion of the receipt log, and `guarantee-matrix.json`
  records it as OD-3 under E5 with the reason: the chain has no independent expected
  tail, and a committed head alone does not close the window between two generation
  commits. This audit confirms the behaviour and shows it is reachable with
  committed code. It does **not** convert OD-3 into a violated guarantee, and the
  corrected reading is: a reproducible limitation of the current contract, not a
  broken promise.
- **Why it still matters:** the log is offered as evidence that history was not
  rewritten, and a deletion of the tail leaves no trace. Fixing it needs a new
  committed object, which is a separate decision (see `docs/design/README.md`).

### D3. A partial trailing receipt record makes the archive unusable — AVAILABILITY LIMITATION (V4, exclusion 10)

- **Area:** partial receipt-log tails; transaction and crash recovery.
- **Guarantee:** E5, E6, E7 — as an availability limit, not an integrity claim.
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
  possible through the API. The complete records are still on disk and unreadable.
- **Contract status:** `fault-model.md` §3 exclusion 10 and V4 record this as an
  availability and recovery limitation, because **no recovery behaviour is
  declared**. That stays true. This audit does not claim a violated tail-recovery
  policy.
- **What the measurement adds beyond the V4 wording:** V4 says "the log stops being
  verifiable from that point". The measured behaviour is broader: the whole archive
  stops opening, for readers and for the writer, and there is no supported way back
  through the API. The audit establishes that scope. It does **not** establish that
  already-open readers fail (not attempted), that a real power loss produces this
  state (no `fsync`-level injection), or that any declared policy was broken.
- **Severity:** availability, high, within that scope. It needs no corruption, no
  attacker and no unusual call sequence. A crash during `ReceiptLog.append`
  (`cdg/receipts.py:175`) is enough.
- **Precedent:** `SourceStore` already implements the recovery policy the receipt
  log lacks — ignore a trailing partial record on a read-only open, truncate it on a
  writable open (`cdg/source_store.py:70`; tests
  `tests/integrated/test_persistence.py:199`, `:216`) — and the two stores are in
  the same crash model. That precedent is why a bounded design exists
  (`docs/design/receipt-log-tail-recovery.md`), not why the defect is a violation.
- **Scope of the claim:** D3 is the only *recovery* failure this audit identified.
  It is not necessarily the engine's only one.

### D4. Receipts written under V1 stay unverifiable, with no aggregate reconciliation — RESIDUAL OF V1 (CORRECTNESS)

- **Area:** receipt verification; the boundary between the two releases.
- **Guarantee:** E5.
- **Reproduction:** `repro/probe_p2a_make_legacy_archive.py` (on a `bfb3324`
  worktree) then `repro/probe_p2b_verify_legacy_archive.py` (on `000b276`).
- **Observed:** §1.4 item 1. The archive opens, the bad record is still in the log,
  `verify_receipt` and `verify_all_receipts` still fail, new receipts are correct.
- **Contract status:** V1 was a C0 violation of E5's central precondition, and it is
  repaired for new issuance at `000b276`. This item is the **residual**: archives
  that contain a receipt affected by V1 keep that invalid record, and
  `verify_all_receipts()` returns no count, no list and no partial result for it.
- **Bounded:** the fix is policy, not cryptography — a per-record report and an
  explicit quarantine set. It needs authorisation because it changes what
  `verify_all_receipts()` promises.
- **Not established:** that every pre-repair archive is affected. Only archives that
  contain a receipt issued under the condition in §1.2 are.

### D5. Document reference and on-disk record order are not committed — CORRECTNESS, low (C1, V2 family)

- **Area:** document reference integrity.
- **Guarantee:** E1, E4, E7.
- **Reproduction:** `repro/probe_p8_document_reference.py`.
- **Part (a), the negative control:** a pure edit of `documents.alpha.reference` is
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
  1. After it, the same published query raises `UnsupportedOperation`.
- **Contract status:** an accepted edit to metadata no commitment covers, in the V2
  family — `fault-model.md` F10 names "the document-level `reference` field, and
  record order". The demonstrated harm is a **silently changed reference anchor and
  a lost query availability**, not a wrong numerical count: the counts that answer
  are unchanged in this fixture.
- **Mechanism:** `_manifest()` writes records sorted by `seq`
  (`cdg/engine.py`), but nothing on the load path checks that order, and no
  commitment covers `documents[*].reference` or the record order. `_check_references`
  (`cdg/engine.py:626`) and the active-map check derive their answer from the
  array order they are given.
- **Severity:** correctness, low, within that scope.

### D6. Generation `created_ns` and `label` are outside the generation digest — COMMITMENT-COVERAGE LIMITATION, low (C1)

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

- **Contract status:** a **demonstrated metadata commitment-coverage limitation
  under C1**, not a violation of the existing E1 contract. E1 claims a committed
  projection and states the limit of the generation commitment; `_generation_digest`
  covers the generation summary (`gid`, `active`, `max_seq`, vocabulary identity) and
  not these two fields, exactly as the historical E1 limitation text says. `created_ns`
  and `label` are also **not named in F10's field list**, so this audit extends the
  observed field list, not the classification. Preserved narrowly: it establishes
  that these two fields are outside the generation commitment, and it does **not**
  establish that the revision set, the lexical counts or the spans changed.
- **Why it counts:** `GenerationView.created_ns` is published API, and a receipt
  pins `generation_digest` as its identity claim while the generation's own creation
  time can be rewritten without changing that digest. Low severity because nothing
  in the engine's correctness depends on `created_ns`.

### No defect triggered in these areas

| Area | Probe | Observation | Verdict |
| --- | --- | --- | --- |
| Storage corruption detection | `repro/probe_p9` | flipped payload → `CorruptionError`; truncated committed source → `CorruptionError`; missing frame → `CorruptionError`; edited `max_seq` → `CorruptionError: generation 1 digest mismatch`; moved `seq` → `CorruptionError: active map is inconsistent`; edited receipt body → `ReceiptVerificationError: total_count …`; a stale `manifest.tmp` is correctly ignored | **No defect found in the tested cases.** This is a diagnostic probe over six constructed edits and one ignored-file case. It supports detection for those cases; it is not a comprehensive verification that every byte of every file is covered by a check, and it is not an exhaustive machine-enforced corruption specification. Metadata that no commitment covers is D1/D5/D6. |
| Concurrent writer, exclusion and pre-lock state | `repro/probe_p7` | second writer in-process → `StorageError`; second writer in another process → `StorageError`; the losing writer's manifest still names `r1`; a reader does not see a pending revision | **Exclusion works; the V3 risk is unresolved, not closed.** What P7 shows: the non-blocking lock refuses a second writer that reaches it, and the manifest text still contains `"r1"`. What P7 does **not** show: byte-identical preservation (it tests the substring `r1`, not file bytes) and nothing about the source tail. The stronger assertions live in the committed test `tests/integrated/test_persistence.py:145` `test_losing_writer_cannot_mutate_the_winner_source_tail`, which appends a partial tail and compares `pack.read_bytes()` before and after. P7 also does not exercise a writer that loads state, then takes the lock after another writer published and released it, so it cannot support a claim that the ordering window is harmless. See §3.1. |
| Transaction and crash recovery (generation) | committed tests | `test_persistence.py:49,72,108,128` pass; a failed publish rolls back the generation list and can be retried | **No new defect.** The receipt append is the uncovered part; see D3. |
| Partial receipt-log tails | `repro/probe_p4` | fresh read-only and writable opens both fail, no repair | **Reproduced as D3.** It is the only *recovery* failure this audit identified, within the scope stated in D3. |

### 3.1 V3, the unresolved inspected risk

`cdg/engine.py:370` `_load()` runs before `cdg/engine.py:752`
`_acquire_writer_lock()`. That is a source-level fact, recorded as V3 in
`guarantee-matrix.json` and as exclusion 11 in `fault-model.md`. This audit keeps
it as an **unresolved inspected risk**, and it withdraws the first draft's claim
that the ordering is harmless in this version. That claim did not follow from P7,
and this is why:

- the non-blocking lock prevents two writers from holding the lock at the same
  time, but it does not prevent writer B from taking the lock **after** writer A
  has published and released it, while B holds state that B loaded **before** A
  published;
- `os.replace` makes a manifest read atomic, so a reader never sees a half-written
  manifest; it does not make a previously loaded manifest fresh;
- P7 does not construct the interleaving, so its passing result is not evidence
  about it.

So the honest statement is: the risk is real in the source, unexercised by any
committed or probe test, and bounded by the single-writer assumption T2. Whether a
wrong outcome is reachable needs the synchronised test that
`docs/design/writer-lock-ordering.md` §4 requires. No concurrency defect is claimed
here.

### 3.2 Suspected gaps, not counted as defects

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
- **The stale-state interleaving itself.** See §3.1. Inspected, not triggered.

---

## 4. Design proposals

Two designs, in the order the task requires: writer-lock ordering first, then the
highest correctness-risk-per-size item that can be done without a schema or
revision-root change. Full proposals:

- `docs/design/writer-lock-ordering.md` (V3/E6; hardening and state-selection
  correctness; no demonstrated concurrency defect)
- `docs/design/receipt-log-tail-recovery.md` (D3/V4; a confirmed availability
  failure)

D1 (revision-record commitments) is the highest correctness risk in this report, and
it is **stopped at the design stage**, as required, in `docs/design/README.md`. The
comprehensive solution is a commitment over the revision-record set — a
revision-root change — so it needs separate authorisation. That is a statement
about the comprehensive solution, not proof that every bounded mitigation needs a
revision-root change: narrower mitigations exist and are named there.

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
4. D2, D3 and D4 are reproduced for the first time in this audit, but none of them
   is a new *discovery*, and this audit does not reclassify any of them: OD-3, V4
   and V1 in `engineering/cdg-eng-001/` describe the mechanisms and already carry
   the correct status. What is new is the reproduction, the measured blast radius of
   D3, D4's cross-release result, and the D1/D5/D6 measurements.
5. `probe_p9` is a diagnostic probe, not an exhaustive machine-enforced corruption
   specification. Its result is "detection in the tested cases", and the tested cases
   are six constructed edits.
6. No performance measurement was taken, so no performance severity is claimed.

## 6. What this report does not do

No production repair, no schema value, no revision-root change, no receipt-format
change, no reclassification in `guarantee-matrix.json`, no merge, no authorisation
for ENG-003…ENG-007. The closed research campaigns listed in the task are untouched,
and no experiment was executed. No old draft PR was modified. No historical
classification was broadened and no measured defect was weakened: where this
correction round narrows a sentence, it narrows a claim about preservation or scope,
and the reproduction stays.
