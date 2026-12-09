# CDG-ENG-001 — Proposed production assignments (proposals only)

Nothing in this file is authorised. None of these assignments is dispatched, and
no code, schema, migration, test or execution accompanies this record. The list
exists so the reviewer has one place to approve, reorder or reject.

Ordering follows the reviewer's round 2 note: smallest first, and the
pinned-vocabulary defect before the expanded OD-1 repair.

| # | Assignment | Defect | Class | Priority |
| --- | --- | --- | --- | --- |
| 0 | ENG-001 Stage 0 correction | this document | — | done, review pending |
| 1 | ENG-002 Pinned receipt vocabulary | V1 | C0 implementation defect | first repair considered |
| 2 | ENG-003 Complete revision commitments | V2 (expanded OD-1) | C1, known mechanism | after ENG-002 |
| 3 | ENG-004 Writer-lock ordering | V3 | inspection, then repair if reproduced | after ENG-003 |
| 4 | ENG-005 Receipt-log recovery | V4 | missing recovery semantics | after ENG-004 |
| 5 | ENG-006 Manifest validation | OD-8 | inconsistent rejection behaviour | after ENG-005 |
| 6 | ENG-007 Guarantee coverage | OD-2 and E1–E8 gaps | missing executable evidence | continuous |

Two defects are not candidates for a small assignment and stay recorded only:
OD-4 (a missing frame is unrecoverable by design) and the excluded C2 writer.

## ENG-002 — Pinned receipt vocabulary

**Scope.** Receipt issuance must take its vocabulary commitment from the selected
generation record, not from the engine's current mutable vocabulary. One field,
one code path, plus the issuance test matrix.

**Defect reference.** V1 in `guarantee-matrix.json`; mechanism in
`independent-audit-findings.md` §3.

**Required acceptance tests.**

Case R is done first. Cases 1 to 5 use a **clean log**. Case 6 uses a separate
**legacy-defect fixture**. The two fixtures are different logs, so no case
contradicts another.

- **R. Demonstrated regression, before and after the repair.** One test, used
  unchanged in both runs. It must fail against the pinned pre-repair source and
  pass against the corrected source. The sequence is:
  1. commit generation 1, holding a known query match;
  2. add a revision that contains tokens the vocabulary has not seen before, and
     commit generation 2;
  3. assert that generation 2's vocabulary digest differs from generation 1's,
     so the defect is reachable;
  4. **now** issue a new receipt whose scope explicitly targets generation 1, that
     is, a historical receipt issued after the vocabulary grew;
  5. verify that newly issued historical receipt immediately.

  The critical point is step 4: the receipt is issued **after** generation 2
  exists, not before it. A receipt issued for generation 1 while generation 1 is
  current is an ordinary replay case; it carries the right digest by accident and
  reproduces nothing.

  Pre-repair, step 4 writes the current vocabulary digest into the receipt body,
  so step 5 fails with `StaleEvidenceError` (vocabulary digest disagrees with its
  generation). Post-repair, step 4 writes generation 1's vocabulary digest, so
  step 5 succeeds. The test asserts correct historical binding and successful
  verification. It must not assert `StaleEvidenceError` as the expected result:
  an expectation of failure cannot also be the acceptance condition for the fix.
  Case 6 is where a pre-existing invalid receipt is kept failing. A repair
  without this before-and-after pair is not accepted.
1. Receipt issuance for the current generation still verifies.
2. Receipt issuance for a historical generation **after vocabulary growth**
   verifies, immediately and after a reopen.
3. Issuance while uncommitted vocabulary changes exist (dirty vocabulary, no
   commit yet) verifies for the generation that is current, and for a historical
   generation.
4. Immediate verification of each issued receipt succeeds.
5. `verify_all_receipts()` succeeds over the complete clean log: every receipt in
   it was issued through the corrected implementation, and the
   historical-generation receipts are included.
6. **Legacy-defect fixture.** A pre-existing invalid receipt, written by the
   pre-repair implementation for a historical generation, stays byte-identical:
   same body, same receipt id, same `prev` link. The repair does not rewrite,
   reorder, truncate or renumber it. It still fails verification with the same
   error, and `verify_all_receipts()` still reports that record. This is the
   report-only outcome the reviewer requires; it is not a case that asks the
   corrected log to pass.

**Explicit assertions.** Case R and case 2 must assert each of these directly,
not infer them:

- the receipt body's vocabulary digest equals the selected generation record's
  vocabulary digest, for the current generation and for a historical one;
- the historical generation's commitment (its `gid` and generation digest) and
  the current generation's commitment are unchanged by issuing a receipt;
- existing receipt bytes and identifiers are unchanged: no receipt record is
  rewritten, reordered, deleted or given a new id, and the `prev` chain is
  untouched;
- no manifest schema, receipt body schema or store format value changes, no
  migration runs, and no field is added to the receipt body;
- verification behaviour outside the V1 path is unchanged: a valid receipt still
  verifies, and an invalid receipt still fails.

**Exclusions.** No change to the receipt body schema, no migration of existing
logs, no signature or authenticity claim, no change to the generation digest. The
repair reads a value that the selected generation record already holds.

**Open questions for the assignee.** Whether any existing archive already holds
receipts that this defect made unverifiable, and if so whether the answer is
"report, do not repair" — the reviewer's condition 6 implies report only.

## ENG-003 — Complete revision commitments

**Scope.** The expanded OD-1 repair. Specification draft in
`algorithmic-gap-audit.md` §2.1; it must be completed before implementation, and
must explicitly account for:

- document identity and revision identity;
- sequence and generation membership;
- source, source-map, positional-frame and shared-index digests;
- token counts, deletion state and language metadata;
- the document-level reference revision and revision ordering;
- legacy metadata updates and schema compatibility;
- the three format identities (manifest schema, receipt schema, store format),
  which are separate compatibility decisions;
- the open semantic decision: does a generation digest identify equivalent
  committed content, or a particular archive instance? No archive identifier is
  to be added before that contract is written.

**Compatibility conditions** (from review round 1, unchanged): a supported
schema-1 read path, unchanged receipt identifiers, unchanged existing generation
commitments, new commitments only for new generations, explicit non-destructive
migration, no retroactive integrity claim, and a readable archive after a failed
migration.

**Not authorised now.**

## ENG-004 — Writer-lock ordering

**Scope.** Investigate whether loading the manifest before acquiring the writer
lock can produce incorrect published state. Repair only if a deterministic
interleaving establishes incorrect behaviour; otherwise record the ordering as an
accepted risk with its reasoning and keep the single-writer assumption T2.

**Acceptance.** Either a reproducing interleaving plus a fixed and tested
ordering, or a written negative result. A negative result is an acceptable
outcome and must not be padded into a defect.

## ENG-005 — Receipt-log recovery semantics

**Scope.** Define what an interruption during receipt append means, and what
recovery is promised: detection only; truncation of an unreferenced partial tail;
preservation of every complete receipt; and the status of a log whose tail is
incomplete. Until this is declared, a partial tail is an availability limitation,
not an integrity violation.

**Acceptance.** A written contract, plus tests for interrupted append, reopen,
`verify_all_receipts()`, and preservation of complete receipt identifiers.

## ENG-006 — Manifest validation

**Scope.** Normalise how malformed manifest metadata is rejected: one exception
family and one message shape for structural faults, digest faults and schema
faults, with no path that silently accepts a field it does not understand. This
is a behaviour-consistency item, not a new guarantee.

**Acceptance.** A table of malformed cases and the exception each one raises,
plus tests. No change to what is accepted versus rejected beyond closing silent
acceptance paths.

## ENG-007 — Guarantee coverage

**Scope.** Close the executable-evidence gaps that keep E1–E8 below VERIFIED:
the five-stage crash injection for `cdg/engine.py` (OD-2), independent span
derivation in the oracle, wider native-parity assertions, negative tests for
every committed field, a clean-checkout reproduction run, and raw-output retention
for every quoted run.

**Acceptance.** One test or recorded run per previously uncovered clause, each
mapped to a clause in `integrity-contract.md`. Coverage is claimed only where a
test exists.
