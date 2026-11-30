# PROTOCOL.md — R242 scientific limitation resolution

Status: **FROZEN before R242 measurement.** Written and committed before any R242
measurement process was started. Base commit
`9e07a9e4f8ac8236bddecded5498f462f82b2b5d`
(`research/round-240-external-baseline-verification`, the newest verified research head;
no round-241 branch exists in the repository). Work branch
`research/round-242-scientific-limitation-resolution`. Round number **242** is used
because the requesting instructions name R242 and a parallel round 241 may exist
outside this repository; no round-241 work is modified.

Nothing here replaces an earlier round. R240's raw files stay as they are. Where a
R240 measurement is shown to be wrong, R242 writes a new file, marks the old value
**SUPERSEDED** in the report that reads it, and never edits the committed JSON.

Any change after freeze is an **amendment** in §12 with a date, the reason, and
whether it was written before or after the affected outcome was observed.
Amendments written after seeing an outcome are labelled `POST-HOC`, and every number
they touch is reported as exploratory.

---

## 1. Defects carried in from R240/R241, and their falsifiers

R241 does not exist as a branch, so this round audits the nine defects named in the
request against the actual R240 source rather than trusting a completion report.

| id | suspected defect | how it is checked | resolves when |
|---|---|---|---|
| D1 | CDC reconstruction accounting: the R240 `cdc-*` arm compresses the whole chunk store into one frame but charges only requested chunk lengths | source inspection of `experiments/round-240/external_codecs.py::arm_content_defined`, plus a measured re-run of the same arm with the actual decompressed length recorded | corrected arm exists, every persistent byte charged, reconstruction done from the serialized representation, and the corrected number is reported next to the old one |
| D2 | Git delta-object size accounting | pack parsing from real pack bytes (entry headers, zlib-inflated delta streams, `git cat-file -s` reconstructed lengths) against `git verify-pack` | corrected table reproduces on a fixture with known object sizes and differs from R240 by a stated amount or not at all |
| D3 | production verifier accepts `NaN` | call the frozen `rank_replay.verify` with a NaN score | hardened verifier used by every R242 verification path rejects NaN/inf, missing, duplicated and reordered hits; frozen module left untouched with a versioned replacement |
| D4 | independent prefix-commitment disagreement | read the production chain from `experiments/round-119/atomic_receipts.py` and implement it independently in Node | exact agreement on every receipt the independent run produces, or a documented proof that the production field is not a function of the published fields |
| D5 | missing factorial and pack-arm detection in the reviewer gate | run `validation/scope_matrix.py` and `validation/verify_reproduction.py` and inspect their row sets | the gate enumerates the 24-cell factorial and the pack arms, and fails closed when either is absent |
| D6 | reproduction-driver argument errors | run each documented driver with `--help` and one real invocation; compare the flags it passes with the callee's parser | every driver invocation in the reviewer path exits 0 with the documented arguments |
| D7 | verification of newly generated rather than historical result files | point the verifier at a result whose committed counterpart was altered | the verifier classifies and checks R242 files, not only R206/R160/AP files, and a missing or altered arm is a failure |
| D8 | adversarial controls are not meaningful | run every control and record whether the *production* predicate rejected it | at least one negative control per claimed guarantee invokes the production function and is detected; an undetected control is reported as a defect |
| D9 | complete execution from the extracted reviewer archive | build+extract the archive outside the source tree and run its documented workflow | smoke + tables + representative corpus from the extracted copy, exit statuses recorded |

`D1` and `D2` are **correctness defects in the measurement**, not merely performance
limitations: a ratio computed from a frame that was never decoded is not a decoder
measurement. `D3` is a correctness defect in a verifier. `D4` is a specification
defect. `D5`–`D9` are reproducibility-tooling defects.

## 2. Hypotheses

| id | hypothesis | falsifier |
|---|---|---|
| H1 | With individually compressed chunks and complete persistent accounting, content-defined chunking still beats the frozen CDG policy on complete source-archive bytes on at least one evaluation corpus | no chunker/size/frame configuration beats the frozen policy on any corpus while reconstructing every revision exactly at a decoded ratio that the configuration actually pays |
| H2 | No chunk configuration that beats CDG on bytes also stays within CDG's 2.5× logical decoded-source bound on every corpus | a valid configuration is smaller and its worst-request logical decoded ratio ≤ 2.5 on all three corpora |
| H3 | The R240 CDC result overstates CDC because its decode charge is the compressed store's chunk lengths rather than the decompressor's output; the corrected activation is at least the whole frame for a whole-store arm | measured decompressor output for the R240 arm is equal to the requested chunk lengths |
| H4 | Packfile storage advantage survives corrected accounting (target + dependencies + inflated delta instructions + index), and its worst-case decoded work is still higher than CDG's | CDG is smaller than every pack cell under corrected accounting, or some pack cell has both smaller bytes and ≤2.5× worst-case decoded work |
| H5 | A segmented pack at a declared horizon is causal and states exactly when a revision becomes retrievable, and its bytes are higher than the offline pack | a segmented arm can retrieve a revision using an object appended later, or its byte total is not higher than the offline total for the same parameters |
| H6 | An independent Node implementation of the documented production prefix chain agrees exactly on every receipt | any receipt whose recomputed commitment differs |
| H7 | The frozen comparator's NaN acceptance is real and a hardened predicate rejects it, and no committed result contains a non-finite score | the frozen predicate rejects NaN, or a committed result carries a non-finite score |
| H8 | The archive rejects or explicitly reports unsupported operations (delete, rename, out-of-order append, merge parent, concurrent writer) rather than silently producing plausible results | any unsupported operation is accepted and leaves a self-consistent but wrong archive |
| H9 | Transactional crash injection leaves the archive consistent after reopen, while sudden power loss durability is not claimed | a fault injection point yields silent data loss or an archive that fails its own audit after reopen |
| H10 | WikECD 0.1.1 chooses no delta on a synthetic history where differential coding is unambiguously cheaper, because of its published value model rather than the input representation | a minimal fixture where upstream chooses a delta, or upstream source showing a parameter that suppresses deltas and was mis-set by R240 |
| H11 | On a non-technical corpus (native Wikipedia article histories) the frozen policy still reconstructs exactly and reduces complete archive bytes versus matched snapshots, at ≤2.5× decoded work | inexact reconstruction, a larger archive than matched snapshots, or a ratio above the bound |
| H12 | At least one hybrid representation (shared chunks plus bounded local deltas) is smaller than both parents at matched budgets on at least one corpus | no hybrid beats both parents, or it violates exactness, budget or append-time dependency rules |

Hypotheses not executed are reported in §11 as outstanding. No hypothesis is moved
after its outcome is seen.

## 3. Corpora, pins and splits

### 3.1 Evaluation corpora (frozen; used by every arm in the same way)

| cohort | repo | pin | pathspec | W / C |
|---|---|---|---:|---:|
| `cpython` | `python/cpython` | `60403a5409ff2c3f3b07dd2ca91a7a3e096839c7` | `Doc/library` | 400 / 80 |
| `bips` | `bitcoin/bips` | `0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814` | `bip-*.mediawiki`, `bip-*.md` | 400 / 80 |
| `flaskdocs` | `pallets/flask` | `49943b5a94413a530761350f04e896f76e8d620e` | `docs/`, `.rst` | 400 / 60 |

The collector and manifest digests are the frozen R129/R206 ones; a digest mismatch
aborts the corpus, not the arm. No corpus is tuned.

### 3.2 Tuning corpus (disjoint from evaluation for the CDC grid)

`k8sdocs` (`kubernetes/kubernetes` @ `cd5dc586db87bc80666a54ce7ba113e19b062b91`,
`docs/`, 800/160, the R132 collector). Only two choices are made on it: the Zstandard
level used for chunk frames and the grouped-frame size. The chosen values are frozen in
`research/round-242/raw/cdc-tuning.json` before any evaluation corpus is measured. If
the chosen values are at a grid edge, the edge is used and reported as such. The CDG
policy is not tuned on any corpus.

### 3.3 Generalization corpora

* `wikipedia` — ten English Wikipedia articles, titles frozen in
  `experiments/round-242/fetch_wikipedia.py` before fetching, newest 100 main-slot
  revisions each. Text is fetched over the public API (CC BY-SA), not redistributed.
* `ap` — the NewsEdits-derived 74,364-revision cohort already executed in R238; reused
  as previously measured evidence, not re-acquired in every arm.
* `djangodocs` — the R206 history, already present locally, used here as a second
  non-evaluation software corpus.

Generalization uses the frozen policy unchanged. No per-corpus tuning.

## 4. Phase 2 grid (frozen)

* Chunkers: `fixed`, `gear` (64-bit rolling hash, frozen table seed 242, normalized
  two-level mask), `rabin` (polynomial `0x3DA3358B4DC173`, window 64, frozen mask).
* Target chunk sizes: 512, 1024, 2048, 4096, 8192, 16384, 32768 bytes.
  Gear/rabin bounds: min = target/4, max = target×4; fixed uses exactly the target.
* Frame modes: `individual` (one compressed frame per unique chunk), `grouped-16`,
  `grouped-256`, `whole` (one frame for the whole store; the R240 arm, kept as a
  control and charged its real decompression).
* Compression: Zstandard level chosen on `k8sdocs` from {1, 3, 6}; the same level for
  every chunk frame. One dictionary is trained on `k8sdocs` only, charged in full, and
  tested as a separate arm; a dictionary trained on evaluation data is an oracle and
  labelled as such.
* Whole-revision dedup arm: unique revisions stored as independent Zstandard frames
  keyed by SHA-256; manifest charged.
* CDG comparison arms: `bounded_anchor` at the frozen (2.5, 1.5) and at the R240
  best cell (2.5, 1.25), measured source-only with the frozen encoder.

## 5. Accounting (the rule every arm must satisfy)

**Persistent bytes** = every byte the arm needs after finalization:

1. header/footer bytes of any container;
2. every compressed frame byte, including frames that are never read;
3. chunk keys (32 B), offsets (8 B), lengths (4 B), group directories (16 B/group);
4. per-revision manifests: source digest (32 B), ordinal, parent/depth, frame or chunk
   list, and the reference list length (4 B) plus one 4 B reference per chunk (or 8 B
   frame offset + 4 B length for a whole-revision frame);
5. dictionary bytes in full, and the dictionary id;
6. alignment padding;
7. revision/index/provenance metadata the arm needs to find a revision.

**Reconstruction** must read the serialized representation from disk after the
in-memory store is deleted. No raw revision bytes may be used except through the
stored frames. Every reconstructed revision is compared to its SHA-256.

**Decoded work** is reported in four separate quantities, never conflated:
`logical_decoded_bytes` (bytes the decoder must materialize, i.e. source bytes),
`decompressor_output_bytes` (bytes Zstandard actually emits, which for a grouped or
whole frame includes every chunk in the frame),
`compressed_activation_bytes` (compressed bytes of every frame touched), and
`max_reconstruction_work` (worst single request).

## 6. Phase 4 Git grid

* Offline cells: depth {1, 2, 8, 50} × window {10, 250} × level {6, 9} on each
  evaluation corpus, plus the R240 d1-w10-l6 control.
* Segmented cells: segment = 64 and 256 revisions, depth {1, 8, 50}, window 250,
  level 9; the segment rule is "a revision is retrievable once its own segment is
  written, and no object from a later segment is used".
* Accounting: `pack_bytes`, `idx_bytes`, reconstructed target bytes from
  `git cat-file -s`, reconstructed dependency bytes (sum over every materialized
  base), inflated delta-instruction bytes from the pack's zlib streams, compressed
  entry bytes from pack offsets, maximum and mean dependency depth, and exact
  decompression checks for a sample of objects.
* A controlled fixture with known object sizes and a known delta chain validates the
  parser before any corpus number is reported.

## 7. Phase 7 independent reference

* The production chain is read from `experiments/round-119/atomic_receipts.py`:
  `SEED = SHA-256("CDG-R119-prefix-commitment-v1")`,
  `entry = SHA-256("CDG-R119-entry-v1\0" || previous || canonical([g, article, ordinal,
  digest_hex, dl, total]))` with `canonical` = JSON, sorted keys, `(',', ':')`
  separators, ASCII, `allow_nan=False`. This is documented in R242 as the
  specification; the Node reference implements it from that text and may not import
  the production module.
* Fixtures: the R240 fixture (seed 240) plus **at least 100 deterministic randomized
  histories** varying revision count, document length, redundancy, Unicode,
  empty/one-byte sources, size swings, reverts and incompressible content.
* The Node reference implements its own source decoder for the archived frames
  (literal Zstandard frames and Zstandard raw-content-dictionary delta frames), its
  own sample-based document-frequency statistics, ranking with the documented BM25
  constants and tie rule, and its own receipt serialization.
* Counts are reported separately: source checks, ranking comparisons, receipt
  comparisons, prefix comparisons, negative controls, failures.

## 8. Phase 8 scope

For deletion, renaming, reappearance, merge parents, out-of-order ingestion,
concurrent readers, concurrent writers, interrupted transactions, process crashes and
corrupted state: attempt the operation against the frozen writer and record
`SUPPORTED_AND_VERIFIED`, `SUPPORTED_INSUFFICIENTLY_TESTED`, `UNSUPPORTED_BY_DESIGN`,
`INCORRECTLY_ACCEPTED` or `INCORRECTLY_REJECTED`. A crash test must actually kill the
process (`os._exit`) and reopen the archive; reader isolation is tested from a second
connection. Transaction atomicity and power-loss durability are reported separately.

## 9. Metrics and statistics

Bytes, depths, ratios, digests and ranks are deterministic exhaustive measurements, not
samples: reported as exact integers and compared exactly. No confidence interval and
no p-value is attached to them. Latency: ≥5 repetitions, interleaved arm order,
reported as median and interquartile range with the sample count and described as
descriptive. Peak RSS from `resource.getrusage`. Process-level I/O counts from
`/proc/self/io` are reported only as diagnostics and never as device I/O; advisory
eviction is never called a guaranteed cold cache.

## 10. Acceptance criteria

1. Every arm: every revision reconstructs byte-exactly from the serialized
   representation.
2. Every arm: `retained_bytes` decomposes into the charged components without a
   residual.
3. A second run of the deterministic arms reproduces every byte total exactly.
4. The corrected Git parser reproduces the controlled fixture before corpus numbers.
5. The Node reference agrees on 100% of receipts (P1–P13 plus prefix) or the
   disagreement is reported as a failure.
6. The hardened verifier rejects all declared corruptions through the production path.
7. `validation/verify_r242.py` exits nonzero on a missing, unclassified or altered
   R242 result file.
8. Scope rows are classified, not omitted.

## 11. Declared limits of this round, recorded before measurement

* No Docker daemon, no root, no JVM installed at freeze time, no MonetDB server. The
  TimIR service cannot be started here; the round attempts a toolchain install and
  otherwise publishes a capability matrix and the R140 component recount. A
  compilation is not a service reproduction.
* ARM64, a second distribution and a second compiler family are not available.
* Independent human reproduction remains **PENDING**. No reviewer is invented.
* Native WikECD scale is 10 articles × 100 revisions, not the published dump scale.
* The hybrid is admitted only if exactness, both budgets, append-time dependency
  availability and full charging all hold; otherwise it is reported as not admitted.
* Corpus coverage remains English; no answer-quality claim is made anywhere.

## 12. Amendments

None at freeze time.

## Amendments and deviations recorded after execution (2026-11-30)

Protocols are frozen before measurement; these entries record where execution departed
from the frozen text, so a reader can tell a designed choice from a forced one.

1. **Wikipedia fetch, skipped revisions.** The first fetch attempt aborted on a revision
   whose main-slot content the API withholds. The fetch harness was amended to skip such
   revisions and record each skip in the manifest, and the amended rule was applied to
   every article. Three revisions are recorded as skipped (two Rsync, one Digital
   preservation); none was replaced.
2. **WikECD diagnostic budget.** The frozen probe compares the default budget and R240's
   largest grid cell. A budget of 10^9 was added as an explicitly non-upstream
   diagnostic, heuristic solver only, to show what the planner does when a byte-scale
   weight is affordable. It is not used for any comparative claim.
3. **Hybrid grid.** The grouped-16 cell was removed because the hybrid is defined only
   for independently addressable frames. The removal is recorded in the generator and in
   `HYBRID_REPRESENTATION_REPORT.md`; no cell was replaced.
4. **Manifest digest stamping.** The corrected runners initially wrote
   `manifest_sha256: null`. The loader now returns the frozen collector digest, and the
   existing result files were stamped with that digest after asserting that the
   revision count and raw byte total were unchanged. No arm value was modified; the
   stamp is recorded inside each file.
5. **L10 not executed.** The paired, counterbalanced, five-repetition timing experiment
   was not possible on this host. Only the timing fields already recorded by the
   corrected runs are reported, as descriptive numbers.
6. **TimIR.** No JVM is present on this host, so the native attempt stops at the
   environment probe. The capability matrix and the R140 component recount are the
   substitutes; no service run is claimed.
