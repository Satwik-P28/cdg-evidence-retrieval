# CDG-ENG-001 — Response to independent review round 1

> **Superseded on classification by review round 2.** This file is kept as the
> record of what round 1 changed. Where it says E1 or E4 is VERIFIED, the current
> classification is PARTIAL (`guarantee-matrix.json`, schema 3). Round 2 is
> answered in `independent-audit-findings.md` and `proposed-assignments.md`.

Reviewed head: `f84aa0423fcc5b64ea2979926f358e3516c42544`
Reviewed tree: `9b9b588dfbb5590103cdc53832020a764b7c4578`
Outcome: CHANGES REQUIRED (B1–B5). OD-1 accepted, category B confirmed, no
category D question.

This response is documentation only. No production file, schema, test or
execution changed. The characterisation test and the original evidence files are
preserved unchanged; one previously uncommitted raw log is added.

## B1 — Fault model and classifications were inconsistent

**Correction.** `fault-model.md` §1 now separates three operation classes: C0
normal supported operation; C1 inconsistent metadata without recomputing
commitments (in scope); C2 coordinated malicious rewriting (out of scope). The
old exclusion of OD-1 as "no manifest signing" is removed and labelled as the
error it was. OD-1 is recorded as a violation of the broader revision-binding
invariant under C1, and as a new supported failure F10.

- E1: VERIFIED for C0, with an explicit limit to uncorrupted manifest bindings,
  and a statement that the immutable object is the generation summary, not the
  revision-record set.
- E4: VERIFIED for valid bindings, with an explicit limit and the OD-1
  counterexample written into the matrix entry.
- E7: PARTIAL, with a `violated_sub_invariant` field naming revision-record
  binding.
- `decision.md` §1 and `integrity-contract.md` §2 carry the same limits.

The review's distinction is preserved everywhere: the receipt rejects the changed
binding, so it is not shown to verify incorrectly; the defect is that ordinary
retrieval accepts it.

## B2 — Receipt-log truncation was overstated

**Correction.** F7 is narrowed to edited bodies, broken links, reordering, and
removal or alteration of an intermediate record. Complete-suffix deletion is
explicitly excluded (fault model exclusion 9) until an independently retained
receipt id or a published head exists. E5's limitation and `integrity-contract.md`
§2 (E5) say the same, and OD-3 in `algorithmic-gap-audit.md` §4 now states the
limit of a head-in-manifest remedy: receipts issued between two generation
commits stay uncovered without their own publication contract. No claim is made
that binding a head solves suffix deletion.

## B3 — Reproduction record was incomplete

**Correction.**

- `evidence/reproduce-run.log` exists and is now committed. It was never
  missing from the machine; it was excluded by the repository's `*.log` ignore
  rule and so never entered the commit. It is force-added with
  `git add -f`. It is byte-identical to the file written during the run
  (`/tmp/repro.log`, SHA-256 `78822b1c6c6f0b1042317c73c8f8eba413d1146ba51c48fe21741dbcbf9452fd`).
- The `8.8 s` figure is withdrawn. The only retained timing is the artifact's
  `Ran 177 tests in 7.010s`; `8.8 s` came from a different invocation and no
  retained output backs it. `evidence-audit.md` §4 says this.
- `evidence-audit.md` §4.1 is new: a per-artifact table of complete raw output
  versus compact summary. It records that the no-native artifact kept only
  counts (no failing test identities or tracebacks), that the 26-test and
  61-test runs have no raw output at all, and that the reproduction report is a
  compact extract of a 740,568-byte report.
- The dirty-worktree line in the report is disclosed in README §4, matrix E8,
  evidence-audit §5 and `integrity-contract.md` §2 (E8).
- E8 is now PARTIAL.

No run was repeated. The correction adds no execution, consistent with the
review's instruction.

## B4 — Proposed revision root overlooked existing mutation paths

**Correction.** `algorithmic-gap-audit.md` §2.1 replaces the four-point sketch
with a full specification:

- complete canonical revision identity, including `document_id`, the
  document-level `reference` that `_record_json` does not carry, and `language`;
- generation-prefix membership by `seq <= max_seq(g)`, not by the `generation`
  field;
- per-generation `commitment_schema`, so schema-1 digests and receipt ids stay
  byte-identical;
- explicit rules for `source_map_sha256`, the one field
  `_bind_legacy_source_mappings()` mutates, including that it is called from
  `commit_generation()` before `_write_manifest()`. Committed records are frozen;
  a legacy binding publishes its own generation; an unrelated commit may not
  mutate an already-committed record as a side effect;
- frozen versus versioned records, and the distinction between a root over
  "current records" and one over "records as published";
- validation and publication ordering;
- the tests a future repair must add.

A flat hash over a canonical list is specified. No Merkle tree is proposed.

## B5 — Unconditional schema bump would break historical access

**Correction.** The unconditional `SCHEMA = 2` refusal is removed.
`algorithmic-gap-audit.md` §2.1 (g) specifies a versioned compatibility path:
schema-1 archives stay readable through a supported legacy path with the
original digest formula and a weaker reported binding; existing receipt ids and
generation commitments are unchanged; migration is explicit, non-destructive,
separately tested, and appends a generation rather than rewriting history;
historical integrity claims are never retroactively upgraded; a failed migration
leaves the original archive readable. `decision.md` §6 lists the same conditions
as prerequisites for any future authorisation.

## What stays the same

- `test_cross_component_evidence_binding.py` is unchanged, including the
  characterisation test. It is not inverted.
- The retained evidence files are unchanged, except that the log is now present
  in the commit.
- OD-1 remains a recorded defect, not a repair. No code, schema, budget or
  experiment moved.

## Superseded by review round 3

Two bullets above describe rules that review round 3 replaced, so they are
history, not current specification. Prefix membership is no longer taken over
"every document record whose revisions all have seq <= max_seq(g)";
`algorithmic-gap-audit.md` §2.1 (b) now defines the root over each document's
committed revision prefix, with historical `reference` and order derived from
that prefix. A legacy binding no longer "publishes its own generation" by
rewriting committed records; §2.1 (d) and (e) now require committed metadata to
stay immutable and leave the concrete binding representation unresolved for
ENG-003 design approval. The ENG-002 acceptance list was also refined in review
round 3: clean-log and legacy-defect fixtures are separated, and a
demonstrated regression against the pre-repair source is required.
