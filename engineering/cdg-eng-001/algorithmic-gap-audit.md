# CDG-ENG-001 — Algorithmic gap audit

Stage 0 classification of every limitation this audit found, and an explicit
attempt to reduce each one to known results before calling it algorithmic.

Classes: **A** existing implementation defect; **B** known algorithm or data
structure applied incorrectly or incompletely; **C** missing engineering
integration; **D** potentially unresolved algorithmic problem.

Revision note (review round 1): OD-1 is now recorded as a violation of the
broader revision-binding invariant under fault class C1 (inconsistent metadata,
commitments not recomputed), not as an absence of manifest signing. §2 also
corrects the proposed repair: the earlier draft omitted fields, overlooked
`_bind_legacy_source_mappings()`, and proposed an unconditional schema bump that
would make existing archives unreadable.

## 1. Summary

| Finding | Guarantee | Class | Algorithmic? |
| --- | --- | --- | --- |
| OD-1 — the manifest does not authenticate its per-revision records | E7 (and the E1/E4 limits) | **B** | No |
| OD-2 — no five-stage crash injection for `cdg/engine.py` | E6 | **C** | No |
| OD-3 — the receipt log has no independent expected tail | E5 (limit) | **B** | No |
| OD-4 — a missing frame is unrecoverable | E2 (limit) | **A** (by design) | No |

**No category D finding exists.** The audit is negative on algorithmic novelty,
which the mission states is an acceptable outcome.

## 2. OD-1 — manifest does not authenticate revision records

**Statement.** `Engine._generation_digest` covers `gid`, sorted `active`,
`max_seq`, `vocab_sha256` and `vocab_count`. It does not cover `documents` or any
revision record, and it does not cover the document-level `reference` field.
`Engine._load` validates revision records structurally and
`_check_source_references` requires each live revision's source to be present
with a matching mapping digest, but neither checks that the `source_sha256` in a
revision record is the source that revision was published with.

**Observed behaviour** (`test_rebinding_a_revision_source_is_caught_by_the_receipt_only`):

1. generation 1 holds `alpha/a1 = "red green blue green"` and
   `beta/b1 = "green green"`; one receipt for `green` is issued;
2. generation 2 commits a replacement `alpha/a2 = "blue red"` and a deletion
   `beta/b2`;
3. `manifest.json` is edited so that `alpha/a1` names `a2`'s `source_sha256`, and
   no commitment in the file is recomputed;
4. the archive opens with no error; `verify_receipt` rejects the old receipt
   with `StaleEvidenceError` ("source digest changed"); an ordinary
   `find_matches` still returns the recorded spans `(4, 9)` and `(15, 20)`,
   while `source_bytes` now returns `b"blue red"`, and those spans no longer
   slice to the phrase.

**What this establishes, and what it does not.**

- The historical receipt is **not** shown to verify incorrectly. It rejects the
  changed binding, which is correct behaviour.
- The defect is that **ordinary historical retrieval accepts** the inconsistent
  binding: a query returns certified-looking spans for the wrong bytes.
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

**(a) Canonical revision identity.** For a revision record `r`:

```
R(r) = SHA-256(canonical_json({
  "document_id",          # outer key in manifest.documents
  "document_reference",   # the document-level "reference" field
  "revision_id", "seq", "generation",
  "source_sha256", "source_map_sha256",
  "frame_sha256", "shared_sha256",
  "n_tokens", "deleted", "language"
}))
```

The field set is exactly the fields `Engine._record_json` writes, plus
`document_id` and the document-level `reference`, which the earlier draft
omitted. `language` is included because `_record_json` writes it; a record that
carries it and leaves it out of the commitment would repeat OD-1 on a different
field. Absent values are committed as JSON `null`, not dropped, so field
presence cannot be used to change the identity. The canonicaliser is the one the
generation digest already uses. Adding, removing or reordering a field requires a
new commitment schema.

**(b) Generation-prefix membership.** For generation `g`:

```
revisions_root(g) = SHA-256(canonical_json(
    sorted([R(r) for r in records if r["seq"] <= max_seq(g)], key=(document_id, revision_id))
))
```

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
schema.

**(d) Mutable and legacy metadata.** `source_map_sha256` is the one record field
that is mutated after creation: `_bind_legacy_source_mappings()` fills it in for
pre-digest compressed records, and that method is called both by
`migrate_legacy_source_mappings()` and inside `commit_generation()` before
`_write_manifest()`. Rules for the repair:

1. a record with `seq <= max_seq(g)` for any published generation is never
   mutated in place;
2. binding a legacy mapping must publish a new generation whose root commits the
   now-bound records. The binding happens before that generation's root is
   computed, so the new commitment describes the new state;
3. `_bind_legacy_source_mappings()` must not run as a side effect of an unrelated
   commit when it would change a record already committed by an earlier
   generation. It either binds pending records only or refuses and requires an
   explicit binding generation;
4. a schema-1 generation keeps `revisions_root = null` and makes no claim about
   revision binding. A root computed today is a commitment to the current state
   of the records; it does not prove that the records were historically correct.

**(e) Frozen versus versioned.** Committed revision records are frozen: `seq` is
assigned at `add_revision`/`add_deletion`, `generation` is assigned at
publication and never rewritten afterwards, and any later change to metadata is
published as a new generation with its own `binding_epoch`/root, not as an
in-place edit. If such a versioned update ever becomes necessary, it must be
specified with its own commitment, because a root over "current records" and a
root over "records as published" answer different questions.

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
earlier root unchanged); a legacy-binding test (binding is published as its own
generation and leaves the earlier root unchanged); a migration-failure test
(interrupted migration leaves the schema-1 archive readable); and a schema-1 read
test through the compatibility path.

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

## 5. Questions that looked algorithmic and are not

| Candidate question | Reduction |
| --- | --- |
| "Can span↔source agreement be checked without re-tokenising every source?" | Store the digest of the pair `(source_sha256, frame_sha256)` in the authenticated manifest. The frame already contains span offsets and `n_tokens`; the pair digest makes the binding tamper-evident without a second tokenisation pass. Known technique. |
| "Is there a cheaper bounded-decode layout than one frame per span?" | This is a storage/latency trade-off already measured in the research record (R29, R103, R148–R151) and not reopened here. No new bound is proposed. |
| "Can a deletion compact the source store safely?" | Garbage collection with reference counting; known engineering, explicitly out of scope (no lease-aware collection is claimed). |
| "Is an incremental (append-only) revision commitment needed?" | No. The manifest is rewritten in full per commit, so a flat hash over the canonical list is enough; persistent Merkle structures would be available if that ever changed. |

## 6. Conclusion

The end-to-end contract holds within the declared fault model for E1–E5 under C0,
with E1, E4, E5 carrying explicit classification limits, E6 and E7 PARTIAL, E7
recording a violated sub-invariant (revision-record binding, OD-1) under C1, and
E8 PARTIAL pending clean-checkout evidence. Every remedy found is a known
mechanism applied incompletely. Nothing in this audit supports a new algorithm,
and no such claim is made.
