# CDG-ENG-001 — Fault model and trust assumptions

This is the bounded fault model under which the guarantees in
`integrity-contract.md` are claimed. Anything outside this list is not covered,
and the guarantee matrix says so per entry.

Revision notes. Round 1: the earlier version treated OD-1 as outside the fault
model because the manifest is unsigned. That was wrong: accidental metadata
inconsistency and an adversary who can rewrite every commitment are different
failure models, and a generation commitment can detect the first without
defending against the second. Round 2 adds the failures reported by the
independent audit: F11 (receipt issuance binds the current vocabulary), F12
(load-before-lock ordering, an inspected risk) and F13 (partial receipt tail,
an availability limitation). Round 2 also widens F10 from one field to the whole
uncommitted metadata set.

## 1. Operation classes

| Class | Operation | In scope? | What is assumed |
| --- | --- | --- | --- |
| **C0** | Normal archive operation through the supported APIs, one writer | Yes | The manifest is written only by `Engine.commit_generation` / `_write_manifest` |
| **C1** | Inconsistent metadata: one or more bytes in `manifest.json` are wrong, and the commitments that would cover them are **not** recomputed | Yes | The stored generation digests, vocabulary digests and file digests are left as published |
| **C2** | Coordinated malicious rewriting: the actor edits the archive **and** recomputes every digest, receipt and commitment it can reach | No | Excluded. Detecting this needs signatures or an external anchor, which CDG does not claim (`docs/consolidation/engineering-capabilities.md`, "no manifest signing") |

C1 is the class that matters for OD-1. Under C1 the generation digest is still
the published one, so any field it covers cannot change unnoticed. Under C1 a
field it does **not** cover can change unnoticed. That is a detectable-by-design
gap in the commitment, not a signature problem.

V1 (F11) is different again: it is **C0**. It needs no corruption and no edit. It
is an ordinary API call that produces a receipt which the engine itself will
reject.

## 1.1 Supported failures

| # | Failure | Class | Covered by | Mechanism |
| --- | --- | --- | --- | --- |
| F1 | Process termination during a commit (for example `os._exit`, kill, or an exception raised by the publication step) | C0 | E6 | Content-addressed blobs are installed before the manifest is replaced; `manifest.json` is replaced atomically (`write` to `manifest.json.tmp`, `fsync`, `os.replace`, directory `fsync`); generation sequence is rebuilt from the manifest only |
| F2 | Interrupted append to an append-only pack (`sources.pack`, `source_frames.pack`, `source_index.bin`) | C0 | E2, E6 | A trailing record that no committed revision references is ignored on read and truncated on a writable open; a referenced record is never forgiven |
| F3 | Bit corruption inside a stored source payload | C0, C1 | E2, E7 | SHA-256 of the payload is recomputed on every read; a referenced payload that fails is a `CorruptionError` |
| F4 | Bit corruption inside a positional frame or a compressed frame payload | C0, C1 | E4, E7 | Frame digest is recomputed after decompression; compressed payload digest is checked before decompression |
| F5 | Corruption of a vocabulary snapshot or of the `vocab` fields in the manifest | C0, C1 | E1, E5, E7 | Snapshot file name is its digest; generation record pins the vocabulary prefix digest and count |
| F6 | Corruption of the manifest's generation summary (generation digests, `max_seq`, `active`, `current_generation` bounds, revision-to-generation ordering) | C0, C1 | E1, E7 | Recomputed on load; mismatch is a `CorruptionError` |
| F7 | Edited receipt body; broken `prev` link; reordering; removal or alteration of an intermediate receipt record; a record whose id does not match its body | C0, C1 | E5 | Per-receipt digest, `prev` chain, structure validation, and full semantic recomputation at verify time |
| F8 | Stale or wrong-generation evidence request | C0 | E5 | Receipt generation must exist, match its digest, and its scope must select exactly the recorded revisions |
| F9 | Two writer processes on one archive root | C0 | E6 (partial) | POSIX `flock` with `LOCK_NB`; the second writer fails fast |
| F10 | Inconsistent manifest metadata outside the generation digest: revision identity, `seq`, `generation`, source / source-map / frame / shared digests, `n_tokens`, deletion state, `language`, the document-level `reference` field, and record order | C1 | E1, E4, E7 (partial — see below) | No mechanism covers these fields. These fields are not comprehensively bound by the generation commitment. Some inconsistent edits may pass structural validation. A source-only rebinding is refused before any span is served: opening re-checks the whole-source digest of every source a live revision names, and the first read of a revision compares its token texts and byte spans with what the declared tokenizer produces for those bytes. That comparison is a consistency test between the record's own fields, not a commitment, so two edits pass it and are recorded as accepted limits with tests: one that points the record at another revision's existing source, frame and token count, which then serves that revision's span, and one that names a source equal to the original after NFKC and casefold, which serves the new bytes. Other field-level acceptance cases have not been exhaustively tested. `Engine._generation_digest` binds only `gid`, sorted `active`, `max_seq` and vocabulary identity, so an inconsistent edit it does not cover is not committed by the generation digest. Recorded as OD-1 |
| F11 | Receipt issued for a historical generation after the vocabulary grew | C0 | E5 (**repaired**) | **Annotation, 2026-12-13, on top of `7b89694`.** A mechanism now covers it: `Engine._issue_receipt` writes the selected generation's vocabulary-prefix digest, which is the digest `Engine.verify_receipt` compares against, so a receipt issued for a historical generation verifies (ENG-002, merged at `000b276`). Before the repair, `_issue_receipt` wrote the engine's current vocabulary digest; the receipt was issued successfully and then failed its own verification, and `verify_all_receipts()` failed on that record. Reported by the independent audit, mechanism confirmed by source inspection, repair covered by `engineering/cdg-eng-002`. Recorded as V1, repaired |
| F12 | Two writers that both load the manifest before either acquires the writer lock | C0 | E6 (partial) | Inspected risk only. The lock is acquired after the load, so both writers can base their work on the same state; no deterministic interleaving establishes incorrect published state, and none was attempted. Recorded as V3, assigned to ENG-004 as an investigation |
| F13 | Interrupted append leaves a partial trailing receipt record | C0 | E5, E7 (limit) | The chain rejects the incomplete tail, so the log becomes unverifiable from that point. This is an availability and recovery limitation, not an integrity violation, because no recovery behaviour is declared. Recorded as V4, assigned to ENG-005 |

### F7 is narrower than "receipt-log truncation"

F7 now names what a hash chain can actually establish. A `prev` chain plus
per-record digests detects:

- an edited body, because the record id is its digest;
- a broken link, because `prev` must equal the previous record id;
- a reordering, because the links then disagree;
- removal or alteration of an **intermediate** record, because the follower's
  `prev` no longer matches the preceding record.

F7 does **not** detect deletion of a whole contiguous suffix of valid records.
The remaining prefix is internally consistent, and the chain has no independent
idea of what its tail should be. Detecting that needs an independently retained
expected receipt id, or a committed head plus a rule for when the head is
published. The head-in-manifest pattern alone does not close the window between
two generation commits, so it is not offered here as a repair for F7 (OD-3 in
`algorithmic-gap-audit.md`).

## 2. Trust assumptions

- **T1 — The manifest's structural consistency is checked; its authorship is
  not.** No signature, MAC or key is involved. Under C0 the manifest is written
  only by the engine. Under C1 the reader still trusts the digests that are
  present in the file, and detects exactly the fields those digests cover. Under
  C2 the reader trusts whatever a writer with full knowledge of the format
  produces. This is the documented position (`docs/consolidation/
  engineering-capabilities.md`: "no manifest signing"; receipts are "a
  consistency commitment, not a signature").
- **T2 — The operator is one writer.** No multi-writer, distributed or
  cross-process cache coherence is claimed. The writer lock is acquired after the
  manifest is loaded (F12, V3), so this assumption is load-bearing and is an
  inspected risk, not a tested property.
- **T3 — The filesystem honours `fsync` / `os.replace` ordering.** Power-loss
  durability is not demonstrated; only process interruption is.
- **T4 — One deployment.** The archive is read by the same code version; a
  tokenizer or schema change is refused (`SchemaError`), not migrated. Any future
  schema change must keep older archives readable; see
  `algorithmic-gap-audit.md` §2 (g).
- **T5 — Byte identity is not semantic truth.** Nothing here claims that the
  evidence supports an answer, only that the bytes are the bytes.

## 3. Exclusions (explicitly out of scope)

1. **Coordinated malicious rewriting (C2).** An actor who edits the archive and
   recomputes every commitment it reaches is outside the model. This is the only
   case excluded because of the missing signatures.
2. **Power loss, torn sector writes and storage-device failures.** Only process
   termination and interrupted appends are modelled.
3. **Multi-writer concurrency, leases, distributed archives, garbage collection
   of orphan blobs.**
4. **Cryptographic authenticity or origin.** Receipts contain hashes but are not
   signed; they prove internal consistency, not origin.
5. **Denial of service, resource exhaustion, adversarial inputs beyond the
   declared limits** (`Limits` in `cdg/model.py`).
6. **Semantic entailment, answer correctness, ranking quality, latency or
   throughput claims.**
7. **Compressed modes without `zstandard`.** The optional dependency is
   required; the store raises `MissingDependency` rather than substituting a
   codec, so E3 is vacuous in that environment.
8. **Reproduction of the research record** (`research/`, `experiments/`). This
   stage touches only `cdg/` behaviour and the evidence in this directory.
9. **Complete-suffix deletion of the receipt log** (see F7). Out of scope until
   an independent expected head exists.
10. **Recovery from an interrupted receipt append** (F13). No recovery semantics
    are declared, so an incomplete tail is an availability limitation, not a
    violated integrity claim.
11. **A second writer that reaches the lock after both writers have loaded**
    (F12). The single-writer assumption T2 covers it; the ordering is a recorded
    risk, not a claimed defect.

## 4. What a counterexample looks like

A counterexample is valid if it uses a single writer, ordinary Python calls, and
one of the failures F1–F13. The construction matters, because it decides which
class the counterexample belongs to:

- a counterexample that changes a byte covered by a stored commitment, without
  recomputing it, is a **C1** failure. If a guarantee claims to cover it, the
  guarantee is violated;
- a counterexample that changes a byte **not** covered by any stored commitment,
  without recomputing anything, is also **C1**. If the guarantee claims to cover
  that field, the guarantee is violated. OD-1 is exactly this case, including the
  two rebindings that keep the record self-consistent and are accepted (F10), and
  the earlier version of this file wrongly filed it under C2;
- a counterexample that uses only supported calls, with no corrupted byte and
  no edited manifest, is **C0**. If it shows a claimed guarantee failing, that
  guarantee is violated. V1 was this case: a receipt was issued successfully and
  then failed to verify. The mechanism is repaired at `000b276` (annotation in
  §1.1, F11), so V1 now stands as the historical example the rule was written for.
- a counterexample that rewrites the manifest and recomputes every digest is
  **C2**, and demonstrates a documented non-capability, not a violation.
