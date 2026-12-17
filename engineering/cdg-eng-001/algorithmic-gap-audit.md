# CDG-ENG-001 — Algorithmic gap audit

Stage 0 classification of every limitation this audit found, and an explicit
attempt to reduce each one to known results before calling it algorithmic.

Classes: **A** existing implementation defect; **B** known algorithm or data
structure applied incorrectly or incompletely; **C** missing engineering
integration; **D** potentially unresolved algorithmic problem.

Revision notes. Round 1: OD-1 became a violation of the broader revision-binding
invariant under fault class C1, not an absence of manifest signing; §2 corrected
the repair sketch, which had omitted fields, overlooked
`_bind_legacy_source_mappings()`, and proposed an unconditional schema bump.
Round 2: the independent audit reports a defect that sits outside this ordering
of priorities — a receipt issued for a historical generation binds the current
vocabulary (OD-5, class C0, **E5 violated** at the time), and it must be repaired
before the expanded OD-1 work. The repair is merged (ENG-002), so E5 is now
VERIFIED. OD-1 is also widened from one field to the whole uncommitted
metadata set. New entries OD-6 to OD-8 record the load-before-lock risk, the
receipt-tail recovery gap and manifest-validation inconsistency.

## 1. Summary

| Finding | Guarantee | Class | Algorithmic? |
| --- | --- | --- | --- |
| OD-1 — the manifest does not authenticate its per-revision records or document metadata | E1, E4, E7 | **B** | No |
| OD-2 — no five-stage crash injection for `cdg/engine.py` | E6 | **C** | No |
| OD-3 — the receipt log has no independent expected tail | E5 (limit) | **B** | No |
| OD-4 — a missing frame is unrecoverable | E2 (limit) | **A** (by design) | No |
| **OD-5 — receipt issuance binds the current vocabulary, not the generation's** | E5 (repaired by ENG-002, now VERIFIED) | **A** | No |
| OD-6 — load-before-lock writer ordering | E6 (risk) | **C** | No |
| OD-7 — interrupted receipt append has no recovery semantics | E5, E7 (limit) | **C** | No |
| OD-8 — malformed metadata is rejected through inconsistent paths | E7 | **C** | No |

**No category D finding exists.** The audit is negative on algorithmic novelty,
which the mission states is an acceptable outcome. The independent prior-art
assessment reaches the same conclusion (`independent-audit-findings.md`).

Priority is not the same as class. OD-5 was the smallest and the most damaging:
class A, reachable through the supported API, and it falsified a central
precondition of E5. It ranked first, ahead of the expanded OD-1 work, and is now
repaired by ENG-002.

## 2. OD-1 — manifest does not authenticate revision records

**Statement.** `Engine._generation_digest` covers `gid`, sorted `active`,
`max_seq`, `vocab_sha256` and `vocab_count`. It does not cover `documents` or any
revision record. The uncommitted set is wider than one field: revision identity,
`seq`, `generation`, `source_sha256`, `source_map_sha256`, `frame_sha256`,
`shared_sha256`, `n_tokens`, `deleted`, `language`, the document-level
`reference`, and the order of records inside a document.
`Engine._load` validates revision records structurally and
`_check_source_references` requires each live revision's source to be present
with a matching mapping digest, but neither checks that the `source_sha256` in a
revision record is the source that revision was published with.

**Observed behaviour** at the pinned tree
(`test_rebinding_a_revision_source_is_caught_by_the_receipt_only`; the test is
now
`test_rebinding_a_revision_source_is_rejected_before_any_span_is_served`):

1. generation 1 holds `alpha/a1 = "red green blue green"` and
   `beta/b1 = "green green"`; one receipt for `green` is issued;
2. generation 2 commits a replacement `alpha/a2 = "blue red"` and a deletion
   `beta/b2`;
3. `manifest.json` is edited so that `alpha/a1` names `a2`'s `source_sha256`, and
   no commitment in the file is recomputed;
4. the archive opens with no error; `verify_receipt` rejects the old receipt
   with `StaleEvidenceError` ("source digest changed"); an ordinary
   `find_matches` returns the recorded spans `(4, 9)` and `(15, 20)`, while
   `source_bytes` now returns `b"blue red"`, and those spans no longer slice to
   the phrase. This is the behaviour CDG-REP-001 repairs: open now hashes every
   named source and the first read of a revision compares its token texts and
   spans with the source, so the rebound record raises `CorruptionError` and no
   span is served.

**What this establishes, and what it does not.**

- The historical receipt is **not** shown to verify incorrectly. It rejects the
  changed binding, which is correct behaviour.
- The defect was that **ordinary historical retrieval accepted** the
  inconsistent binding: a query returned certified-looking spans for the wrong
  bytes. CDG-REP-001 refuses the record on first read; the remaining limit is
  that no commitment covers the record, so the check is a consistency test, not
  a binding.
- The failure class is **C1**: inconsistent metadata, commitments not
  recomputed. It is inside the fault model (`fault-model.md` §1.1, F10). The
  earlier draft excluded it as "no manifest signing", which conflated C1 with
  C2 and was wrong.
- Consequently OD-1 is an actual violation of the broader invariant "a committed
  generation's returned spans belong to that revision and its original source
  bytes" under C1. It is not a violation of E7's narrower written claim
  (corruption of fields the manifest authenticates), which is why E7 stays
  PARTIAL rather than VIOLATED, and why E1 and E4 carry an explicit limit to
  uncorrupted manifest bindings.

**Class B.** The mechanism needed here already exists in the same file: a digest
over a canonical record set. Two existing patterns in this codebase achieve the
same effect elsewhere: the generation digest over the active map, and the
source-store/compressed-store digests over every frame and mapping.

**Reduction attempt.**

- *Claim needed:* for any manifest accepted at open, the revision records are
  the records that were published, or the open fails.
- *Known result that gives it:* a hash over a canonical, ordered list of
  per-record digests, stored in the generation record and recomputed on load.
  This is ordinary authenticated data representation. A flat hash over a
  canonical list is sufficient here because the manifest is rewritten in full at
  every commit. Persistent Merkle structures exist for incremental commitments
  and are **not** needed; introducing a Merkle tree for this repair would add
  complexity without adding a property.
- *Reduction:* succeeds.
- *Where a derivation would fail:* only if the commitment had to be extended
  without rewriting the manifest at each commit. CDG rewrites the whole manifest
  per commit, so that condition does not hold.

**Category B confirmed.** No new invariant, bound or problem.

### 2.1 Proposed repair specification — not executed, needs separate approval

This replaces the earlier four-point sketch. It is a specification for a future,
separately authorised repair. Nothing here is implemented, and `SCHEMA` is not
changed in this stage.

**(a) Canonical revision identity.** Two canonical objects are needed, not one,
because document metadata lives outside the revision records. For a revision
record `r`:

```
R(r) = SHA-256(canonical_json({
  "document_id",          # outer key in manifest.documents
  "revision_id", "seq", "generation",
  "source_sha256", "source_map_sha256",
  "frame_sha256", "shared_sha256",
  "n_tokens", "deleted", "language"
}))
```

The field set is exactly the fields `Engine._record_json` writes, plus
`document_id`. `language` is included because `_record_json` writes it; a record
that carries it and leaves it out of the commitment would repeat OD-1 on a
different field. Absent values are committed as JSON `null`, not dropped, so
field presence cannot be used to change the identity. The canonicaliser is the
one the generation digest already uses. Adding, removing or reordering a field
requires a new commitment schema.

The document-level `reference` field is **not** in `R(r)`. It is committed only
through `D_hist(g, d)` in (b), which takes the value from the historical prefix.
If `R(r)` also carried the current document-level reference, the root would no
longer be a function of the prefix alone: a later document revision could change
an earlier generation's root. ENG-003 must resolve and validate the historical
reference consistently, so that the value a generation's root commits, the value
the engine serves for that generation and the value the record set implies are
the same.

For a document `d`:

```
D(d) = SHA-256(canonical_json({
  "document_id",
  "reference",                     # first live revision, or null
  "revision_order"                 # revision ids in stored order
}))
```

`D(d)` is the current-state form. The root in (b) uses the per-generation form
`D_hist(g, d)`, which takes both the reference and the order from the committed
revision prefix rather than from the current document.

A root over a sorted revision list binds neither `reference` nor the stored
order, so both are committed separately and then combined:

```
documents_root(g) = SHA-256(canonical_json(
    sorted([{"document_id": …, "document_digest": D(d),
             "revisions": [R(r) for r in d.revisions]}], key=document_id)
))
```

**(b) Generation-prefix membership.** For generation `g`, the commitment is a
root over the committed revision prefix **of each document**. It is not a root
over the documents whose whole revision history happens to fall inside the
prefix; that earlier construction dropped a document from an earlier generation
as soon as the document received a later revision.

For each document `d` that has at least one revision with `seq <= max_seq(g)`:

```
P(g, d) = [r for r in d.revisions if seq(r) <= max_seq(g)]   # stored order kept

D_hist(g, d) = SHA-256(canonical_json({
  "document_id": d.document_id,
  "reference": first live revision in P(g, d), or null,   # historical value
  "revision_order": [revision_id(r) for r in P(g, d)]     # historical order
}))

revisions_root(g) = SHA-256(canonical_json(
    sorted([{"document_id": d.document_id, "document_digest": D_hist(g, d),
             "revisions": [R(r) for r in P(g, d)]} for those documents],
           key=document_id)
))
```

The historical `reference` and the historical revision order are derived from
the same prefix as the revision list. The root is therefore a function of the
prefix alone, and it is reproducible on any later open. A document that receives
a later revision keeps its earlier revisions in the earlier roots; the new
revision enters only the later roots. A document with no revision in the prefix
is absent from that root and enters at the generation that first commits one of
its revisions.

The alternative is allowed but must be chosen once: retain the document's
`reference` and order as explicit per-generation metadata instead of deriving
them from the prefix. Either the root is derived from the prefix, or the
historical values are stored and committed. The repair must not do one for the
revision list and the other for `reference`, because those two forms then
answer the same question with different answers.

Membership is the committed sequence prefix, not `record["generation"] == gid`:
`max_seq` already defines which revisions are committed at `g`, and a revision's
`generation` field is written at publication time. A later generation's root
therefore extends the earlier prefix and never changes an earlier generation's
root.

**(c) Commitment schema per generation.** A generation record gains
`commitment_schema` (1 or 2) and, for schema 2, `revisions_root`. The digest
formula is selected by `commitment_schema`: schema-1 generations keep the
original five-field digest, schema-2 generations digest the same five fields plus
`revisions_root`. Existing generation digests and existing receipt ids therefore
stay byte-identical, and old receipts keep verifying under their original
schema. `commitment_schema` is a field of the **manifest** schema; it does not
change the receipt body schema (§0.1 of `integrity-contract.md`).

**(d) Mutable and legacy metadata.** `source_map_sha256` is the one record field
that is mutated after creation today: `_bind_legacy_source_mappings()` fills it
in for pre-digest compressed records, and that method is called both by
`migrate_legacy_source_mappings()` and inside `commit_generation()` before
`_write_manifest()`. Four rules are fixed; the concrete representation is not.

1. **Committed metadata is immutable.** A record with `seq <= max_seq(g)` for any
   published generation is never edited in place. This holds for
   `source_map_sha256` exactly as for every other field.
2. **A change to a committed value needs its own representation or its own
   commitment.** It is published either as a versioned object with its own
   identity (a new revision record, or a versioned metadata record), or as a
   separately committed binding record beside the original. The earlier root
   then stays valid and still resolves to the value it committed.
3. `_bind_legacy_source_mappings()` may bind records that are not committed yet.
   It must not run as a side effect of an unrelated commit when it would change a
   record already committed by an earlier generation; in that case it refuses and
   requires an explicit binding publication.
4. A schema-1 generation keeps `revisions_root = null` and makes no claim about
   revision binding. A root computed today is a commitment to the current state
   of the records; it does not prove that the records were historically correct.

**Unresolved, and deliberately not specified here: the concrete legacy-binding
representation.** Which of the two forms in rule 2 applies to
`source_map_sha256`, how an earlier generation resolves its original value while
a later one resolves the bound value, and whether the binding record is per
revision or per document are all open. This needs ENG-003 design approval before
any implementation. A gap that is named is safer than two rules that disagree.

**(e) Frozen versus versioned.** Committed revision records are frozen: `seq` is
assigned at `add_revision`/`add_deletion`, `generation` is assigned at
publication and never rewritten, and a later change to any committed field goes
through an explicitly versioned representation or a separately committed binding
record, never an in-place edit (rule 2 above). A root over "records as published"
and a root over "current records" answer different questions; this specification
commits the published form, so a versioned update carries its own commitment
instead of reinterpreting an earlier one. The concrete form of that versioned
representation is unresolved and needs ENG-003 design approval.

**(f) Validation and publication ordering.** The root is computed from the
in-memory canonical records immediately before `_write_manifest()`. On open, the
root is recomputed from the loaded records for every generation that carries one
and compared before any query is served; a mismatch is a `CorruptionError`.
Blobs, frames, the shared index and the vocabulary snapshot continue to be
installed before the manifest, and the existing rollback (drop the new
generation, keep pending revisions) is unchanged. Publication order therefore
stays: payloads → vocabulary → manifest with the new root → in-memory update.

**(g) Versioned compatibility.** An unconditional `SCHEMA = 2` with refusal of
older stores is rejected as a repair policy: CDG's central guarantee is
historical evidence replay, and refusing to open existing archives would
undermine it.

1. A reader that understands schema 2 must keep a supported read path for
   schema-1 archives: no revision root is computed for them, the original digest
   formula is used, and the engine reports the weaker binding (for example
   `revision_binding = "uncommitted"`) so no caller can read a stronger claim
   into it.
2. Existing generation digests, existing receipt ids and existing receipts are
   unchanged and remain verifiable.
3. New schema-2 generations bind the new revision commitments.
4. Migration is explicit, non-destructive and separately tested: it appends a
   schema-2 generation with no new revisions, whose root commits the current
   records. It does not recompute the digests of earlier generations, and it does
   not retroactively claim that historical records were correct.
5. A failed migration leaves the original archive readable: the manifest is
   replaced atomically last, and the previous manifest stays authoritative.

**(h) Tests a future repair must add.** A rejection test at open for the C1
rebinding (the inverted characterisation test); a negative control that a
consistent manifest still loads; unchanged receipt replay for schema-1
generations; a prefix-extension test (publishing a later generation leaves the
earlier root unchanged, including a document that later receives a new
revision); a legacy-binding test (a binding published as its own commitment
leaves the earlier root unchanged and still resolves the original value); a
migration-failure test
(interrupted migration leaves the schema-1 archive readable); and a schema-1 read
test through the compatibility path.

**(i) Cross-archive identity — a semantic decision, not a defect.** Two archives
with identical committed content currently produce identical generation digests.
The repair must not add an archive identifier until the contract answers one
question: does a generation digest identify equivalent committed content, or a
particular archive instance? Identical commitments for identical content are not
a cryptographic weakness. The decision belongs in the contract, and the repair
then either keeps content identity or adds an explicit archive-scoped field with
its own compatibility rule.

**(j) The three format identities stay separate.** The manifest schema
(`cdg/engine.py:114`), the receipt body schema (`cdg/receipts.py:26`) and the
source/frame store format (no version field) are different compatibility
decisions. A revision commitment changes the manifest; it need not change the
receipt body or the store layout, and the specification must say so explicitly.

**Out of scope for the repair:** signing, key management and any authenticity
claim. A C2 writer can always rewrite a whole manifest consistently.

## 3. OD-2 — crash-injection coverage

**Statement.** The claim "after an injected fault at any of five writer stages
the store is either fully at generation n or fully at n+1" is cited in
`docs/consolidation/engineering-capabilities.md` row 5 against
`experiments/round-119`, `round-129`, `round-130` and `round-31`. Those are
different implementations. For `cdg/engine.py` the tests inject failure at the
manifest write (`os._exit(97)`), at a raised publication error, and exercise
torn source tails and the writer lock.

**Class C** — an existing harness and an existing method, not applied to this
implementation. Repair scope: a subprocess suite that exits at each writer stage
(source append, frame install, vocabulary snapshot, manifest write, post-publish)
and asserts generation visibility, receipt replay and no orphan visibility. No
algorithm.

## 3.1 OD-5 — receipt issuance bound the current vocabulary (E5 repaired — VERIFIED)

**Statement.** `Engine._issue_receipt` wrote `"vocab_sha256": self._vocab_sha256`,
the digest of the engine's current vocabulary. `Engine.verify_receipt` requires
`body["vocab_sha256"] == generation_record["vocab_sha256"]`, the digest of the
vocabulary prefix that existed at the selected generation. After vocabulary
growth, a receipt issued for a historical generation carried the wrong digest and
failed its own verification. `Engine.verify_all_receipts` then failed on that
record, so the complete log was unverifiable. Annotation, 2026-12-13, on top of
`7b89694`: the defect is repaired by ENG-002, merged at `000b276`, so issuance
now writes the selected generation's digest and E5 is VERIFIED in
`guarantee-matrix.json`.

**Class A**, not B: the fix is to read the commitment from the selected
generation record instead of from mutable engine state. No new mechanism, no new
field, no new invariant. Full mechanism, test-coverage argument and acceptance
list: `independent-audit-findings.md` §3 and ENG-002 in
`proposed-assignments.md`.

**Why it outranks OD-1.** It needs no corruption and no manifest edit, it is
smaller, and it breaks the precondition of the replay guarantee rather than one
field of its payload.

## 4. OD-3 — the receipt log has no independent expected tail

**Statement.** `receipts.log` is authenticated by its own chain and each receipt
by its digest, but the log has no independent idea of what its last record should
be. Deleting a whole suffix of valid records leaves an internally consistent
prefix, so that deletion is not detected. Editing a body, breaking a `prev` link,
reordering records and removing or altering an intermediate record are detected.

**Class B.** The mechanism is the standard "head pointer in the authenticated
state": commit `receipts_head` and an entry count into the generation record.

**Limit of that remedy.** Binding a head at generation `g` covers only the
receipts that existed when `g` was published. Receipts issued after `g` and
before `g+1` are not covered until the next commit, and a deleted suffix that
includes those receipts is invisible to the commitment. Closing that window
needs its own publication contract — when the head is published, who verifies
it, and what a reader does with receipts newer than the committed head — and that
contract does not exist. So OD-3 is recorded as a known engineering gap, and no
claim is made that a head field on its own solves suffix deletion.

## 4.5 OD-6 — load-before-lock writer ordering

**Statement.** The writer path loads the manifest and builds in-memory state
before it acquires the `flock`. Two writers can therefore both load the same
state and only then serialise. The tests show that a second writer fails once it
reaches the lock; they do not start two writers from the same pre-lock state.

**Class C.** An investigation, not a proven defect. Either a deterministic
interleaving shows wrong published state and the ordering is repaired, or the
result is a written negative and the risk stands with T2. ENG-004.

## 4.6 OD-7 — interrupted receipt append

**Statement.** A partial trailing receipt record makes the chain invalid, so the
log stops being verifiable from that point. Nothing is corrupted and no complete
receipt is lost.

**Class C** and an availability question, not an integrity defect: no recovery
behaviour is declared, so none can be violated. The work is to declare the
semantics — detection only, or truncation of an unreferenced partial tail, with
every complete receipt and identifier preserved — and then test it. ENG-005.

## 4.7 OD-8 — inconsistent malformed-metadata rejection

**Statement.** Malformed manifest metadata is rejected through several paths and
exception types, and a field the reader does not understand can be carried
without a decision. This is a behaviour-consistency gap, not a new guarantee.

**Class C.** Normalise the rejection table: structural, digest and schema faults
with one exception family and one message shape, and close silent-acceptance
paths. ENG-006.

## 5. Questions that looked algorithmic and are not

| Candidate question | Reduction |
| --- | --- |
| "Can span↔source agreement be checked without re-tokenising every source?" | Store the digest of the pair `(source_sha256, frame_sha256)` in the authenticated manifest. The frame already contains span offsets and `n_tokens`; the pair digest makes the binding tamper-evident without a second tokenisation pass. Known technique. |
| "Is there a cheaper bounded-decode layout than one frame per span?" | This is a storage/latency trade-off already measured in the research record (R29, R103, R148–R151) and not reopened here. No new bound is proposed. |
| "Can a deletion compact the source store safely?" | Garbage collection with reference counting; known engineering, explicitly out of scope (no lease-aware collection is claimed). |
| "Is an incremental (append-only) revision commitment needed?" | No. The manifest is rewritten in full per commit, so a flat hash over the canonical list is enough; persistent Merkle structures would be available if that ever changed. |
| "Can a receipt be bound to a generation without storing the generation's vocabulary value?" | Yes, trivially: read the value from the generation record that is already selected. This is OD-5, an implementation defect, not an encoding problem. |
| "Do two archives with identical content and identical generation digests need distinct identifiers?" | A contract question, not an algorithmic one. Answer it before changing the format (see §2.1 (i)); identical commitments for identical content are not a weakness. |

## 6. Conclusion

No guarantee other than E5 is fully verified. E5 is VERIFIED by the ENG-002
repair; OD-5 was a class A defect through the supported API and is repaired.
E1, E2, E3, E4, E6, E7 and E8 are PARTIAL, and the reason is written into each
entry rather than averaged away. Every remedy is a known
mechanism applied incompletely, a missing test, or missing recovery semantics;
none requires a new theorem, complexity bound or mechanism. Nothing in this audit
supports a new algorithm, and no such claim is made.

The three possible contributions stay separate: an original algorithm is **not**
supported; an original integrated engineering artifact is **possible**, and is the
thing this Stage 0 record is evidence about; an independently reproducible
guarantee record is **not yet achieved**, and is the development objective behind
ENG-007.
