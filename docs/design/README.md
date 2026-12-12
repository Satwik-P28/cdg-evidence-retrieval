# Design proposals from the CDG-ENG-002 reconciliation

Proposals only. Nothing here is authorised, implemented, reviewed or merged, and no
ENG number is assigned: ENG-003 to ENG-007 need separate authorisation, and this
branch does not start them.

| Document | Item | Contract status of the item | Size | Needs a schema or revision-root change? |
| --- | --- | --- | --- | --- |
| `writer-lock-ordering.md` | V3 (E6): the writer lock is taken after the manifest is loaded, and the load/initialise branch is chosen before the lock | **unresolved inspected risk**, not a demonstrated defect | ~12 changed lines + ~110 lines of tests | no |
| `receipt-log-tail-recovery.md` | D3 (E5/E6): a partial trailing receipt record makes the archive unopenable | confirmed **availability limitation** (V4, `fault-model.md` §3 exclusion 10); no violated integrity guarantee | ~40 + 2 lines + ~150 lines of tests | no |

Both were written after the reconciliation in
`docs/audits/cdg-eng-002-reconciliation/report.md`. Neither design claims to repair a
violated guarantee: one hardens an inspected risk, the other restores availability
where the contract declares no recovery behaviour.

## Items stopped at the design stage

**D1 — revision-record commitments (E1, E2, E4, E7).** This is the highest
correctness risk in the reconciliation: a revision record's `source_sha256` can be
rebound to another committed source, the archive opens, and an ordinary query then
returns spans that do not slice the bytes the same page can fetch. The **candidate
comprehensive solution** is a commitment over the revision-record set — a digest over
the canonical records, held in or above the generation record — which is a
**revision-root change**. The task states that a revision-root or schema change needs
separate authorisation, so this item stops here, at the design stage, with no
proposal written.

That is a statement about the comprehensive solution. It is **not** proof that every
bounded mitigation needs a revision-root change: narrower options exist and are not
ruled out by this note. The most relevant bounded option is a **cross-component
consistency check**: re-tokenize the byte slices that the returned spans point at and
confirm that they yield the requested phrase for the source that `source_bytes`
returns for the same revision. That detects the demonstrated D1 disagreement between
returned spans and returned bytes, and it can run during a query or during archive
loading, without a revision-root change. It does **not** establish comprehensive
revision-record integrity: re-tokenizing returned spans does not establish original
revision identity, receipt completeness, or the other checks `verify_receipt` makes,
and it does not bind the record set for later readers. Per-record verification
reports and a store-format version gate are useful for adjacent problems but do not
directly mitigate D1's incorrect source binding. The comprehensive answer stays a
commitment that covers the revision-record set.

What any such design will have to settle, recorded so the decision is not lost:

1. where the new commitment lives, given that `Engine._generation_digest` is inside
   a format that already has three separate version identities (`cdg/engine.py:114`,
   `cdg/receipts.py:26`, and the source/frame store which has none);
2. whether the commitment covers document `reference` and record order, which is
   the same gap seen from a different angle (D5). It should: those fields are in the
   same uncommitted set;
3. **whether it also covers generation-level `created_ns` and `label`.** A
   revision-record commitment does **not** automatically cover them, because they sit
   on the generation record, not on a revision. They need explicit inclusion, and
   that is a second decision (D6);
4. how an archive that predates the commitment is migrated, and what
   `verify_all_receipts()` may say about it in the meantime;
5. whether the ENG-001 characterisation test
   (`engineering/cdg-eng-001/test_cross_component_evidence_binding.py:185`) is
   inverted or replaced — by that file's own convention it must be inverted, not
   deleted.

**D2 — an independent expected tail for the receipt log (E5).** Needs a
publication contract for receipts issued between commits, i.e. a new committed
object. Out of scope for the same reason. It is also the only item here that would
establish receipt-log **completeness**; the tail-recovery design does not, and D2
stays unresolved after it.

**D4 — reconciling receipts written under V1 (E5).** No cryptography is needed: a
per-record verification report and an explicit quarantine set would do. It is not
proposed here because it changes what `verify_all_receipts()` promises, which is an
authorisation question, not a coding question.

**D5, D6** (uncommitted document reference/order, uncommitted generation-level
`created_ns`/`label`) are recorded in the report. D5 is in the same set as D1 and
would be covered by the same commitment; D6 is on the generation record and needs
explicit inclusion, as point 3 above says.
