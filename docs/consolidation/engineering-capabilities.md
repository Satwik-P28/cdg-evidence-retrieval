# CDG engineering capabilities

What the code actually provides today, stated so that a reader can rely on it — and on nothing more.
Every capability below is implemented and exercised by the repository's own suites; none has been
independently reproduced, and none is a production guarantee.

Scope note: this is **single-writer local experimental software**. There is no service, no
multi-tenant isolation and no signed provenance.

| # | Capability | What it does | Where | What it does not do |
| --- | --- | --- | --- | --- |
| 1 | **Versioned source reconstruction** | Retains every revision's exact UTF-8 bytes; reconstructs byte-for-byte from independently compressed frames plus descriptors; unchanged content reuses frames. | `experiments/round-32/incremental_store.py`, `experiments/round-151/joint_archive.py`, `experiments/round-134/pack_archive.py` | No lossy transcoding is attempted, so no fidelity question arises; but a missing frame is unrecoverable, and no repair or erasure coding exists. |
| 2 | **Exact retrieval contracts** | Native positional FTS5 with exact overlapping-count semantics, historical snapshot selection by generation, and rank/count parity checks against an independently rebuilt oracle. | `benchmarks/integrated/`, `tests/integrated/`, `experiments/round-129/independent_archive.py` | Not feature-equivalent to a general search engine: no query language beyond the tested forms, no scoring beyond the shared BM25 configuration that was pinned, no cross-corpus calibration of per-shard scores. |
| 3a | **Byte-span receipts** (R32 lineage) | A receipt binds `(generation, source digest, original byte range)`, so a returned span reconstructs exactly from a named revision. **Validation requires equality between the receipt's generation and the reader's manifest generation**, together with source-digest equality and a byte-range bounds check (`read()` raises `stale receipt` on a generation or digest mismatch). Replay is exercised at pinned, fresh and reopened states, each reader pinned to its own generation. | `experiments/round-31/snapshot_store.py`, `experiments/round-32/incremental_store.py`, `experiments/round-32/test_incremental.py` | Carries no query, cutoff, rank or ledger commitment. A **consistency commitment, not a signature**: whoever writes the store can rewrite the receipt. Says nothing about truth, authorization or upstream freshness. |
| 3b | **Whole-revision rank receipts** (R119/R151 lineage) | A receipt binds `(revision id, source digest, score, query, cutoff, ledger prefix, origin commitments)`, so a ranked result is traceable to a retained revision and its ledger position. **Replay does not require the archive to still sit at the receipt's cutoff:** `issue()` accepts any cutoff in `1..n`, and `replay()` re-issues the stored cutoff, so an older cutoff is replayable against a newer archive whenever the retained state for that cutoff exists and the commitments and reconstruction checks validate. R129 replays against the final archive and R151 replays historical batches after finalization and reopen. | `experiments/round-119/atomic_receipts.py`, `experiments/round-129/independent_archive.py`, `experiments/round-151/joint_archive.py`, `tests/integrated/` | Returns **no original byte range** — it binds a revision, not a span. It also does **not** carry the 3a generation-equality rule, and porting that rule onto it would reject replay that the implementation supports. The non-signature caveat applies unchanged. |
| 4 | **Bounded decoding** | Anchor-bounded delta policies with asserted gates: depth ≤ 1 and a reported maximum decode ratio (2.036047 / 2.299215 for the depth-1 controls; 2.487654 for the R142 coalesced arm). Bounds are by construction. | `experiments/round-130/matched_archive.py`, `experiments/round-115/` … `round-116/` | A logical byte bound, **not** a physical I/O or latency bound. Storage is traded against decode amplification; grouping layouts reached 40.069× top-1 decoded-byte inflation in R103. |
| 5 | **Transactional recovery** | Atomic publication of a generation; after an injected fault at any of five writer stages (`source`, `index`, `ledger`, `meta`, `commit`) the store is either fully at generation *n* or fully at *n+1*, with no partial visibility; receipts replay after reopen. Exercised as 10 stage cases in R129 (2 policies) and 45 in R130 (9 policies). | `experiments/round-119/atomic_receipts.py`, `experiments/round-129/`, `experiments/round-130/`, `experiments/round-31/snapshot_store.py` | The fault model is **injected subprocess termination**: the child exits with `os._exit(77)` at a named stage. It is neither ordinary exception handling nor a general operating-system-kill or power-loss guarantee. SQLite WAL provides the durability primitive; lease-aware collection and multiwriter isolation are absent. |
| 6 | **Compressed-archive accounting** | Complete on-disk accounting after `VACUUM`: database + side pack + auxiliary files, with payload/overhead split and index rows reported per arm. | `experiments/round-151/joint_archive.py`, `experiments/round-152/`, `research/validation/integrated-archive/reconstruct.py` | R151 keeps no per-table breakdown, so its 105,451,552 B overhead cannot be decomposed; 26,189,856 B of the cross-build difference is unallocated. |
| 7 | **Reproducibility scaffolding** | Pinned corpora by commit/blob digest, per-round workflows, arithmetic reconstruction, and a governance vocabulary that separates exploratory, internally reproduced, prospectively confirmed and externally replicated. | `research-governance/`, `research/validation/integrated-archive/`, `.github/workflows/` | Artefacts are incomplete: no generated archives, no per-observation timing arrays, no receipt bodies, and `MANIFEST.json` is a historical snapshot rather than a full inventory. Dependency declarations are incomplete (see [maintenance-plan.md](maintenance-plan.md) item R1). |

**Do not cite the union of 3a and 3b as one capability.** They are separate implementations with
different fields *and different validation contracts*: a byte-span receipt requires exact
generation equality with the reader's manifest and carries no query or ledger commitment, while a
rank receipt carries no byte range and deliberately tolerates a newer archive than its cutoff.
Combining their fields, or applying one form's refusal rule to the other, would describe software
CDG does not have.

## Correctness properties that are actually tested

| Property | Test location | Nature of the check |
| --- | --- | --- |
| Byte-exact readback of every retained revision | `tests/integrated/`, per-round suites | Original-run counters; 0 mismatches reported |
| Corrupted frame rejection | `experiments/round-31/`, `round-32/` tests | Negative test with tampered bytes |
| Byte-span generation equality: mismatched-generation refusal and old-reader pinning | `experiments/round-32/test_incremental.py` | Behavioural test at two generations: a reader at another generation refuses the receipt, a pinned reader still serves |
| Historical rank replay against an advanced archive | `experiments/round-119/tests/`, `round-129/`, `round-151/` | Stored cutoffs re-issued after later appends, finalization and reopen; commitment and reconstruction checks must still pass |
| Overlapping phrase counts, not `highlight()` ranges | `tests/integrated/test_baseline_contract.py` | Contract test plus a deliberate negative |
| Fault injection at each of five writer stages | `experiments/round-129/`, `round-130/`, `round-119/` | Subprocess `os._exit(77)` at the named stage, then generation, audit, origin, visibility and readability checks |
| Native FTS5 prerequisite fails closed | `tests/integrated/` | Built with `scripts/build_fts_extension.sh` (pinned SQLite 3.45.1 amalgamation, checksum verified); without it 2 tests fail by design, and CI runs the suite with `CDG_REQUIRE_NATIVE=1` |

## Deliberate non-capabilities

These are stated as design boundaries, not as backlog items to be quietly assumed:

- **No semantic verification.** Byte identity is not entailment. The R69–R79 line of work is a
  record of negative results on lexical and NLI verifiers, not a solution.
- **No answer-quality claim.** R68 found no reliable answer improvement (22 vs 24 exact matches,
  p = 0.50 at top 5 over 128 questions).
- **No general compressor.** R112 showed the external positional codec is 59–69% larger than native
  FTS5; R60 showed Zstd losing to Zlib on a short-document mix.
- **No production retrieval semantics.** Sharded per-source indexes are not globally calibrated.
- **No multi-tenant security.** No ACLs, no manifest signing, no cross-host locking.
