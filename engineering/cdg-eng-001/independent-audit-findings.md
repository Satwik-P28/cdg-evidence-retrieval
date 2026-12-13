# CDG-ENG-001 — Independent audit findings, reconciled

This file records two independent assessments, attributes them, and states what
this Stage 0 record can and cannot confirm about them. It adds no execution.

## 1. What these findings are

Two independent checks were run outside this repository and reported to the
reviewer:

1. an **Antigravity audit**, which reports a defect in historical receipt
   issuance (the "pinned-vocabulary" defect), a wider set of unauthenticated
   manifest metadata, a load-before-lock ordering risk, and coverage concerns
   about the oracle, the native baseline and the test suite;
2. a **Gemini prior-art assessment**, which concludes that no category D
   (unresolved algorithmic) problem exists, and that every reported defect has a
   plausible remedy from established techniques.

Neither report is committed here, and neither report's scripts are available in
this workspace. This file therefore does three things and no more:

- it records what the reports are said to claim, with that attribution;
- it reconciles each claim against the source and the tests that do exist in the
  pinned tree;
- it states explicitly what was not verified.

**Not verified here, and not claimed:** I did not run the Antigravity API
counterexample, did not inspect its scratch scripts, did not see the Gemini
bibliography, and ran no new test. The reviewer states the same limits for his own
assessment. Where a mechanism is confirmed below, it is confirmed by reading the
pinned source, not by executing a reproduction.

## 2. Reconciliation table

| ID | Finding (as relayed) | Class | Guarantee | Status in this record | Recorded in |
| --- | --- | --- | --- | --- | --- |
| V1 | Historical receipts bind the engine's current vocabulary instead of the selected generation's | C0 | E5 | **Mechanism source-confirmed.** API counterexample reported, not executed here | matrix V1, `fault-model.md` F11 |
| V2 | Wider unauthenticated manifest metadata, beyond `source_sha256` | C1 | E1, E4, E7 | **Source-confirmed and executed here** for the source-digest case; the full field list is source-confirmed, not individually executed | matrix V2, OD-1 |
| V3 | Writer lock acquired after the manifest is loaded | C0 | E6 | **Inspected risk.** No interleaving establishes wrong behaviour | matrix V3, `fault-model.md` F12 |
| V4 | Partial receipt-log tail after an interruption | C0 | E5 | **Availability limitation**, not an integrity violation | matrix V4, `fault-model.md` F13 |
| — | Oracle independence | — | E4 | Source-checked: partly independent (see §5) | matrix E4 |
| — | Native baseline parity | — | E4 | Source-checked: independent implementation, narrow direct assertions | matrix E4 |
| — | Test success is not guarantee coverage | — | all | Accepted; this is why the matrix is now mostly PARTIAL | §4 |

## 3. V1 — pinned receipt vocabulary (repaired by ENG-002)

**Mechanism, from the pinned source.**

- `Engine._issue_receipt` builds the receipt body with
  `"vocab_sha256": self._vocab_sha256`. That property is the digest of the
  engine's **current** vocabulary (`encode_vocab(self._vocab_list)`), which grows
  as revisions add tokens.
- `Engine.verify_receipt` requires
  `body["vocab_sha256"] == generation_record["vocab_sha256"]`. The generation
  record stores the digest of the vocabulary **prefix** that existed at that
  generation (`_load` checks `encode_vocab(self._vocab_list[:vocab_count])`).
- `Engine.count_phrase(phrase, scope, receipt=True)` resolves
  `scope.generation` and passes it to `_issue_receipt`. Any committed generation
  is accepted.
- Therefore, once the vocabulary has grown, a receipt issued with a historical
  generation carries the current full-vocabulary digest, and verification of
  that same receipt fails with `StaleEvidenceError` ("receipt vocabulary digest
  disagrees with its generation"). `verify_all_receipts()` verifies every stored
  receipt, so one such record makes the whole log fail.

**Why the committed tests do not contradict it.** Every committed receipt test
issues its receipt at the then-current generation: `test_issue_verify_and_read_evidence`,
`test_receipt_chain_and_survival_across_generations` and
`test_range_receipt_verifies_after_later_generations` all issue before the later
commit, so at issue time `self._vocab_sha256` equaled the generation's digest.
`test_wrong_generation_vocabulary_identity_is_rejected` forges a wrong digest and
checks that verification rejects it; it tests the check, not the issuance. No
test issues a receipt for a historical generation after vocabulary growth.

**Why this ranks above OD-1.** It needs no corruption and no manifest rewrite: it
arises through the supported API. It also violates a central precondition of the
advertised replay guarantee, that a receipt issued successfully is bound to the
generation it claims. It is smaller than the expanded OD-1 repair, so it is
proposed first (ENG-002 in `proposed-assignments.md`).

## 4. V2 — wider unauthenticated metadata

The earlier correction treated OD-1 as one field. That is too narrow. The
generation digest covers `gid`, `active`, `max_seq`, `vocab_sha256` and
`vocab_count`. It does not cover, per the pinned source:

- revision identity (`revision_id`), sequence (`seq`) and generation membership
  (`generation`);
- the source digest, the source-map digest, the positional-frame digest and the
  shared-index digest of each revision;
- `n_tokens`, the deletion flag and `language`;
- the document-level `reference` field and the order of revision records inside a
  document (`_record_json` writes them sorted by `seq`, but nothing commits that
  order);
- any legacy metadata that `_bind_legacy_source_mappings()` writes after a record
  was published.

A hash over a sorted revision list does not automatically bind the
document-level `reference` field or behaviour that depends on record order. The
expanded specification must say which of these fields are committed, in which
canonical form, and how a later legacy binding preserves an earlier commitment.
This is ENG-003.

**Cross-archive digest identity is a semantic decision, not a defect.** Two
archives holding identical committed content currently produce identical
generation digests. Whether a generation digest should identify equivalent
committed content or a particular archive instance is a contract decision. No
archive identifier should be added before that decision is written down, and
identical commitments for identical content are not by themselves a
cryptographic weakness.

## 5. Source-level checks that were performed

These are reads of the pinned tree, not executions.

- **Receipt schema versus engine schema versus store format.** They are three
  different identities: `cdg/engine.py:114` has `SCHEMA = 1` for the manifest,
  `cdg/receipts.py:26` has `SCHEMA = 1` for the receipt body, and
  `cdg/source_store.py` / `cdg/compressed_store.py` carry no version field of
  their own — their layout is gated only by the manifest's schema and recorded
  `source_store` configuration. "The schema bump" therefore names three separate
  compatibility decisions, not one. This reinforces B5 from review round 1.
- **Oracle independence.** `cdg/oracle.py` imports nothing from `cdg.tokenizer`,
  implements a second `cdg-word-v1` tokenizer and a brute-force count, and shares
  no index code. That is genuine independence for tokenisation and counting.
  It is partial for spans: `oracle.spans(tokens, phrase)` takes production token
  objects and reads their `.start` / `.end`, so span expectations reuse the
  production token offsets. The new CV-1 case therefore checks span arithmetic
  and phrase equality, not independent offset derivation.
- **Native parity.** `tests/integrated/test_baseline_contract.py` builds the
  vendored `benchmarks/integrated/phrasecount.c` extension and counts through
  FTS5 `xInstCount`, with `highlight()` deliberately unused because it merges
  overlapping ranges. The direct assertion is one overlapping-instance case
  (`"a a a a a"`, phrase `"a a"` → 4). Broader parity rests on the differential
  suite, which compares engine, oracle and the compact-shared path on generated
  inputs. Coverage is narrower than "native parity" suggests.
- **Load-before-lock ordering.** The writer path loads the manifest and builds
  the in-memory state before it acquires the `flock`, and the tests assert that a
  second writer fails once it reaches the lock. Nothing in the tests starts two
  writers from the same pre-lock state. That is a risk, not a demonstrated
  defect (V3).
- **Receipt tail.** `ReceiptLog` validates the chain over the whole file; a
  partial trailing record fails validation. No recovery or truncation semantics
  exist, so an interrupted append costs the verifiability of the log from that
  point. That is availability, unless a contract requires recovery (V4).

## 6. Consequence for this record

1. E5 is VERIFIED after the ENG-002 repair. The round-2 withdrawal was correct
   for the pinned tree; the issuance path now binds the selected generation's
   vocabulary, so a historical receipt verifies after the vocabulary grows.
2. E1 and E4 are PARTIAL because their central binding precondition is V2, not
   because their tested cases failed.
3. E2, E3, E6, E7 and E8 are PARTIAL for the stated coverage and limit reasons.
4. Test success is not guarantee coverage: 177 integrated cases collected, 176
   passed and one skipped, coexist with V1 and V2. Complete-suffix deletion of
   the receipt log is OD-3, not V4; V4 is the partial trailing record.
5. The two independent reports strengthen the negative algorithmic conclusion.
   They do not create a category D problem, and they do not authorise
   implementation.
