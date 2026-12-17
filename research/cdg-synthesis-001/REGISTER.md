# CDG-SYNTHESIS-001 — consolidation register of the measured ground

**Assignment:** CDG-SYNTHESIS-001. One consolidation round. No new algorithm, no new
experiment, no new measurement, no manuscript text, no product code.

**Status of this file:** a research register written 2026-12-14 against the merged
records and the review branches named in §6. It edits no other record, adds no
measurement, and promotes nothing. Every claim below carries a label from §0.

**Scope rule applied throughout:** a claim is restated at the strength its record
gives it. Where two records give different numbers, both are printed side by side
and the later one is named. Nothing unpublished is called done.

---

## 0. Labels

| Label | Meaning in this register |
| --- | --- |
| **LOCAL** | Checked by me, in this workspace, on 2026-12-14: a computed digest, a git or GitHub search, or an arithmetic restatement. Not a measurement. |
| **PUBLISHED** | A named branch, a full commit sha, and the file read back through the GitHub contents API with a matching blob sha. Committed and pushed; not merged is stated when true. |
| **REVIEWED** | An independent review of that exact sha, named with its own commit. Does not mean accepted. |
| **ACCEPTED** | An acceptance record exists for that exact revision and names its own limits. Currently one item (N1), and it calls itself provisional. |

A **merged** file is labelled PUBLISHED and its merge commit is named. Merged is not
REVIEWED and is not ACCEPTED.

---

## 1. Measured bottlenecks

Each item states what costs what, on which machine, at which scale, and whether
anyone other than the author reproduced the timing.

### B1 — A cold frame read costs ~14 ms, and the figure was not reproduced

* The recorded figure is **14.273914 ms** mean over 480 cold fetches (read 55.1 µs,
  decode 14.27 ms), with a warm count query at **23.740 µs**, so a cold frame is
  **601×** a warm query. Label: **PUBLISHED** (E1). The CDG-EXP-001 record itself is
  **not in this tree**; the numbers are restated by E1 and could not be checked
  against their own record (§7).
* Re-measured on the same corpus, same machine class: **15.114 / 15.678 / 16.256 ms**
  across runs and **18.168 ms** in the paired run for the cold frame; **26.69 / 29.59
  / 31.65 µs** for the warm count query. Offset **+6% to +27%** and **+12% to +33%**,
  not stable between runs. Label: **PUBLISHED** (E1).
* Verdict recorded: **not reproduced**, and the offset moved between runs, which is
  why the record uses paired ratios and not differences of averages. Label:
  **PUBLISHED** (E1).
* Nobody other than the author re-measured these two absolute figures. Label:
  **LOCAL** (search of E1, E3, E4 in §7).

### B2 — The cost is parsing, not reading; 99.56% of the bytes are not needed

* One cold frame read, 240 reads, 61 queries × 4 active revisions (22,791 B frames):
  `read` **21.6 µs** warm and **336.1 µs** with the page cache dropped; `parse.postings`
  **7,519.6 / 8,181.3 µs**; `parse.spans` **8,319.5 / 8,838.2 µs**; total
  **16,287.3 / 17,909.0 µs**. Label: **PUBLISHED** (E1).
* A query needs **100.70 B** of **22,791.25 B** read (**0.44%**), and **2.775** of
  **1,456.5** records; **22,690.55 B (99.56%)** read are not needed. The measured floor
  (`open` + `seek` + header read) is **17.95 µs**, giving a ceiling of **99.89%**
  removable. Label: **PUBLISHED** (E1).
* **57.08%** of durable bytes are never read by a count query, reproduced byte-for-byte
  from a new store build (spans 215,734 B + sources pack 153,256 B of 646,398 B).
  Label: **PUBLISHED** (E1).
* Machine: the author's VM, 4 active frames, one corpus (30 revisions, 61 queries,
  646,398 durable bytes). Reproduced by: nobody for the timings; the byte share
  reproduced by the same author. Label: **LOCAL** (§7).

### B3 — With the flag, a cold frame read is ~0.065 of the default, and this is the one timing a second machine reproduced

* Paired, interleaved, 240 frame pairs and 61 query pairs, caches cleared before each
  read, seed 20261214, 4,000 bootstrap resamples (E2): cold frame **16,120.9 µs mean /
  13,660.7 p50** default against **1,053.7 / 905.5** flagged, median paired ratio
  **0.06543**, 95% CI **[0.05942, 0.07375]**, faster in **240 / 240** pairs, median
  speedup **15.28× [13.56, 16.83]**. Cold count query **72,036.1 / 70,028.5** against
  **3,834.7 / 3,342.6**, ratio **0.04973 [0.04114, 0.06138]**, **61 / 61**, **20.11×**.
  Label: **PUBLISHED** (E1, E2).
* The reviewer re-ran the same script unmodified on a **different machine** and got
  **0.06440 [0.05725, 0.06990]** for the cold frame (240 pairs, 240 / 240) and
  **0.05209 [0.04529, 0.06084]** for the cold query (61 pairs, 61 / 61), inside both
  intervals, with absolute times **30–50% lower** (frame means 11,485.0 / 720.4 µs;
  query means 45,896.0 / 2,598.0 µs). Label: **REVIEWED** (E3, §5.1, review of head
  `7261568`, verdict ACCEPT WITH CHANGES, merge clearance not granted at that head).
* **This is the only timing in the whole set that a person other than the author
  reproduced.** The reproduced quantity is the paired ratio, not the absolute time.
  Label: **LOCAL** (§7).

### B4 — The flag at 100, 1,000 and 10,000 frames: cold win holds, warm path loses

* Machine: Linux `264wwljp70`, kernel `7.0.0-38-generic`, x86_64, **2 vCPUs, 3 GiB
  RAM**, CPython 3.12.3, `zstandard==0.25.0`. One generated corpus family, nested
  prefixes at 100 / 1,000 / 10,000 frames, 2.7 KB frames, one run per size, ascending.
  Label: **PUBLISHED** (E4, E5, E6, E7).
* Cold frame median ratios **0.1484 / 0.1803 / 0.1549**, 95% CIs **[0.1334, 0.1745] /
  [0.1265, 0.1866] / [0.1263, 0.1830]**, faster in **60/60 / 60/60 / 59/60** pairs.
  Default means 2,244.4 / 1,763.2 / 2,217.6 µs; flagged means 361.4 / 280.5 / 522.0 µs.
  Label: **PUBLISHED** (E4, E6, E7).
* Warm frame read, the same cells read again: flag **2.0–2.5× slower** at every size
  (p50 0.84/1.77 at 100; 0.61/1.49 at 1,000; 0.64/1.54 at 10,000; ratios 1.988 / 2.483
  / 2.322; faster in 1/60, 0/60, 0/60). Label: **PUBLISHED** (E4, E6).
* Nobody re-ran this timing. The reviewer reproduced the deterministic fields of two
  sizes exactly and **not** the timing. Label: **REVIEWED** (E8) for the reproduction
  of deterministic fields, **PUBLISHED** for the numbers, and no independent timing.
  Label: **LOCAL** (§7).

### B5 — Cold query time grows with the active scope; the ratio does not

* Active-scope count query, caches cleared, 5 pairs per size: default **18,058 /
  199,362 / 2,167,637 µs** mean, flag **3,043 / 34,110 / 357,850 µs**, ratios **0.1784
  / 0.1781 / 0.1671**, faster 5/5 at each size. Per active frame the default costs
  1,806 → 1,994 → 2,168 µs and the flag 304 → 341 → 358 µs, so total time is slightly
  superlinear and the ratio is what stays stable. Five pairs make that row
  descriptive; it is not a gate. Label: **PUBLISHED** (E4, E6, E7). Not reproduced by
  anyone else. Label: **LOCAL** (§7).

### B6 — Publication costs ~3.6–3.9 ms per frame, one call per size, no interval

* `publish_sidecars(32)`: **392 ms** for 100 frames (**3.920 ms/frame**, 55,464 B),
  **3,589 ms** for 1,000 (**3.59**), **35,808 ms** for 10,000 (**3.581 ms/frame**,
  5,519,164 B). One call per size, no interval. Label: **PUBLISHED** (E4, E6, E7).
* On the older 4-active-frame store, index construction per frame was **7.7 / 11.0 /
  16.0 / 38.2 ms** (**16.3 ms mean**), **0.56** of one cold read, and a rebuild after
  delete cost **21.7 ms** mean. Label: **PUBLISHED** (E1).

### B7 — Storage overhead: 20.2% of frame bytes here, 9.4% in the older record

* 100 / 1,000 / 10,000 frames: side-car **55,464 / 552,572 / 5,519,164 B** over frame
  bytes **274,387 / 2,731,014 / 27,312,509 B** = **20.21% / 20.23% / 20.21%**; durable
  bytes 522,941 / 5,087,809 / 50,778,170; store with side-cars 578,405 / 5,640,381 /
  56,297,334. Label: **PUBLISHED** (E4, E6, E7).
* The older merged record measured **9.37%** for 4 active frames (8,544 B over those
  frames) and **9.13%** over its whole store (41,132 B for 18 side-cars of 450,726
  frame bytes, 6.33% of 650,034 durable bytes). Label: **PUBLISHED** (E1).
* These two do not contradict each other and must not be quoted as one number. See
  disagreement D1.

### B8 — Accounted memory stayed far below the 16 MiB budget, and a cache cap bound first

* Accounted peak **105,516 / 125,852 / 982,976 B** of **16,777,216 B** (**0.63% /
  0.75% / 5.86%**); evictions 0 / 180 / 4,680; parsed indexes cached 10 / 64 / 64;
  posting lists cached 10 / 100 / 1,000 of 4,096; process `VmHWM` 32.4 / 57.0 /
  255.4 MB. At 1,000 and 10,000 frames **every eviction came from the 64-entry
  parsed-index cap**; neither the 4,096 posting cap nor the byte budget was reached.
  Label: **PUBLISHED** (E4, E6, E7).
* The older store held **5,128 B** for 4 parsed indexes (**1,282 B** per frame);
  `tracemalloc` measured a 436,204 B cache growth against the engine's own 279,796 B
  accounting, and the record says the estimate was **1.56× low** on one workload and
  high on another. Label: **PUBLISHED** (E1).

### B9 — Equivalence held at every size, on a sample that is thin at 10,000 frames

* **488 / 488** cells equal at each size, **61 / 61** token-id sequences equal,
  **0** fallbacks after publication, answer equal. But the sampled revisions are
  8 of 10 / 100 / 1,000 active frames (**80% / 8% / 0.8%**), only **43% / 38% / 39%**
  of cells have a hit (57–62% compare 0 with 0), and the 61/61 column is an
  **input-identity check**, not a reader-agreement check. Label: **PUBLISHED** (E4).
* Before publication the flagged reader fell back once per active frame and answered
  the same number (10/10, 100/100, 1,000/1,000). Label: **PUBLISHED** (E4, E7).

### B10 — The surviving claim at survey scale is a ratio, not a time

* Flagged cold frame mean at 4 active frames **1,292.4 µs** against **19,179.1 µs**
  default (**14.84×**), and **11.04×** against the recorded 14.274 ms; cold query
  72,370.2 → 4,176.1 µs (**17.33×**); warm query p50 40.08 → 42.31 µs (**0.95×**, the
  flag is slower). Label: **PUBLISHED** (E1).
* The absolute time moved 12.94% on the default path between runs while the ratio of
  means moved 0.06559 → 0.06536. Label: **PUBLISHED** (E1, E2).

### B11 — The FB-003 phrase-count target was missed, on a repository cohort

* Frozen `bips` family, strongest equivalent baseline (`zstd_varint` spans): CDG
  positional count p50 **0.0183125 ms** and **567,606 B** durable; native FTS5 with
  Zstd span storage **0.0208125 ms** and **588,290 B**; observed speedup **≈1.137×**
  and **3.52%** lower durable storage. Against the R300 gap arm (**0.02906 ms**,
  **531,692 B**) CDG is **≈1.587×** faster and **6.75% larger**. The stated joint
  target of **1.25×** speed and **20%** lower storage is **not achieved**. Label:
  **PUBLISHED** (E14) and **ACCEPTED (provisional)** (E15).
* The accepted wording adds that the acceptance certifies no independent experimental
  reproduction, no statistical equivalence, no causal representation advantage and no
  novelty. Label: **ACCEPTED** (E15).
* Machine: **not recorded in the campaign artifacts**; only cohort paths under a
  workspace directory. Label: **LOCAL** (§7).

---

## 2. Surviving mechanisms

Each item states what is still standing, the guarantee it carries, and what it costs
to keep.

### S1 — Flag-gated block side-car for the cold count path (C1, B=32)

* **What stands.** `frame_read="block"` reads a published side-car, fetches one region
  per block that holds a requested token id, and answers the count. Default stays
  `frame_read="full"`; the flag is off by default; absent, mismatched, wrong-block-size
  or unparsable side-cars fall back to the full read. Label: **PUBLISHED** (E1).
* **Guarantee.** The bytes served are authenticated: a per-region digest binds
  `("cdg-pblock/3", frame identity, block index, offset, span, first token id, region
  bytes)`, the file digest is checked against the manifest entry before one byte is
  used, the header is cross-checked against the frame, and a binary search is only a
  hint that must be authenticated. Label: **PUBLISHED** (E1, §8).
* **What it does not guarantee.** It cannot prove the whole-frame digest; a change
  outside the fetched regions is **not detected** on this path; whole-frame
  verification stays the default. C2 and C3 do not survive screening; the coarse index
  is not monotone in B (B=128 is 2.2× slower than B=32 on the same store). Label:
  **PUBLISHED** (E1).
* **Cost to maintain.** One side-car per frame, 9.37%–20.2% of frame bytes depending on
  frame size (B7); ~16.3 ms to build per frame at survey scale and 3.6–3.9 ms per
  frame at 10,000 frames (B6); resident 1,282 B per parsed index (B8); an extra
  format (`CDGPB3`) with its own version, digests and fallback matrix; two tests
  suites and a published-generation publication path (`publish_sidecars`,
  `prune_sidecars`). Label: **PUBLISHED** (E1, E4).

### S2 — The side-car is a published generation artifact, not a cache

* **What stands.** `commit_generation` writes each side-car with `fsync` and an atomic
  `os.replace`, records `{format, sha256, bytes, block_records}` in the manifest, and
  publishes the manifest once; `publish_sidecars()` adds side-cars to an existing
  store without rewriting frames, sources or generations; `prune_sidecars()` runs best
  effort after a successful commit. Label: **PUBLISHED** (E1).
* **Guarantee.** A reader uses only a side-car the manifest names and hashes, and the
  side-car carries the frame's content address; an index that agrees only with itself
  is refused (an anchored test overwrites both frame and side-car with another frame's
  valid pair and a fresh reader still refuses). Label: **PUBLISHED** (E1).
* **Cost to maintain.** Publication is opt-in, so a store written without the flag pays
  nothing; the price is one manifest entry and one file per frame, atomic-write
  discipline, orphan pruning, and a fallback path that must stay correct. Label:
  **PUBLISHED** (E1).

### S3 — Lossless span codecs with a corruption-rejecting reader

* **What stands.** `bitpacked` is the dependency-free default: **229,399 B**,
  **21.1% lower** than `varint`, reopen decode p50 **1.020 ms** against 3.358 ms.
  `zstd_varint` is smallest at **159,769 B (45.1% lower)** but needs `zstandard`.
  `delta16` and `packed32` are larger (78.9% and 226.7%). The ordering held on
  `dev_docs`, `bips` and `peps`. Label: **PUBLISHED** (E14).
* **Guarantee.** Lossless, with corruption rejection tested; exactness gates run
  before any clock is read (**100,000** randomized differential comparisons, **0**
  mismatches; 174 tests). Label: **PUBLISHED** (E14).
* **Cost to maintain.** Five codecs instead of one, a persisted default that must
  match the reader, a py dependency only for the smallest one, and a decode-time
  trade (bitpacked 3.3× faster to reopen than varint, zstd_varint 3.2× slower than
  bitpacked to reopen). Label: **PUBLISHED** (E14).

### S4 — Pinned receipt vocabulary (ENG-002)

* **What stands.** `_issue_receipt` now writes
  `self._generations[generation]["vocab_sha256"]` instead of the engine's mutable
  digest. One expression, `cdg/engine.py` only, no schema change, no migration, no
  change to `verify_receipt` or `verify_all_receipts`. Label: **PUBLISHED** and
  merged (E12; merge `000b276847fecc9d7f82fe0c10f170e776eee028`).
* **Guarantee.** A receipt issued for the selected generation carries that
  generation's vocabulary commitment, so it verifies immediately, after a reopen, and
  with uncommitted vocabulary growth. 7 cases pass post-repair against 3 failures and
  2 errors pre-repair; a constructed legacy-defect receipt stays byte-identical and
  still fails; an existing receipt log's earlier bytes survive new issuance. Label:
  **PUBLISHED** (E12).
* **What it does not guarantee.** **E5 stays VIOLATED.** The receipt log still has no
  independent expected tail (OD-3), a partial trailing record is still an availability
  limitation (V4), receipts are still consistency commitments and not signatures, and
  the C2 writer is still excluded. A reviewer has not recorded the repair or
  reclassified E5. Label: **PUBLISHED** (E12) and **LOCAL** (§7).
* **Cost to maintain.** One line, plus two test files and a preservation fixture; the
  fixture is constructed, not recovered from a real archive, and no archive written by
  an older release was tested. Label: **PUBLISHED** (E12).

### S5 — Byte-exact reconstruction and two receipt forms

* **What stands.** Versioned source reconstruction retains every revision's exact
  UTF-8 bytes and rebuilds them from independently compressed frames plus descriptors;
  two separate receipt forms exist. Byte-span receipts (R32 lineage) bind
  `(generation, source digest, byte range)` and **require** the receipt generation to
  equal the reader's manifest generation. Whole-revision rank receipts
  (R119/R129/R151 lineage) bind `(revision id, source digest, score, query, cutoff,
  ledger prefix, origin commitments)` and **tolerate** a newer archive than their
  cutoff. Label: **PUBLISHED** (E21); the underlying rounds are not re-checked here.
* **Guarantee.** Byte identity within a generation, and consistency commitments, not
  signatures; no semantic truth, no authorization, no ACL. Label: **PUBLISHED** (E21).
* **Cost to maintain.** Two implementations with different fields **and different
  refusal rules**; the records warn that combining them, or porting one form's
  generation-equality rule onto the other, describes software CDG does not have.
  Label: **PUBLISHED** (E21).

---

## 3. Negative results, each with its scope

### N1 — CDG-FB-003: bounded negative on a 1.25× / 20% target

* **Scope.** Frozen `bips` cohort (32 revisions) for the equivalent-baseline target;
  `dev_docs` for fitting, `bips` for policy choice, `peps` (17) and `rfcs` (100) used
  for confirmation **after repeated evaluation runs**, which the acceptance record says
  makes them repository-disjoint out-of-family results, **not an untouched prospective
  confirmation**. Label: **ACCEPTED** (E15), **PUBLISHED** (E14).
* **Result.** 1.25× speed and 20% lower durable storage were not achieved (B11). The
  learned Lagrangian policy did not beat constant all-compact: on `rfcs` selected /
  all-compact **0.998 [0.979, 1.019]** while storage was 31.9% vs 32.0% lower; on
  `peps` the two were identical at 13/17 compact revisions. Compact updates cost
  **2×** positional (31.1 vs 15.8 ms p50 on validation). Compact p50 targets were
  missed on validation (2.05×) and on both confirmation families (2.31–3.25×).
  Label: **PUBLISHED** (E14), accepted wording **ACCEPTED** (E15).
* **What the acceptance explicitly does not certify.** Independent experimental
  reproduction, implementation correctness, statistical equivalence, causal
  representation advantage, general algorithmic superiority, novelty, cryptographic
  authentication, power-loss durability. Open items are listed in E15. Label:
  **ACCEPTED** (E15).
* **Record status.** The acceptance entry calls itself **provisional** and says it
  must not be upgraded in place, and **no merge was made**. It is committed on branch
  `research/cdg-fb-003-r1` (acceptance commit `3997153b7a9e797cf74598466d839d5597d6bef1`,
  branch head `ab62846ef256f74458acca30847995345312a7f8`), not on `main`. Label:
  **PUBLISHED**, not merged.

### N2 — CDG-SCALE-001: the limits, and why it records no failure

* **What it found.** All five clauses passed at all three sizes (3/3 sizes, 5/5
  clauses each). No size failed, so the task records **no failure and no ceiling**; the
  largest tested size is 10,000 frames and **that is not a limit**. Label:
  **PUBLISHED** (E4).
* **Its own limits.** One machine, one generated corpus family (nested prefixes, so
  three nested points cannot establish a trend), one frame size class (2.7 KB vs the
  older record's 22.8 KB, an ~8× change in size **and** count that the design cannot
  separate), B=32 only, page cache warm (in-memory caches cleared, not storage cold),
  five cold-query pairs (descriptive, not a gate), equivalence sampled at 0.8% of
  active frames at 10,000, and the byte budget never exercised. Label: **PUBLISHED**
  (E4).
* **Record defects it states itself.** The result JSONs carry **no run record** (no
  UTC timestamp, run id, command line or commit sha), so "one run per size" cannot be
  checked from the artifacts; the reviewer reproduced the deterministic fields of two
  sizes exactly and **not** the timing; the S2 fallback counter reset is redundant
  where an assertion would be stronger. Label: **PUBLISHED** (E4) and **REVIEWED**
  (E8).
* **Frozen-protocol correction.** `PROTOCOL.md` read `source_frame_size=4096` as a
  source length and predicted a 0.4 GiB store at ~9% side-cars; the sources were
  3,650–3,653 B, the build 48.8 MB, and the share 20.2%. The protocol stays frozen and
  unrewritten; the correction is in the record. Label: **PUBLISHED** (E4, E5).

### N3 — CDG-PRUNE-001: no such record exists in this repository

* **What the assignment states.** That CDG-PRUNE-001 recorded a prior-art kill: the
  generation-interval rule is exact on the active scope but prunes no frame; forty
  metadata classes show no commit-metadata-only rule can skip a live frame; the
  content-aware guarantee is prior art.
* **What I found.** No record with that identifier, and no such content, exists in any
  branch, tag or commit reachable from this clone. Checks run on 2026-12-14: the API
  tree listing of `main` (1,996 entries, `truncated: false`) contains **no path
  containing "prune"**; `git log --all -S"CDG-PRUNE"`, `-S"generation-interval"`,
  `-S"metadata classes"`, `-S"metadata-class"` and `-S"prunes no frame"` each return
  **no commit**; a tracked-file grep for `PRUNE`, `generation-interval`, `metadata
  classes` and `content-aware` returns **no match**; the research index, the campaign
  register and CDG-DISCOVERY-001 name no such campaign. Labels: **LOCAL** (searches),
  **PUBLISHED** (E21, E15, E22 contain no such campaign).
* **Consequence.** The described kill is **not consolidated here**, because a kill I
  cannot read is not evidence. It is listed as **unknown** in G4 and in §7. The
  nearest recorded work on frame retention and skipping is the receipt-population
  retention problem in CDG-DISCOVERY-001 (G6), which is a different question. Label:
  **LOCAL**.

### N4 — CDG-RQ-003: signed boundary cancellation is exact but does not win

* **What stands exact.** SBC returns the exact phrase-count difference for every
  verified alignment and every phrase length `1..L` (**PROVED + TESTED**; 1,950,750
  distinct pair-phrase tests, 5,852,250 API comparison calls, 0 mismatches, total
  arithmetically derived from author-reported assertions). Label: **PUBLISHED** (E18).
* **What kills it as a contribution.** It is **16.8% larger** pooled than the
  path-compressed radix trie (151.1% larger at `L=4`, 42.8% at `L=8`, 22.6% smaller at
  `L=16`); pooled amortized speed is **0.511×** the selected control (0.389× median),
  and no `L` or density slice reaches 1.25×; the arm that stores nothing and rescans
  both revisions has the smallest corrected work on both families. 83.0% and 54.6%
  figures are counter comparisons, not total work. Label: **PUBLISHED** (E18).
* **Scope.** One synthetic family plus one committed-text family; the second
  committed-text family could not be evidenced (its preregistered Git paths have one
  commit each), so G8 evidence is **INCOMPLETE**; construction comparison is not
  matched; no independent experimental replication. Label: **PUBLISHED** (E18).

### N5 — CDG-RQ-006: rank transitions reduce to published models

* **The kill.** Single-term BM25 ranking under a changing average length is kinetic
  sorting with at most one crossing per pair; two-term is projection order / allowable
  sequences when the average length is fixed; the maximum number of reversals is
  `C(N-1,2)`, attained for every `N ≡ 0 (mod 4)`, `N ≥ 8` — the trivial bound, attained.
  Every kill condition applies. Label: **PUBLISHED** (E16).
* **What is not established.** Exact attainability for every `N`; a two-term instance
  where both terms contribute and all pairs reverse (U1); an incremental maintenance
  algorithm (U2, outside scope). **Numerical verification claims were withdrawn**: the
  shell checks were not committed and one used a different replacement length. Label:
  **PUBLISHED** (E16).
* **Scope.** Algebraic reduction only: no frozen experiment, no oracle, no benchmark,
  no corpus, no `results.json`. The record says "no numerical verification is claimed".
  Label: **PUBLISHED** (E16).

### N6 — CDG-COLD-001's retained negatives

* C2 (per-token directory) and C3 (column-wise layout) **do not survive screening**,
  though all five candidates passed exactness and the read-set check on all 96 reads.
  C2 reads the fewest bytes and is 4.8× slower than C1; C3 removes the spans section
  and still lands at 10.4 ms. Label: **PUBLISHED** (E1).
* The flag is **slower when warm** (warm query p50 40.08 → 42.31 µs), loses
  **whole-frame verification** on the partial path, and the memory budget bounds an
  **estimate** and not RSS. Label: **PUBLISHED** (E1).
* The cold frame's **absolute** time is not stable between runs (+6% to +27%), which is
  why every speedup is a paired ratio (B1, B3). Label: **PUBLISHED** (E1).

---

## 4. Prior-art boundaries

For each line: what a known method already gives, with the references the records
name, and what remains open **according to the record that checked it**. Where a
record says no gap survives, this register does not claim one. All prior-art checking
below is the records' work, not mine; the records state their own reading limits.

### P1 — Historical and time-travel BM25

* **What is already given.** Time-dependent scoring over versioned collections with
  temporal coalescing; durable top-k under document replacement; the causal chain
  "global statistic change → ranking change" as a stated observation.
  Berberich, Bedathur, Neumann, Weikum, *A Time Machine for Text Search*, SIGIR 2007,
  pp. 519–526, doi:10.1145/1277741.1277831. U, Mamoulis, Berberich, Bedathur, *Durable
  Top-k Search in Document Archives*, SIGMOD 2010. *Reproducible Hybrid Time-Travel
  Retrieval in Evolving Corpora*, 2024, arXiv:2411.04051,
  doi:10.1145/3673791.3698421. Label: **PUBLISHED** (E17).
* **Reading limit the record states.** Full texts of the 2007 and 2010 papers were
  **not** read; statements are limited to abstracts and search excerpts. Label:
  **PUBLISHED** (E17).
* **What remains open.** Nothing this line claims. CDG's historical ranking is
  rebuild-equivalent FTS5 BM25 with deterministic tie-break, which is the same scoring
  setting, not a new theorem. Label: **PUBLISHED** (E17, E16).

### P2 — Parametric and kinetic sorting

* **What is already given.** Kinetic sorted lists with one crossing per pair and
  `O(1)` swaps per pair (Basch, Guibas, Hershberger, *Data Structures for Mobile Data*,
  J. Algorithms 31 (1999) 1–28); tight bounds showing subquadratic maintenance yields
  no significant speed-up over the trivial time (Abam, de Berg, *Kinetic Sorting and
  Kinetic Convex Hulls*, Computational Geometry 37 (2007) 16–26,
  doi:10.1016/j.comgeo.2006.02.004); projection order as an allowable sequence
  (Goodman, Pollack, *Allowable Sequences and Order Types*, 1993). Label:
  **PUBLISHED** (E17).
* **What remains open.** The single-term case is an instance of these; the two-term
  case is an instance only at fixed average length, where the document points move
  otherwise. No extension is claimed. Label: **PUBLISHED** (E16, E17).

### P3 — Score-bound pruning

* **What is already given.** Safe ranking decisions from per-document score upper
  bounds and a threshold: WAND (Broder, Carmel, Hershkovich, Soffer, Zobel, ICIP 2003),
  MaxScore (Turtle and Flood, 1995; Strohman, Turtle, Croft, CIKM 2005), and later
  dynamic-pruning variants. Label: **PUBLISHED** (E17).
* **What remains open.** The exact pairwise reversal condition is strictly sharper
  than the interval bound only because the interval bound is a superset; it is the
  definition of comparing two scores. A bound from per-document intervals cannot be a
  contribution. Label: **PUBLISHED** (E17, E16).

### P4 — Versioned and differential inverted indexes

* **What is already given.** Reference-plus-delta storage (Severance, Lohman, ACM TODS
  1(3):256–267, 1976, doi:10.1145/320473.320484); incremental inverted-list update
  (Tomasic, Garcia-Molina, Shoens, SIGMOD 1994, doi:10.1145/191839.191896; Brown,
  Callan, Croft, VLDB 1994); versioned delta postings with temporal coalescing
  (Zhang, Suel, WWW 2007, doi:10.1145/1242572.1242628; CIKM 2010,
  doi:10.1145/1871437.1871594; Berberich et al., FluxCapacitor, VLDB 2007; Anand et
  al., SIGIR 2012, doi:10.1145/2348283.2348318); differential inverted lists for
  near-copy collections (Claude, Fariña, Martínez-Prieto, Navarro, Information Systems
  61:1–23, 2016, doi:10.1016/j.is.2016.04.002). Label: **PUBLISHED** (E19).
* **What remains open.** All of these are term-level or document-level; the records
  found none that indexes a **difference of phrase counts**. That is a statement about
  what the search found, not a proof of novelty. Label: **PUBLISHED** (E19).

### P5 — Compressed self-indexes and document listing on repetitive collections

* **What is already given.** The r-index in `O(r)` space with count in `O(m log log n)`
  (Gagie, Navarro, Prezza, J. ACM 67(1):2, 2020, doi:10.1145/3375890); relative suffix
  trees (Farruggia, Gagie, Navarro, Puglisi, Sirén, The Computer Journal
  61(5):773–788, 2018, doi:10.1093/comjnl/bxx108); universal compressed text indexing
  (Navarro, Prezza, TCS 762:41–50, 2019, doi:10.1016/j.tcs.2018.09.007); document
  listing parameterized by the number of differences from a base (Navarro, CPM 2017,
  doi:10.4230/LIPIcs.CPM.2017.4), the closest prior art the record found. Label:
  **PUBLISHED** (E19).
* **What remains open.** None of these answers a difference of counts with a sign over
  changed starts; the record explicitly refuses any superiority claim over them. The
  Stage 0 comparison verdict is **PROVISIONAL**, never "passed". Label: **PUBLISHED**
  (E18, E19).

### P6 — Tamper-evident logs, for the receipt-log question

* **What is already given.** History trees and the requirement that tamper-evidence
  needs auditing, with constant client state reached by sharing commitments (Crosby,
  Wallach, *Efficient Data Structures for Tamper-Evident Logging*, USENIX Security
  2009, §2, §3, §8); signed tree heads, inclusion and consistency proofs, and a final
  signed head for a closed log (RFC 9162, §§2.1, 4.1, 4.10). Label: **PUBLISHED**
  (E22).
* **Where the record says these do not apply.** Both assume an operator that
  **publishes** heads to clients or monitors that audit them, and a client whose state
  is a signed head. CDG has one process that is both writer and verifier, receipts are
  consistency commitments and not signatures, and there is no auditor — so the prior
  guarantee is not merely unproven for CDG, it is **vacuous**: no commitment exists for
  the suffix. Label: **PUBLISHED** (E22).
* **What remains open.** A publication-cadence contract, not a research question; the
  record assigns no engineering obligation from it. Label: **PUBLISHED** (E22).

---

## 5. Unresolved algorithmic gaps

**Preamble from the records.** The engineering audit classified every limitation it
found as class A (implementation defect), B (known mechanism applied incompletely) or C
(missing harness), and states **"No category D finding exists."** The last discovery
pass derived six candidate questions from properties CDG must hold and **killed all
six**; nothing survives. So no item below is a demonstrated algorithmic gap. They are
questions the records leave open, each with the evidence that keeps it open.

### G1 — Can a partial read reach the cold-frame ceiling while still verifying the whole frame? — **untested**

* Evidence that it is open: the ceiling of **99.89%** is measured, but the record states
  that verifying a digest over bytes you did not fetch "needs a Merkle tree over the
  frame, which this format does not claim". No attempt is recorded, no format exists,
  and the contract tells the caller that a change outside the fetched regions is not
  detected. Labels: **PUBLISHED** (E1).
* Why it is not merely engineering: the fence is a verifiable-data-structure design
  choice with a storage cost, not a defect in the code. Nothing in the three audits
  reduces it to a known applied-incomplete mechanism. Label: **PUBLISHED** (E11, E1).

### G2 — Which block size should the flag choose, and on what evidence? — **untested**

* Evidence: B=32 is the default and the only size measured at scale; the coarse index
  is **not monotone** in B (B=8 is 2.3× faster and stores 3.8× the side-car; B=128 is
  2.7× the time of B=32); block selection is "still not built" and is an owner
  decision. Labels: **PUBLISHED** (E1, E4).
* Gap size, stated honestly: one 2-point trade at one store; no rule, no frozen
  criterion. Label: **LOCAL** (reading of E1, E4).

### G3 — Does the 16 MiB byte budget bind before the 64-entry index cache on a workload with large posting lists? — **untested**

* Evidence: at 10,000 frames the peak was **5.86%** of budget and **all 4,680
  evictions** came from the 64-entry parsed-index cap; the posting cap (1,000 of 4,096)
  and the byte budget were never reached. The record names the large-posting-list
  workload as the case where the byte budget binds and says that case is not this
  task. Labels: **PUBLISHED** (E4, E6).

### G4 — Is there a commit-metadata-only rule that can skip a live frame? — **unknown**

* Evidence that it is open: the assignment states a kill for this question, but **no
  record of it exists** (N3). No measurement, no proof and no counterexample is
  reachable in this repository. Nothing here supports either a yes or a no.
* What would settle it: a stated rule, the population of metadata classes it was tested
  over, and the live frames it would skip — none of which I can read. Label: **LOCAL**
  (searches in N3), with **PUBLISHED** absence (E21, E15, E22).

### G5 — Is the binary lower bound `R(n) = Ω(√n)` for attractor repair with a retained
witness established? — **unknown**

* Evidence: the 2025 construction is witness-preserving and gives
  `r ≤ ⌊√n⌋ + ⌈√n⌉ + 2` over binary strings, so that upper bound is a corollary, not a
  gap; the 2023 `Ω(√n)` family uses an alphabet that **grows with the parameter**, so
  the binary lower bound is **not established**. Recorded as U0 and not pursued because
  the assignment forbade constructing a new family. Labels: **PUBLISHED** (E20).
* This is the one item in this section with a mathematical statement still open in a
  named regime. It is not on CDG's critical path, and the record says so. Label:
  **PUBLISHED** (E20).

### G6 — Retention of frames under a live receipt population: is the budgeted
conjunctive-coverage problem a contribution? — **killed**

* Evidence: CDG-DISCOVERY-001 derived it (C2) as a conjunctive coverage integer
  programme, noted that "a single retained frame is not enough", and killed it: no
  equivalence to a named coverage problem survives and no complexity result was
  claimed. Its nearest prior art is Pang and Mouratidis, PVLDB 1(1), 2008, §3.2–3.3 and
  §5. Labels: **PUBLISHED** (E22).
* What would give it content: a **real receipt-use trace from a deployed store**, which
  does not exist and is not admissible without owner authorisation. Labels:
  **PUBLISHED** (E22).

### G7 — Receipt-log completeness between publication points — **killed**

* Evidence: derived as C1, decided by an indistinguishability argument over two
  histories that differ only in an unpublished suffix; the remainder is a publication
  cadence decision. "None of it is a data-structure result." The record states the
  falsification that would reopen it: a verifier state that detects deletion of the
  last receipt issued after the newest published head without any additional published
  commitment. Labels: **PUBLISHED** (E22).
* Related engineering limits that this kill does not repair: OD-3 (no independent
  expected tail), V4 (partial trailing record). Label: **PUBLISHED** (E11, E12).

---

## 6. Evidence table (API-verified)

Every PUBLISHED item above resolves to a row here. Each file was read back through
`GET /repos/Satwik-P28/cdg-evidence-retrieval/contents/{path}?ref={sha}` on 2026-12-14;
the API blob sha matched the local `git rev-parse {sha}:{path}` in every row, and the
API returned the same byte content whose sha256 is printed. `HTTP 200` in all rows.

| id | file | branch | commit | blob sha | bytes | sha256 |
| --- | --- | --- | --- | --- | ---: | --- |
| E1 | `research/cdg-cold-001-partial-read.md` | `research/cdg-cold-001-partial-read` (merged `e86bc90`) | `69b4e21acf83c6cf4acf650e2bc7a931673bf608` | `28a2f84aa7c5c035df98b971614a7e5b37a4d7b1` | 44,980 | `0c04c28c61598dded28d3e0519926e3a5c27f090feada832829af84ca37736bc` |
| E2 | `research/cdg-cold-001/results/paired.json` | same branch | `4901dd771d56813e376e591ae96380d226f28d33` | `069185bad3de2c1a50676f511ec895d309deac22` | 2,708 | `5b2d4d750463f4afc933df2e444073e110a46c3e71f78a921887df613c06d9c3` |
| E3 | `research/cdg-cold-001-review.md` | `review/cdg-cold-001` | `a43b3d37730207699833d52dcc1763c95e838aa1` | `20f3bf4cbbcd57a47cdbec5cbbbba9203129f221` | 21,934 | `86854b674aef79fab0496321c3d418b90a92378627d4691089ba004a5e4ef5ae` |
| E4 | `research/cdg-scale-001/REPORT.md` | `research/cdg-scale-001` (merged `c02eef1`) | `a1a44a24638c6c5dc538ef0ef6f560b86c539a63` | `1ca1171e5455f4ee2100d4d33e3b3faf1ebfd224` | 22,318 | `1ff17c326c2e5ab7befcd7b9256d917f3d8ef3d2e48b56f30f01416a7a81a510` |
| E5 | `research/cdg-scale-001/PROTOCOL.md` | same branch (frozen before the runs) | `74500dabee1efc47608b35f743f0c1e349f3a31d` | `8dfedce4d195c871860c0e0c5567363e146aa165` | 11,245 | `9a28bbc4499f876599d572190b82d66809fdcdde736b9f465608a7f1a03eca5c` |
| E6 | `research/cdg-scale-001/results/scale-10000.json` | `main` | `c02eef12ab8f907506e6d8387a5f334269ef7e4f` | `2b2bf5c282c16f93135bd81b4639aa9fd33c20d4` | 4,679 | `e26d4f61275093d0c1a483f7187f9fa3a9be8f4eab003b9c02adbe0efbf74d41` |
| E7 | `research/cdg-scale-001/results/scale-100.json` | `main` | `c02eef12ab8f907506e6d8387a5f334269ef7e4f` | `ce391357c621398c22eb9b97ecea698e4564584e` | 4,640 | `4033754a1c62022872e727f04e028c6288848567b8959d4d20d58d56ca8e93c2` |
| E8 | `research/cdg-scale-001/REVIEW-rv174-scale.md` | `review/rv174-scale-final` | `e7e9bfeb3be5c069d90d8d28e6c51aaf872f12d4` | `56d705380059e4405e4253ce6e6d5b14e1992444` | 32,093 | `2290c7195c96f24cfd54aa4b81e1542f7c8a246d91597c6eed9e1bbb752605ce` |
| E9 | `engineering/cdg-eng-001/README.md` | `engineering/cdg-eng-001-integrity-contract` | `5ccaaf6c9832fcfd7b98f25921b537dfa40f09d5` | `b6ae357f19a7a626b7e1087b30c32d275a8bf9e6` | 10,970 | `d5c6b938c931c9ee927d51da0166da2124f29d0480b6ec4e109885614c6010b1` |
| E10 | `engineering/cdg-eng-001/decision.md` | same branch | `5ccaaf6c9832fcfd7b98f25921b537dfa40f09d5` | `2119dd1d7db2b49457d6b74d86c8ef957243ab51` | 5,967 | `dde5d4eb67c77879f06709acc813235f71990e5b18ddb663ecf44e1f73eeddbb` |
| E11 | `engineering/cdg-eng-001/algorithmic-gap-audit.md` | same branch | `6a466436efcaf0ddabadca27a9acf69b7e15e27b` | `d75940348d6df75f1e880cad2264be66772599cb` | 25,047 | `7b0c34571a4b35c95a15e61b3839cae2fe73b3ec3958a527399ee39d934bea29` |
| E12 | `engineering/cdg-eng-002/README.md` | `engineering/cdg-eng-002-pinned-receipt-vocabulary` (merged `000b276`) | `000b276847fecc9d7f82fe0c10f170e776eee028` | `575b006caeb6f8d39b6341cfaeee0cc1add7cce2` | 9,068 | `d994486d16b94ccd5c31861b86977a2e91952072967c0479afcb8d4dc9aa7f28` |
| E13 | `engineering/cdg-eng-002/evidence/source-identities.txt` | same merge | `000b276847fecc9d7f82fe0c10f170e776eee028` | `b5a6da33e9a4cd1fb1a04e2e0185bc62a7a017d2` | 1,008 | `25ad64e2c5ee52b38f6763dae9654e3ee26c9e17846eb67c9aa6fb3c35626cb9` |
| E14 | `research/campaigns/freebuff-cdg-003/results.md` | `main` | `e420d476662c0b74f99863749f0ab8b92b66e9ea` | `707ffb22b2053f3ce16fc7118a3f10c4acbbc8a1` | 14,774 | `ac62b02b6d4e340372f828c74db4faf4b9291d49e726b1bc6868cae45f8e04d6` |
| E15 | `research/campaign-register.md` | `research/cdg-fb-003-r1` (head `ab62846`) | `3997153b7a9e797cf74598466d839d5597d6bef1` | `ac2872d20fc817076fbfe40b0bd772ae30db4034` | 4,015 | `bd832ae2ba40dd252f27a5c19709c704c6b62a95099c881a667fb274050eb6dc` |
| E16 | `research/cdg-rq-006/decision.md` | `research/cdg-rq-006-bm25-rank-transitions` | `58d3ccb8151ed3bcf551809ed3c90bd4ccaf1d18` | `0c4cc287904383bfca7fc4ecaa4fc69ff938b67d` | 7,875 | `102d8650beb1d641f431d1ef5aef46d803f5d14733f0b1422d53ff62fb39f4be` |
| E17 | `research/cdg-rq-006/prior-art.md` | same branch | `e799ba2b2d8877fb688cfdb4b135673d6c55463a` | `5ac9ce88a9f8943ce3940039983c9c7e83ff3810` | 6,775 | `289a4adb8dfb47e1a35da852d92bf39f49dad13d0ac86bb7e22eec6a8604a026` |
| E18 | `research/cdg-rq-003/claim-ledger.md` | `research/cdg-rq-003-signed-boundary-cancellation` | `3fa7d85c68bbadde1691a43c894dd34235adef86` | `ab2c00d6474d2ee6d4b7adce2ae0cfd6fb867320` | 8,094 | `ecfa79e966a858559f9bd774287e8e6d5a6b8eb8c26620876b22e25ff6193394` |
| E19 | `research/cdg-rq-003/prior-art.md` | same branch | `ca60d6805cec2ba6ba3a1933fef31925c109a2ca` | `f9653082c5da63f5da0d4b151e1b129ef69f42f0` | 11,717 | `b341002b945167f23a7f0dc8e77b3f98a1fe9d76bd2b7050a0969b9fc63dd561` |
| E20 | `research/cdg-rq-005/decision.md` | `research/cdg-rq-005-attractor-repair` | `955308e88012c1742f6c9fab96e9120573f78227` | `2320cd43cbafbdbc04264c79103fb1369cd5fa21` | 5,406 | `02061f39f2dbb09ac5b51b77003cc6ce129998a7b02ba45a122632b182f71650` |
| E21 | `docs/consolidation/research-index.md` | `main` | `3df04798b82eaaf61dfbc66451c5a6460c4ee891` | `d9dd5614e4926d6e02bdc8581601682947777861` | 14,763 | `187203b259db7b79a0948d4f0f8254763d060ef5b390f3dbab2ed5e36396800f` |
| E22 | `research/discovery/cdg-discovery-001.md` | `research/cdg-discovery-001` | `6bf66191a149d4b1c075377ab79c4f4e68dd12b5` | `2e8d37de6c1195caa7ad5c19b952d44d82ce77fd` | 43,350 | `6ebb6eb68746d09b0e3fa9535a21b773d8dda31a0af7ec4d2fcdcff492a9cb80` |

Reference points read through the API on the same date: `main` head
**`c02eef12ab8f907506e6d8387a5f334269ef7e4f`**; branch heads
`research/cdg-fb-003-r1` **`ab62846ef256f74458acca30847995345312a7f8`**,
`review/cdg-cold-001` **`bef49e9311594cf1c1ef5e9eedac03a201c3e39a`**,
`review/rv174-scale-final` **`e7e9bfeb3be5c069d90d8d28e6c51aaf872f12d4`**.
One API read failed: `engineering/cdg-eng-002/README.md` at `e47f10e…` returned
**HTTP 404**, so E12 uses the merge commit `000b276` instead (§7).

---

## 7. Where records disagree, and what could not be verified

### Disagreements

| # | Item | Numbers side by side | Which is later | Resolution the records give |
| --- | --- | --- | --- | --- |
| D1 | Side-car storage share | **20.2%** (SCALE-001, 2.7 KB frames) vs **9.37%** (COLD-001, 22.8 KB frames) | SCALE-001, 2026-12-14 | Different frame size class; SCALE changes size and count together, so neither number may be quoted as the general cost |
| D2 | Cold frame, absolute | recorded **14.273914 ms** vs re-measured **15.114 / 15.678 / 16.256 / 18.168 ms** | the re-measurement (COLD-001) | Not reproduced; +6% to +27%; the record uses paired ratios instead |
| D3 | Warm count query, p50 | recorded **23.740 µs** vs re-measured **26.69 / 29.59 / 31.65 µs** | the re-measurement (COLD-001) | Not reproduced; +12% to +33% |
| D4 | FB-003 speed against FTS5 | accepted wording **≈1.137×** (per-query p50) vs **1.20×** median block-total and **1.40× [1.20, 1.79]** mean block-total in the same record | same record; accepted wording is later | Estimator difference; the record says neither block estimate reaches 1.25× at the lower end, and the p50 view is the conservative one |
| D5 | COLD-001 paired frame ratio across two runs | **0.0598** then **0.0654** for the same script and the same code path | the second run (E1) | Attributed to distribution and machine noise; the digest check is 1.17% of the read and cannot produce a 9% move |
| D6 | Five-stage crash injection | `docs/consolidation/engineering-capabilities.md` cites it for `cdg/engine.py`; ENG-001 OD-2 says it belongs to the round-119/129/130 implementations | ENG-001 is later | Recorded as a scope mismatch, not a contradiction; no code was changed |

### Not verified

1. **CDG-PRUNE-001 does not exist** in this repository (N3). Its described kill is not
   consolidated, and the assignment's third negative result is therefore missing one
   of its three named items.
2. **The CDG-EXP-001 record itself is absent.** Its figures (14.273914 ms, 23.740 µs,
   57.08%, 601×) are quoted only as restated by E1.
3. **No timing except B3 was reproduced by anyone other than the author.** The SCALE
   review reproduced deterministic fields of two sizes, not timing; the FB-003 review
   is documentation-only and says experimental reproduction is outstanding.
4. **No record is ACCEPTED except FB-003, and it is provisional and unmerged.** ENG-001
   withholds acceptance; SCALE-001 says "measured, not accepted"; the COLD-001 review
   grants ACCEPT WITH CHANGES and **not** merge clearance at the reviewed head.
5. **The FB-003 review's exact reviewed sha** could not be re-read: the review file is
   referenced by E15 but I did not verify its own API read, so I claim identification
   of the acceptance, not REVIEWED status for FB-003.
6. **The reviewed head and the merged content differ.** E3 reviewed
   `7261568708b62fc95d4af1601c1e9526898e5d59`; the merged record is `e86bc90`. The
   report was revised after review, so REVIEWED applies to the reviewed head and its
   measurement, not to every sentence of the merged text.
7. **SCALE-001 revision 4** (`a1a44a2`) was not independently reviewed. The review
   closed `ab29f02` and required the R2 line reference that `a1a44a2` supplies.
8. **The FB-003 machine is not recorded**, so B11 cannot be placed on a machine.
9. **`e47f10e…` is not reachable through the API** (HTTP 404) and is absent from this
   clone's object database, so E12/E13 are read at the merge commit instead.
10. **This register's own label audit is LOCAL.** No mechanism was re-run and no
    measurement was repeated to produce it.

---

## 8. What this register does not do

It does not edit any merged record, move any file, add a measurement, change a
protocol, propose an algorithm or write manuscript text. It restates arithmetic and
reads files. Where a record is weak, the register says so with that record's own
words.
