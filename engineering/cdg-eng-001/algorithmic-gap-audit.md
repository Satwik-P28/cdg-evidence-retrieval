# CDG-ENG-001 — Algorithmic gap audit

Stage 0 classification of every limitation this audit found, and an explicit
attempt to reduce each one to known results before calling it algorithmic.

Classes: **A** existing implementation defect; **B** known algorithm or data
structure applied incorrectly or incompletely; **C** missing engineering
integration; **D** potentially unresolved algorithmic problem.

## 1. Summary

| Finding | Guarantee | Class | Algorithmic? |
| --- | --- | --- | --- |
| OD-1 — the manifest does not authenticate its per-revision records | E7 | **B** | No |
| OD-2 — no five-stage crash injection for `cdg/engine.py` | E6 | **C** | No |
| OD-3 — the receipt log is not bound to the manifest | E5 (limit) | **B** | No |
| OD-4 — a missing frame is unrecoverable | E2 (limit) | **A** (by design) | No |

**No category D finding exists.** The audit is negative on algorithmic novelty,
which the mission states is an acceptable outcome.

## 2. OD-1 — manifest does not authenticate revision records

**Statement.** `Engine._generation_digest` covers `gid`, sorted `active`,
`max_seq`, `vocab_sha256` and `vocab_count`. It does not cover `documents` or any
revision record. `Engine._load` validates revision records structurally and
requires each live revision's source to exist, but it never checks that the
`source_sha256` stored in a revision record is the source the frame was built
from.

**Observed behaviour** (`test_rebinding_a_revision_source_is_caught_by_the_receipt_only`):

1. generation 1 holds `alpha/a1 = "red green blue green"` and
   `beta/b1 = "green green"`; one receipt for `green` is issued;
2. generation 2 commits a replacement `alpha/a2 = "blue red"` and a deletion
   `beta/b2`;
3. the manifest is edited so that `alpha/a1` names `a2`'s `source_sha256`;
4. the archive opens with no error; `verify_receipt` rejects the old receipt
   with `StaleEvidenceError` ("source digest changed"); an ordinary
   `find_matches` still returns the recorded spans `(4, 9)` and `(15, 20)`,
   while `source_bytes` now returns `b"blue red"`, and those spans no longer
   slice to the phrase.

So the receipt path is sound, and the unverified query path is not. There is no
silent corruption of a *claimed* guarantee, because the documented position is
that the manifest is not signed (`docs/consolidation/engineering-capabilities.md`,
deliberate non-capabilities: "no manifest signing"). The gap is that the
manifest authenticates its own summary but not its own rows — an asymmetry
inside one artifact.

**Class B.** The mechanism needed here already exists in the same file: a digest
over a canonical record set. Two existing patterns in this codebase achieve the
same effect elsewhere: the generation digest over the active map, and the
source-store/compressed-store digests over every frame and mapping.

**Reduction attempt.**

- *Claim needed:* for any manifest accepted at open, the revision records are
  the records that were published, or the open fails.
- *Known result that gives it:* a hash-tree root over the sorted record list,
  stored in the generation record and recomputed on load. This is Merkle's
  hash-tree construction applied to a flat list, the same construction git uses
  for trees and Certificate Transparency for logs. Cost: O(number of revisions)
  extra hashing per generation, O(1) extra fields per generation record.
- *Reduction:* succeeds. Extending `_generation_digest` with
  `revisions_root = SHA-256(canonical sorted list of per-revision digests)` is
  the direct application. No new invariant, no new bound, no new problem.
- *Where a derivation would fail:* only if the manifest had to be authenticated
  *without* being rewritten at each commit (incremental authentication of an
  append-only list). That is the classic append-only authenticated log, also
  known (persistent Merkle trees, history trees). CDG rewrites the whole
  manifest per commit, so even this is not needed here.

**Proposed repair scope — not executed, needs separate approval.**

1. Add `revisions_root` to the generation record and to
   `Engine._generation_digest`, over the canonical digest list of every
   revision with `seq <= max_seq`, sorted by `(document_id, revision_id)`, and
   including `seq`, `generation`, `source_sha256`, `source_map_sha256`,
   `frame_sha256`, `shared_sha256`, `n_tokens` and `deleted`.
2. Bump `SCHEMA` to 2. An older store must be refused with `SchemaError`, not
   silently upgraded, because a root computed at open time would authenticate
   nothing.
3. Invert `test_rebinding_a_revision_source_is_caught_by_the_receipt_only` into
   a rejection test at open, and add a negative control that a *consistent*
   manifest still loads.
4. Out of scope for the repair: signing, key management and any authenticity
   claim. A local writer can always rewrite a whole manifest consistently.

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

## 4. OD-3 — receipt log binding

**Statement.** `receipts.log` is authenticated by its own chain and each receipt
by its digest, but the log's position is not recorded in the manifest. Deleting
a whole suffix of the log is detected only if a caller expects a specific
receipt id. Truncating the *middle* is detected by the `prev` chain.

**Class B** — bind `receipts_head` and an entry count into the generation
record, using the same chain that already exists. Not a new problem; it is the
standard "head pointer in the authenticated state" pattern.

## 5. Questions that looked algorithmic and are not

| Candidate question | Reduction |
| --- | --- |
| "Can span↔source agreement be checked without re-tokenising every source?" | Store the digest of the pair `(source_sha256, frame_sha256)` in the authenticated manifest. The frame already contains span offsets and `n_tokens`; the pair digest makes the binding tamper-evident without a second tokenisation pass. Known technique. |
| "Is there a cheaper bounded-decode layout than one frame per span?" | This is a storage/latency trade-off already measured in the research record (R29, R103, R148–R151) and not reopened here. No new bound is proposed. |
| "Can a deletion compact the source store safely?" | Garbage collection with reference counting; known engineering, explicitly out of scope (no lease-aware collection is claimed). |

## 6. Conclusion

The end-to-end contract holds within the declared fault model for E1–E5 and E8,
with two partial entries (E6, E7) whose remedies are known engineering. Nothing
in this audit supports a new algorithm, and no such claim is made.
