# Design proposals from the CDG-ENG-002 reconciliation

Proposals only. Nothing here is authorised, implemented, reviewed or merged, and no
ENG number is assigned: ENG-003 to ENG-007 need separate authorisation, and this
branch does not start them.

| Document | Defect | Status of the defect | Size | Needs a schema or revision-root change? |
| --- | --- | --- | --- | --- |
| `writer-lock-ordering.md` | V3 (E6): the writer lock is taken after the manifest is loaded | risk, **not demonstrated** | ~6 changed lines + ~70 lines of tests | no |
| `receipt-log-tail-recovery.md` | D3 (E5/E6): a partial trailing receipt record makes the archive unopenable | **confirmed**, availability, high | ~25 + 2 lines + ~120 lines of tests | no |

Both were written after the reconciliation in
`docs/audits/cdg-eng-002-reconciliation/report.md`.

## Items stopped at the design stage

**D1 — revision-record commitments (E1, E2, E4, E7).** This is the highest
correctness risk in the reconciliation: a revision record's `source_sha256` can be
rebound to another committed source, the archive opens, and an ordinary query then
returns spans that do not slice the bytes the same page can fetch. Every credible
fix commits the revision-record set — a digest over the canonical records, held in
or above the generation record — which is a **revision-root change**. The task
states that a revision-root or schema change needs separate authorisation, so this
item stops here, at the design stage, with no proposal written.

What any such design will have to settle, recorded so the decision is not lost:

1. where the new commitment lives, given that `Engine._generation_digest` is inside
   a format that already has three separate version identities (`cdg/engine.py:114`,
   `cdg/receipts.py:26`, and the source/frame store which has none);
2. whether the commitment covers document `reference` and record order, which is
   the same gap seen from a different angle (D5);
3. how an archive that predates the commitment is migrated, and what
   `verify_all_receipts()` may say about it in the meantime;
4. whether the ENG-001 characterisation test
   (`engineering/cdg-eng-001/test_cross_component_evidence_binding.py:185`) is
   inverted or replaced — by that file's own convention it must be inverted, not
   deleted.

**D2 — an independent expected tail for the receipt log (E5).** Needs a
publication contract for receipts issued between commits, i.e. a new committed
object. Out of scope for the same reason.

**D4 — reconciling receipts written by the pre-repair release (E5).** No
cryptography is needed: a per-record verification report and an explicit quarantine
set would do. It is not proposed here because it changes what
`verify_all_receipts()` promises, which is an authorisation question, not a coding
question.

**D5, D6** (uncommitted document reference/order, uncommitted `created_ns`/`label`)
are recorded in the report. They are the same shape of gap as D1 and are not
separately designed; a revision-record commitment would cover them.
