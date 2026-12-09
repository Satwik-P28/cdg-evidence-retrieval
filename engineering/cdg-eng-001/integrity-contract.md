# CDG-ENG-001 — Evidence integrity contract

Stage 0 contract. This document states the properties the implementation is
supposed to have, precisely enough that a test can refute them. It is a contract
for the code in `cdg/` at the pinned commit, not for the research record.

## 0. Operation classes

Every guarantee below is claimed against a named operation class
(`fault-model.md` §1):

- **C0** — normal operation through the supported APIs, one writer.
- **C1** — inconsistent metadata: bytes in `manifest.json` are wrong and the
  commitments that would cover them are **not** recomputed. In scope.
- **C2** — coordinated malicious rewriting: the actor edits the archive **and**
  recomputes every commitment it can reach. Out of scope.

C1 and C2 are different failure models. The absence of signatures rules out C2;
it does not rule out C1. Where a guarantee is limited to uncorrupted manifest
bindings, it is limited against C1, and the limit is written into the guarantee.

## 1. Objects

An archive is a directory containing `manifest.json`, `sources.pack` or
`source_frames.pack` + `source_index.bin`, `frames/`, `shared/`, `vocab/`,
`receipts.log` and `LOCK`.

- **Generation** `g`: a manifest record
  `(gid=g, created_ns, max_seq, active, vocab_sha256, vocab_count, digest)`,
  where `active` maps document id to the revision live at `g`, and
  `digest = SHA-256(canonical JSON of gid, sorted active, max_seq, vocab_sha256,
  vocab_count)`. Generations are dense, ordered and append-only.
- **Revision** `r = (document_id, revision_id, seq, generation, source_sha256,
  frame_sha256, n_tokens, deleted)`. A revision is *committed* when its `seq` is
  at or below some generation's `max_seq`. A tombstone revision has
  `deleted = true` and no source or frame digest.
- **Source bytes** of a live revision: the byte string whose SHA-256 is
  `source_sha256`.
- **Byte span**: a half-open range `[start, end)` of source bytes.
- **Scope**: `active(g)`, `all_history(g)` or `revision_range(start, end)`.
- **Receipt** `R = (schema, receipt_id, prev, body)` with
  `receipt_id = SHA-256(canonical JSON of body)` and `body = (schema, engine,
  generation, generation_digest, scope, phrase, phrase_tokens, tokenizer,
  vocab_sha256, results, total_count, issued_ns)`. Each result entry is
  `(document_id, revision_id, count, byte_spans_sha256, source_sha256,
  frame_sha256)`.
- **Phrase count** of token sequence `T` and phrase tokens `P`, `|P| = m > 0`:
  `count(T, P) = |{ i : T[i : i+m] = P }|`, overlaps included.

## 2. Guarantees

### E1 — Committed generation immutability

For every committed `g` and every reader open on the same archive:
`select(scope, g)` is a function of the archive bytes at the moment `g` was
published and does not change when later generations commit. A pinned
`GenerationView` never observes a later generation.

Checkable form: a view taken at `g` returns identical revisions, counts and
spans after a later commit and after a reopen.

**Limit (C1).** The immutable object is the generation summary — `gid`, `active`,
`max_seq`, vocabulary identity and the digest over them. The per-revision records
inside `documents` are not bound by any commitment, so a C1 edit to a revision
record changes what a query returns without changing the generation digest. E1 is
claimed for C0 and for C1 edits to bound fields only; the revision-record limit is
OD-1.

### E2 — Byte-exact source reconstruction

For every committed live revision `r`, `source_bytes(r.source_sha256) = b` with
`SHA-256(b) = r.source_sha256`. No transcoding, normalisation or truncation is
permitted. A reconstruction that fails its digest must raise, never return.

### E3 — Bounded decoding of independently compressed frames

In `source_mode` `whole` / `fixed` / `cdc`, every source is stored as
independently compressed Zstandard frames with a checksummed frame map. A read
of span `[start, end)` verifies the compressed digest of every frame it touches
and the raw digest of every decompressed frame, and touches only frames that
cover the span. `whole` mode is exempt from the span bound by design: it
decompresses the entire source.

Checkable form (`fixed`, 512-byte frames): a 10-byte span of a 40,960-byte
source reports at most two frames read, under 1024 bytes decompressed and under
half the source read.

### E4 — Oracle-equivalent lexical counts and byte spans

For every revision and phrase, the engine's count equals the definition in §1,
and the returned spans are exactly the byte ranges of the matched token runs,
where tokenisation is the declared `cdg-word-v1` tokenizer. Equivalence is
checked against `cdg.oracle`, a second tokenizer implementation plus brute-force
counting, and against a native FTS5 positional index.

**Limit (C1).** The property is stated for the source that the revision record
names. It does not authenticate that the named source is the revision's original
source. The recorded counterexample (`test_rebinding_a_revision_source_is_caught_by_the_receipt_only`)
edits the record so that `alpha/a1` names `a2`'s digest, recomputes nothing, and
observes `find_matches` returning the old spans while `source_bytes` returns
`b"blue red"`; the spans no longer slice the phrase, and the oracle agrees with
the wrong bytes. This is OD-1 and it is outside E4's qualified scope.

### E5 — Historical receipt replay after subsequent commits

After any number of later commits, `verify_receipt(R)` for a receipt issued at
`g` must:

1. find generation `g` and check `generation_digest` and `vocab_sha256` against
   the generation record and the vocabulary prefix;
2. re-tokenise the phrase and require the recorded tokens;
3. recompute the result set from the pinned scope — not from the receipt's own
   entries — so that omissions, duplicates and out-of-scope revisions are
   refused;
4. require `count`, `byte_spans_sha256`, `source_sha256` and `frame_sha256` of
   every entry to agree with the recomputation and the revision record;
5. reconstruct each entry's source bytes and verify their digest.

Receipts are **consistency commitments, not signatures**. Anyone who can write
the archive can write a new receipt log.

**Log coverage (narrowed).** The `prev` chain plus per-record digests detects an
edited body, a broken link, a reordering, and removal or alteration of an
intermediate record. It does **not** detect deletion of a whole contiguous suffix
of valid records: the remaining prefix is internally consistent and the chain has
no independent expected tail. Detecting that needs an independently retained
receipt id or a published head commitment, and neither exists (OD-3). A head
committed per generation would still leave the receipts issued between two
commits uncovered; that needs its own publication contract. E5 makes no claim
about suffix deletion, and a receipt that rejects a C1 rebinding is correct
behaviour, not a failure.

### E6 — Atomic publication under the declared interruption model

A commit either publishes generation `g+1` in full or leaves generation `g`
authoritative. Readers see only committed generations. An interrupted append
leaves an unreferenced tail, never a partially visible generation. See
`fault-model.md`.

### E7 — Detection of relevant source, index and manifest corruption

Corruption of a referenced source payload, of a frame, of the compressed frame
map, of a vocabulary snapshot, or of a manifest field that the manifest itself
authenticates (generation digest, vocabulary digest and prefix, active map,
reference revision) must raise `CorruptionError` / `SchemaError` and must not be
served as evidence.

The manifest does **not** authenticate its own per-revision records: only the
generation summary, vocabulary identity and structural consistency are checked.

**Violated sub-invariant (C1).** Revision-record binding is violated. A C1 edit
that points a live revision at another committed source digest passes every
open-time check, because `_generation_digest` does not cover revision records and
`_check_source_references` only requires each named source to exist with a
matching mapping digest. Only `verify_receipt` rejects it, because the receipt
embeds the source digest. This is OD-1 in `algorithmic-gap-audit.md`; it is why E7
is PARTIAL rather than VERIFIED, and why the broader invariant is called violated
under C1. Detection of a C2 writer is not claimed.

### E8 — Clean-checkout reproduction

The committed evidence in this directory must be reproducible from the pinned
commit with the documented commands, in a clean worktree, with no uncommitted
state and no data acquisition. See `README.md` §4.

**Status: PARTIAL.** The retained run happened in the author's working tree with
the untracked `engineering/cdg-eng-001/` directory present, and its own report
records `90edf144… (dirty worktree)`. No fresh-clone run is retained, so the
clean-checkout form of this guarantee is not demonstrated. The documented entry
point itself ran successfully: exit 0, 9/9 required checks, 19 figures
reproduced, one permitted omission.

## 3. The selected cross-component invariant

**CV-1.** For a receipt `R` issued at generation `g` for phrase `P`, and for
every result entry `(document_id, revision_id)` and every span `(start, end)` it
certifies:

1. `R` still verifies at `g` after later generations commit a replacement and a
   deletion, and after the archive is reopened read-only;
2. the entry's revision is still the revision the pinned scope selects at `g`,
   and its `source_sha256` and `frame_sha256` are unchanged;
3. `b = source_bytes(source_sha256)` hash-verifies and equals the original
   source bytes;
4. `tokenize(b[start:end]) = phrase_tokens`, checked with the independent oracle;
5. `count` equals the oracle count on `b`.

CV-1 is the only invariant in this stage with new executable evidence; it is
tested by `test_cross_component_evidence_binding.py` (three cases). It joins E1,
E2, E4, E5 and E7. It is not satisfied by the union of the existing suites: no
existing test verifies a receipt's spans against independently reconstructed
source bytes after a later-generation replacement, a deletion and a reopen.
