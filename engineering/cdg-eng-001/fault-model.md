# CDG-ENG-001 — Fault model and trust assumptions

This is the bounded fault model under which the guarantees in
`integrity-contract.md` are claimed. Anything outside this list is not covered,
and the guarantee matrix says so per entry.

## 1. Supported failures

| # | Failure | Covered by | Mechanism |
| --- | --- | --- | --- |
| F1 | Process termination during a commit (for example `os._exit`, kill, or an exception raised by the publication step) | E6 | Content-addressed blobs are installed before the manifest is replaced; `manifest.json` is replaced atomically (`write` to `manifest.json.tmp`, `fsync`, `os.replace`, directory `fsync`); generation sequence is rebuilt from the manifest only |
| F2 | Interrupted append to an append-only pack (`sources.pack`, `source_frames.pack`, `source_index.bin`) | E2, E6 | A trailing record that no committed revision references is ignored on read and truncated on a writable open; a referenced record is never forgiven |
| F3 | Bit corruption inside a stored source payload | E2, E7 | SHA-256 of the payload is recomputed on every read; a referenced payload that fails is a `CorruptionError` |
| F4 | Bit corruption inside a positional frame or a compressed frame payload | E4, E7 | Frame digest is recomputed after decompression; compressed payload digest is checked before decompression |
| F5 | Corruption of a vocabulary snapshot or of the `vocab` fields in the manifest | E1, E5, E7 | Snapshot file name is its digest; generation record pins the vocabulary prefix digest and count |
| F6 | Corruption of the manifest's generation summary (generation digests, `max_seq`, `active`, `current_generation` bounds, revision-to-generation ordering) | E1, E7 | Recomputed on load; mismatch is a `CorruptionError` |
| F7 | Truncated or reordered receipt log; edited receipt body | E5 | Per-receipt digest, `prev` chain, structure validation, and full semantic recomputation at verify time |
| F8 | Stale or wrong-generation evidence request | E5 | Receipt generation must exist, match its digest, and its scope must select exactly the recorded revisions |
| F9 | Two writer processes on one archive root | E6 (partial) | POSIX `flock` with `LOCK_NB`; the second writer fails fast |

## 2. Trust assumptions

- **T1 — The manifest is trusted input to the reader.** It is not signed. A
  reader that opens an archive whose manifest was rewritten by a local writer
  accepts the revision-to-source bindings in it. This is the documented
  position (`docs/consolidation/engineering-capabilities.md`: "no manifest
  signing"; receipts are "a consistency commitment, not a signature").
- **T2 — The operator is one writer.** No multi-writer, distributed or
  cross-process cache coherence is claimed.
- **T3 — The filesystem honours `fsync` / `os.replace` ordering.** Power-loss
  durability is not demonstrated; only process interruption is.
- **T4 — One deployment.** The archive is read by the same code version; a
  tokenizer or schema change is refused (`SchemaError`), not migrated.
- **T5 — Byte identity is not semantic truth.** Nothing here claims that the
  evidence supports an answer, only that the bytes are the bytes.

## 3. Exclusions (explicitly out of scope)

1. **Manifest rewriting by a local attacker.** Covered only where a receipt
   pins the digest. Not detected at open (OD-1).
2. **Power loss, torn sector writes and storage-device failures.** Only process
   termination and interrupted appends are modelled.
3. **Multi-writer concurrency, leases, distributed archives, garbage collection
   of orphan blobs.**
4. **Cryptographic authenticity.** Receipts contain hashes but are not signed;
   they prove internal consistency, not origin.
5. **Denial of service, resource exhaustion, adversarial inputs beyond the
   declared limits** (`Limits` in `cdg/model.py`).
6. **Semantic entailment, answer correctness, ranking quality, latency or
   throughput claims.**
7. **Compressed modes without `zstandard`.** The optional dependency is
   required; the store raises `MissingDependency` rather than substituting a
   codec, so E3 is vacuous in that environment.
8. **Reproduction of the research record** (`research/`, `experiments/`). This
   stage touches only `cdg/` behaviour and the evidence in this directory.

## 4. What a failure inside this model looks like

A counterexample is valid only if it uses: a single writer, ordinary Python
calls, byte edits inside the files listed in §1 F3–F7, a process that exits
during `commit_generation`, or a receipt issued by the same engine. A
counterexample built by rewriting the manifest therefore demonstrates a
boundary (as in OD-1), not a violation of a claimed guarantee, unless the claim
covers that rewrite.
