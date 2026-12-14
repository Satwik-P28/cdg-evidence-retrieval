# CDG-ENG-001 — Stage 0 decision

**Disposition: Stage 0 submitted after review round 2 corrections. Acceptance is
withheld pending the next independent review. The system as it exists has one
VERIFIED guarantee (E5, after the ENG-002 repair), seven PARTIAL ones and no
violated guarantee. No algorithmic contribution is proposed, and none exists in
this stage.**

Tested code: `main` at commit `90edf144b9af7b9520c526653d242e2874b9ec7e`,
tree `22a09875a6af8d1736862274156822ca5978b9f0`.
This branch adds only `engineering/cdg-eng-001/`. No production file is modified.

## 1. What the audit establishes

These are bounded evidence classifications reconciled against inspectable
evidence in this directory. Operation classes: C0 normal supported operation; C1
inconsistent metadata without recomputed commitments (in scope); C2 coordinated
malicious rewriting (out of scope).

| Guarantee | Classification | Reason |
| --- | --- | --- |
| E1 committed generation immutability | PARTIAL | generation summary bound; revision records, document `reference` and record order are not committed, and a rebound record is refused only on read (V2) |
| E2 byte-exact source reconstruction | PARTIAL | digest contract holds; revision records are not committed, so original-source identity needs the read-time check, and a missing frame is unrecoverable (V2, OD-4) |
| E3 bounded frame decoding | PARTIAL | one mode, one frame size, internal counters; span reads do not authenticate the whole source; store format has no schema gate |
| E4 oracle-equivalent counts and spans | PARTIAL | a source-only rebind is refused before a span is served, but the check is a consistency test, not a commitment, and a frame swap or a normalisation-equal rebind is accepted; span oracle reuses production offsets; native parity assertions are narrow (V2) |
| E5 historical receipt replay | **VERIFIED** | the ENG-002 repair makes issuance write the selected generation's vocabulary digest (V1 repaired) |
| E6 atomic publication | PARTIAL | five-stage injection absent; load-before-lock ordering is an inspected risk (V3) |
| E7 corruption detection | PARTIAL | revision-record binding and vocabulary-at-issuance violations recorded; malformed-metadata rejection is inconsistent |
| E8 clean-checkout reproduction | PARTIAL | the retained run is a worktree run; two runs have summaries only |

Evidence: `evidence/test-run-rep-001.txt`, `evidence/integrated-suite-native.txt`,
`evidence/integrated-suite-no-native.txt`, `evidence/reproduce-run.log`,
`evidence/reproduce-report.json`, `evidence/environment.json`. Complete raw output
versus compact summary is stated per artifact in `evidence-audit.md` §4.1.

## 2. The selected invariant, and its scope

CV-1 (receipt-bound evidence after a later-generation replacement, a deletion and
a read-only reopen) is tested by three passing cases. It issues its receipt at the
current generation and then advances the archive, so it exercises replay, not
issuance. It does not cover V1; E5 is VERIFIED by the ENG-002 repair, not by
this test.

## 3. Stop criteria

- K2 hit: a minimal counterexample identifies a real defect (V2), recorded, not
  repaired.
- K3 and K6 hit: every remedy found is a known mechanism applied incompletely, a
  missing harness, or missing recovery semantics. No category D question exists.
- K7 (new, round 2) hit: an independent audit reports a C0 defect that a passing
  test suite does not cover. The response was to reclassify E5 as VIOLATED and
  to propose a small first repair, not to widen the research. The fix is merged
  (ENG-002), so E5 is now VERIFIED.
- K1, K4 and K5 not hit.

## 4. Why there is no algorithmic contribution

Every finding reduces to a known mechanism or an implementation defect:

- V1 / OD-5: read the vocabulary commitment from the selected generation record.
- V2 / OD-1: a hash over canonical document and revision records, in the
  generation record. A flat hash is enough; no Merkle tree.
- V3 / OD-6: an ordering investigation; possibly no change at all.
- V4 / OD-7: declared recovery semantics for an interrupted append.
- OD-8: a rejection table for malformed metadata.
- OD-2: a subprocess crash suite at each writer stage.
- OD-3: a committed receipt-log head plus a publication contract.

The independent prior-art assessment reaches the same conclusion. Presenting any
of these as novel would be false.

## 5. What is not claimed

- No authenticity, signature, ACL or multi-tenant security claim.
- No semantic truth: byte identity is not entailment.
- No performance, latency or storage claim.
- No claim about the research record (`research/`, `experiments/`).
- No retroactive integrity claim for existing schema-1 archives.
- No reproduction of the independent audit's counterexample: its mechanism is
  source-confirmed here, its execution is not.

## 6. Proposed next action (needs separate approval)

The proposed order is in `proposed-assignments.md`; it is a proposal, not a
dispatch.

1. **ENG-002 — pinned receipt vocabulary.** Smallest, reachable through the
   supported API, and it breaks a central precondition of E5. Its acceptance list
   includes historical issuance after vocabulary growth, issuance with uncommitted
   vocabulary changes, immediate and post-reopen verification, complete-log
   verification, and no silent rewrite, deletion or renumbering of existing
   receipts.
2. **ENG-003 — complete revision commitments.** The expanded OD-1 repair, with the
   round 1 compatibility conditions unchanged: supported schema-1 read path,
   unchanged receipt ids, unchanged existing generation commitments, new
   commitments only for new generations, explicit non-destructive migration, no
   retroactive claim, readable archive after a failed migration. The three format
   identities stay separate, and the cross-archive identity question is decided in
   the contract before any field is added.
3. **ENG-004 to ENG-007** follow as separate items: lock ordering (investigate
   first), receipt-tail recovery semantics, manifest-validation normalisation, and
   the remaining coverage gaps.

If the owner prohibits engineering work as well, the correct response is to
suspend CDG rather than to open another research question.

Nothing beyond Stage 0 is started: no repair, no Stage 1, no benchmark, no new
question, and no CDG-RQ-007.
