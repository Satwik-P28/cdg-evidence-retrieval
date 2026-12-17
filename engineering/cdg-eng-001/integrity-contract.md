# CDG-ENG-001 — Evidence integrity contract

Stage 0 contract. This document states the properties the implementation is
supposed to have, precisely enough that a test can refute them. It is a contract
for the code in `cdg/` at the pinned commit, not for the research record.

Revision note (review round 2): the classifications now describe the system that
exists, including its failures. E5 is VERIFIED at `000b276`, where the ENG-002
repair is merged. Every other executable guarantee is PARTIAL, with the reason
written into the guarantee. Passing tests are not
treated as coverage.

## 0. Operation classes

Every guarantee below is claimed against a named operation class
(`fault-model.md` §1):

- **C0** — normal operation through the supported APIs, one writer.
- **C1** — inconsistent metadata: bytes in `manifest.json` are wrong and the
  commitments that would cover them are **not** recomputed. In scope.
- **C2** — coordinated malicious rewriting: the actor edits the archive **and**
  recomputes every commitment it can reach. Out of scope.

C1 and C2 are different failure models. The absence of signatures rules out C2;
it does not rule out C1. C0 includes ordinary calls that produce wrong state
without any corruption at all: that is the class of V1.

## 0.1 Three format identities

These are not interchangeable version numbers:

| Identity | Value at the pinned tree | What it covers |
| --- | --- | --- |
| manifest schema | `SCHEMA = 1` (`cdg/engine.py:114`) | manifest structure, generations, documents, vocabulary, source-store configuration |
| receipt body schema | `SCHEMA = 1` (`cdg/receipts.py:26`) | receipt fields, receipt id, `prev` chain; engine id `cdg-engine/1` |
| source and frame store format | none | no version field of its own; the layout is gated only by the manifest schema and the recorded `source_store` configuration |

A change to any one of them is a separate compatibility decision. Review round 1
finding B5 and review round 2 both depend on this distinction.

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
  source_map_sha256, frame_sha256, shared_sha256, n_tokens, deleted, language)`.
  A revision is *committed* when its `seq` is at or below some generation's
  `max_seq`. A tombstone revision has `deleted = true` and no source or frame
  digest. The document record separately carries `reference`, the first live
  revision, and the order in which revisions are written.
- **Source bytes** of a live revision: the byte string whose SHA-256 is
  `source_sha256`. Note that this definition says nothing about which revision the
  digest belongs to; binding that is OD-1.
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

### E1 — Committed generation immutability — PARTIAL

For every committed `g` and every reader open on the same archive:
`select(scope, g)` is a function of the archive bytes at the moment `g` was
published and does not change when later generations commit. A pinned
`GenerationView` never observes a later generation.

Checkable form: a view taken at `g` returns identical revisions, counts and
spans after a later commit and after a reopen.

**Why PARTIAL.** The immutable object is the generation summary: `gid`, `active`,
`max_seq`, vocabulary identity and the digest over them. Nothing binds the
revision records, the document-level `reference` field or the record order, so a
C1 edit to any of them changes what a query returns without changing the
generation digest (V2). The tested projection stability is real; the record-set
stability is not claimed.

### E2 — Byte-exact source reconstruction — PARTIAL

For every committed live revision `r`, `source_bytes(r.source_sha256) = b` with
`SHA-256(b) = r.source_sha256`. No transcoding, normalisation or truncation is
permitted. A reconstruction that fails its digest must raise, never return.

**Why PARTIAL.** The digest contract holds for every requested digest. It does not
establish that the digest belongs to the revision that names it, so "the
revision's original bytes" is not guaranteed after a C1 edit (V2). A missing
frame is also unrecoverable by design (OD-4).

### E3 — Bounded decoding of independently compressed frames — PARTIAL

In `source_mode` `whole` / `fixed` / `cdc`, every source is stored as
independently compressed Zstandard frames with a checksummed frame map. A read
of span `[start, end)` verifies the compressed digest of every frame it touches
and the raw digest of every decompressed frame, and touches only frames that
cover the span. `whole` mode is exempt from the span bound by design: it
decompresses the entire source.

Checkable form (`fixed`, 512-byte frames): a 10-byte span of a 40,960-byte
source reports at most two frames read, under 1024 bytes decompressed and under
half the source read.

**Why PARTIAL.** The bound is shown for one mode and one frame size, through
internal counters rather than device-level observation, and it is a per-span
frame-coverage bound, not a decode bound over a history. A span read explicitly
does not authenticate the whole source, and the store format has no independent
schema gate (§0.1).

### E4 — Oracle-equivalent lexical counts and byte spans — PARTIAL

For every revision and phrase, the engine's count equals the definition in §1,
and the returned spans are exactly the byte ranges of the matched token runs,
where tokenisation is the declared `cdg-word-v1` tokenizer. Equivalence is
checked against `cdg.oracle`, a second tokenizer implementation plus brute-force
counting, and against a native FTS5 positional index.

**Why PARTIAL.** The property is stated for the source that the revision record
names, and no commitment authenticates that the named source is the revision's
original source (V2). A source-only rebinding is refused before any span is
served: opening re-checks the whole-source digest of every source a live revision
names, and the first read of a revision compares its recorded token texts and
byte spans with what the declared tokenizer produces for those bytes. That
comparison is a consistency test between the record's own fields, not a
commitment, so three edits pass it: one that points the record at another
revision's existing source, frame and token count, which then serves that
revision's span; one that names a source equal to the original after NFKC and
casefold, which serves the new bytes; and one that also rewrites the frame (C2,
out of scope). The first two are accepted limits with tests
(`test_revision_source_binding.py::AcceptedRebindCase`) and are listed in
`guarantee-matrix.json` (V2).

**Cost of the check.** Measured at `5ce9de3` on 2026-12-14 in this VM; log:
`evidence/open-cost.txt`, probe: `evidence/open-cost.py`. Shape: one generation,
4 revisions over 4 sources, 4.19 MB in total, in a raw store and in a framed
store (`fixed`, 4096-byte frames). Method: the minimum of six opens, paired in
one session against the same archive with this check replaced by a no-op, so the
marginal cost is separated from the store load, which already reads and hashes
every stored payload.

| Store mode | Open at this head | Open without this check | Marginal |
| --- | --- | --- | --- |
| raw | 0.0096 s | 0.0037 s | 0.0059 s (0.0014 s/MB) |
| fixed, 4096-byte frames | 0.0240 s | 0.0019 s | 0.0221 s (0.0053 s/MB) |

The check is linear in corpus bytes: it reads and re-hashes each named source
once per open. For a raw store the store load has already hashed every payload,
so the detection there comes from the store and the loop adds the read; for a
framed store the whole-source digest is the part the frame load does not check.
Extrapolated at the marginal rates, the check costs about 0.2 s (raw) to 0.6 s
(fixed) at 120 MB, and the whole open about 0.3 s to 0.7 s. Those 120 MB figures
are extrapolations from 4.19 MB, not measurements. The earlier 0.0085 s/MB
figure and its "1–4 s at 120 MB" range are withdrawn: no retained log supported
them, and they mixed a quiet rate with a loaded one.

**Memory.** `Engine._source_tokens` keeps a `(text, start, end)` tuple for every
token of a source and caches up to 32 sources; `_verify_revision_binding` also
builds full `expected_texts` and `expected_spans` tuples. Measured with
`tracemalloc` on one 4.19 MB source of 728,688 tokens: the first read retained
260,786,276 bytes (249 MiB) and peaked at 320,061,201 bytes (305 MiB), about
62 MB retained per MB of source; the open that only hashes peaked at 8,393,144
bytes. Extrapolated, one 120 MB source would retain about 7.5 GB. That is an
extrapolation and is not a supported shape. Small sources add almost nothing.

A user does not notice the check at small sizes and does notice both the time and
the memory in the hundreds of megabytes. A bounded cheaper form exists: defer the
digest to the first read of each source, or commit a source root and check only
the sources a query touches. It is **not implemented**; the shipped check stays
corpus-linear, and the token cache stays one entry per source read.
Independence is also partial: `oracle.spans()` takes production token objects, so
span expectations reuse production offsets, and the direct native-parity
assertions are narrow (`independent-audit-findings.md` §5).

### E5 — Historical receipt replay after subsequent commits — VERIFIED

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

**Why the guarantee is VERIFIED.** The guarantee assumes that a receipt issued
successfully is bound to the generation it claims. That premise holds at
`000b276`: the ENG-002 repair makes `Engine._issue_receipt` write the **selected
generation's** vocabulary digest into the body, which is the digest
`Engine.verify_receipt` compares against. A receipt issued through
`count_phrase(phrase, scope, receipt=True)` for a historical generation therefore
verifies after the vocabulary grows, and `verify_all_receipts()` accepts the log
(V1, F11).

**Log coverage.** The `prev` chain plus per-record digests detects an edited body,
a broken link, a reordering, and removal or alteration of an intermediate record.
It does not detect deletion of a whole contiguous suffix. A partial trailing
record after an interruption is rejected, which costs the verifiability of the log
from that point: that is an availability limitation, not an integrity violation,
because no recovery semantics are declared (V4). A head committed per generation
would still leave receipts issued between two commits uncovered; that needs its
own publication contract (OD-3).

### E6 — Atomic publication under the declared interruption model — PARTIAL

A commit either publishes generation `g+1` in full or leaves generation `g`
authoritative. Readers see only committed generations. An interrupted append
leaves an unreferenced tail, never a partially visible generation. See
`fault-model.md`.

**Why PARTIAL.** Only the manifest stage, the shared-blob stage and source tails
are injected for `cdg/engine.py`; the documented five-stage injection belongs to
other implementations (OD-2). The writer lock is acquired after the manifest is
loaded, so two writers can both load the same state before either locks. That is
an inspected risk (V3); no interleaving demonstrates wrong published state, and
the single-writer assumption T2 carries it. Power loss is not modelled.

### E7 — Detection of relevant source, index and manifest corruption — PARTIAL

Corruption of a referenced source payload, of a frame, of the compressed frame
map, of a vocabulary snapshot, or of a manifest field that the manifest itself
authenticates must raise `CorruptionError` / `SchemaError` and must not be served
as evidence.

**Why PARTIAL.** One sub-invariant is violated and one earlier violation is
repaired:

1. **Revision-record binding (V2).** No commitment covers revision records,
   document `reference` metadata or record order. A C1 edit that points a live
   revision at another committed source digest is refused, not served: open
   hashes the bytes of every source a live revision names, and the first read of
   a revision compares its token texts and byte spans with the declared
   tokenizer, so a rebound revision never returns a span. The check is still a
   consistency test, not a commitment: it does not cover record order or the
   other record fields, and an editor who also rewrites the frame passes it (C2).
2. **Vocabulary identity at issuance (V1).** Repaired by ENG-002:
   `_issue_receipt` writes the selected generation's vocabulary digest, so the
   engine no longer creates the mismatch that only the receipt path detected.

Malformed metadata currently surfaces through several exception types; a
normalised rejection policy is proposed as ENG-006 and is not implemented. A
partial receipt tail is a whole-log availability failure (V4), not a detection
failure. A C2 writer is excluded and is not claimed to be detected.

### E8 — Clean-checkout reproduction — PARTIAL

The committed evidence in this directory must be reproducible from the pinned
commit with the documented commands, in a clean worktree, with no uncommitted
state and no data acquisition. See `README.md` §4.

**Why PARTIAL.** The retained run happened in the author's working tree with the
untracked `engineering/cdg-eng-001/` directory present, and its own report records
`90edf144… (dirty worktree)`. No fresh-clone run is retained. Two runs (26 tests,
61 tests) have summaries only, and the no-native artifact kept counts but not the
failing case identities. The entry point itself passed: exit 0, 9/9 required
checks, 19 figures reproduced, one permitted omission.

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

CV-1 is tested by `test_cross_component_evidence_binding.py` (three cases). It
joins E1, E2, E4, E5 and E7. It is not satisfied by the union of the existing
suites: no other test verifies a receipt's spans against independently
reconstructed source bytes after a later-generation replacement, a deletion and a
reopen.

**Scope of CV-1, stated after review round 2.** CV-1 issues its receipt at the
current generation and then advances the archive, so it exercises replay, not
issuance. It therefore does **not** cover V1. E5 is VERIFIED by the separate
ENG-002 repair (see §E5), not by this test. Its value is the replay chain it
certifies, not a clean bill of health.
