# R233 — scientific synthesis and research-gap discovery

Scope: this is a *synthesis* of the committed programme, not a new measurement. Every
number below is traceable to a committed artifact; where a number is not committed it is
marked `[uncommitted]` and is not used in a claim. The authoritative implementations and
raw measurements take precedence over the round summaries, and three of the round-219/224
conclusions are corrected here where the artifacts disagree with the prose.

## 0. What the programme actually established

| layer | artifact | measured result | status |
|---|---|---|---|
| bounded causal source compression | `experiments/round-213/out-ap/arm-A.sqlite` | 1,122,304 B for 685 revisions of 120 AP documents; source payload is the anchor of every comparison below | established |
| compact independent positional index | `experiments/round-214/out-ap/index-pos_compact.sqlite` | 1,560,576 B (+39.1% of source) | established, corrected in R224 |
| temporal term-frequency events | `experiments/round-218` | 405,504 B index; median 16,838 µs, P95 80,978 µs @0 cache | established, slow |
| shared revision transformation (R219-E) | `experiments/round-219/out-ap/pos-E8.sqlite` | 1,056,768 B index; median 131,288 µs, P95 771,241 µs | established, access shape wrong |
| stable-segment occurrence projection (R224-P/P2) | `experiments/round-224/out-ap/k8` | P: −20.1% complete archive, P95 4,561 µs; P2: −24.0%, P95 12,064 µs | established, 2.5x slower |
| term-sliced anchors (R235) | `experiments/round-235/out-ap` | see R235 report | this sprint |
| byte-bounded cache equivalence | `experiments/round-219/cache.py` | one LRU with explicit charges for every arm | established |
| transactional/append consistency, crash recovery | R87, R88, R91, R137 | crash-consistent append, recovery from archive | established (separate paper) |
| storage-constrained evidence retrieval | R92–R98, R196 | coverage/latency frontiers; R196 compared only against matched-schema controls | established with a documented weakness |

Corrections applied in R224 and re-applied here, because a synthesis that repeats them
would be wrong:

1. The R219 claim "1.13x at equal 4 MiB" mixed a 4 MiB-budget arm with an unlimited-memory
   source arm. At equal 4 MiB the shared-transform arm is 26.43x slower than the compact
   control, not 1.13x.
2. `bench.measure` double-counted `candidates`/`verified` (`st[k] + st[k]`); no latency
   number used in this sprint depends on those counters.
3. The flat 64/96 B per-slot charge made arms A/B/C/J effectively uncapped at 4 MiB
   (65,536 slots for 13,180 terms). R224/R235 report per-position charges instead.
4. The AP "holdout" is content-disjoint from development (0 shared revision hashes,
   5-gram Jaccard 0.0065) but it is *not* unused: all 696 holdout instances were measured
   in R219/R224/R235. It is tier 3 (document-disjoint), never tier 4 (prospective).

## 1. Research graph

One section per mechanism. Fields are fixed: problem / evidence / assumptions / why it
works / why it fails / closest prior art / compatible / incompatible / remaining question.

### 1.1 Bounded causal source compression
- Problem: store every revision of every document in fewer bytes than independent zstd.
- Evidence: 685 AP revisions in 1,122,304 B; Flask 273 revisions in 323,584 B.
- Assumptions: revisions form a chain; the anchor of a chain is itself recoverable.
- Works because: adjacent revisions share most tokens, so a delta chain never re-pays for
  unchanged text.
- Fails when: edit distance is large or revisions are long-lived divergences (measured on
  NewsEdits, R136) and depth grows without a bound.
- Prior art: xdelta3, git packfiles, Relative Lempel-Ziv.
- Compatible: every index here (all of them anchor on it); byte-bounded application cache.
- Incompatible: none, but a deeper chain prices reconstruction latency.
- Remaining question: whether a *resource contract* on the chain (depth, replay, activated
  bytes) can be enforced at construction time (R237).

### 1.2 Historical BM25 reconstruction
- Problem: answer a ranked query exactly as it would have been answered at a past cutoff.
- Evidence: `experiments/round-219/bench.py` scores every arm through the same
  `scoring.py`; `oracle-workload-ap.json` pins the ranked output of 696 instances.
- Assumptions: the active population at a cutoff is well defined (last revision ≤ cutoff).
- Works because: df, dl and avgdl are recomputable from the active snapshot.
- Fails when: the index cannot express per-cutoff statistics without a full snapshot.
- Prior art: He–Suel versioned indexes; Lucene snapshots; TimIR.
- Compatible: all positional layouts; incompatible with content-only indexes.
- Remaining question: whether statistics can be reconstructed at bounded cost rather than
  scanned (partly R120/R218, still open for positional arms).

### 1.3 Content-equivalent indexing
- Problem: two documents with identical content should not pay twice.
- Evidence: R150 content quotient index; R152 token equivalence. In AP and Flask the
  *anchor content* duplicate rate is measured in R235 and is 0 for both corpora.
- Assumptions: content equality is decided on token ids, not bytes.
- Works because: dedup is exact and free when it applies.
- Fails when: the corpus has no duplicate documents (the measured case here).
- Prior art: content-addressed storage, git object store, PISA's document reordering.
- Compatible: projection anchors (a duplicate anchor may share one posting list).
- Remaining question: does dedup interact with projection at all outside encyclopedic
  collections (unanswerable on the available corpora).

### 1.4 Temporal term-frequency events
- Problem: store df and tf per revision without storing positions.
- Evidence: 405,504 B index, median 16,838 µs (R218).
- Assumptions: BM25 without phrase queries needs no positions.
- Works because: the event stream is tiny compared to full positions.
- Fails: any phrase/adjacency query needs positions, and the event decode is the whole
  history for a term.
- Prior art: He–Suel per-version df lists.
- Compatible: as a *candidate* stage in front of a positional stage (R219-I, R227 blocks).
- Incompatible: exact phrase counting without a fallback.
- Remaining question: whether a single checkpoint layout can serve both the df stage and
  the positional stage (R239, not attempted).

### 1.5 Temporal positional compression
- Problem: positions for a term at a cutoff without storing every revision's list.
- Evidence: R219 arms A–J; the best byte result (E8, 1,056,768 B) is also the slowest.
- Assumptions: the alignment between revisions is monotone and computable offline.
- Works because: an edit moves every later occurrence by the same offset.
- Fails because: the *access shape* is per-document chains, so a term query walks 120
  document chains (88% of profile time in R224 is decoding irrelevant position lists).
- Prior art: He–Suel fragment partitioning; Navarro differential lists.
- Compatible: stable-segment projection (R224), term-sliced anchors (R235).
- Remaining question: whether per-revision storage can beat per-anchor storage once the
  access shape is fixed.

### 1.6 Shared revision transformations
- Problem: store each revision's movement once instead of once per term.
- Evidence: xmap is 21,754 B for 550 non-anchor revisions (R224, k=8).
- Assumptions: one map per (doc, revision) is enough for every term.
- Works because: the movement is term-independent.
- Fails: applying it per term re-decodes the anchor vector (R224 profile).
- Prior art: persistent segment trees, piece tables, interval maps.
- Compatible: any anchor store; incompatible with non-monotone reuse (an occurrence copied
  to two places must become an exception).
- Remaining question: whether the map can be *shared across terms in one pass* (R236).

### 1.7 Stable-segment occurrence projection
- Problem: term-addressable reads of a document-shared alignment.
- Evidence: R224 P/P2; R235 PB/SL/SC.
- Assumptions: positions of a term at revision s = image of its anchor positions through
  the composed map, plus absolute exceptions.
- Works because: 550 of 685 revisions pay a 21,754 B map instead of a full positional list.
- Fails when: the anchor vector is document-major, which is the R224 failure.
- Prior art: He–Suel 2012 positional fragment deltas; RLZ relative pointers.
- Compatible: term-sliced anchors (R235) — the fix; content dedup.
- Incompatible: run-length/grammar self-indexes that cannot answer BM25 at a cutoff.
- Remaining question: does the projection survive a *vocabulary-churning* corpus (Flask
  chunk is the only evidence so far).

### 1.8 Compositional tokenization
- Problem: token counts change between tokenizers, so historical positions are
  tokenizer-relative.
- Evidence: R187/R152; `c.TOKENIZER` pinned in every archive's meta.
- Assumptions: one tokenizer per archive.
- Works because: positions are only compared within one archive.
- Fails: cross-archive comparison needs re-tokenization.
- Prior art: standard IR practice; not a contribution.
- Compatible: everything; incompatible with mixing archives.
- Remaining question: none scientifically; it is a correctness requirement.

### 1.9 Signed phrase corrections
- Problem: exact phrase frequency without materialising all positions.
- Evidence: R213 signed n-gram archive **failed**: too many phrase-specific corrections.
- Assumptions: the correction set is small relative to the position volume.
- Works because: most phrases are unaffected by most edits.
- Fails because: the archive must persist corrections for phrases it was never asked
  about, which is the R213 storage blow-up.
- Prior art: positional intersection; WAND-style pruning.
- Compatible: computing corrections *at query time* from the map (R238).
- Remaining question: whether query-time correction is cheaper than positional
  intersection in practice (R238, not executed in this sprint).

### 1.10 Adjacency rejection
- Problem: reject candidate documents for a phrase without reading their positions.
- Evidence: R126/R127 boundary counts.
- Assumptions: stored adjacency information is a *necessary* condition.
- Works because: rejection is output-sensitive and cheap.
- Fails: a stored adjacency relation can reject but cannot establish frequency; unknown
  must mean verify.
- Prior art: block-max WAND, positional pruning.
- Compatible: any exact fallback. Incompatible with treating the summary as exact.
- Remaining question: what rejection rate justifies the metadata bytes (measured only for
  bigrams in R219, where `bigram-independent` lost on storage).

### 1.11 Query-addressable compressed blocks
- Problem: a compressed archive must answer one term without decoding the archive.
- Evidence: R109 seekable postings; R235 block sweep (1/2/4/16/64 terms per frame).
- Assumptions: random access requires independently decodable frames, not offsets into a
  monolithic frame.
- Works because: per-frame framing costs ~13 B and buys independence.
- Fails when: the frame is per term per document (18,360 frames on AP: +249,856 B).
- Prior art: PISA block codecs, Lucene terms dictionary + postings slices.
- Compatible: term-sliced anchors; incompatible with document-wide checkpoints.
- Remaining question: the optimal block size under a *storage* objective, which R235
  measures as a curve and which is dataset-dependent.

### 1.12 Selective index materialization
- Problem: which representation to build for which unit.
- Evidence: R139 query materialization; R219 frontier; R222 greedy marginal selection.
- Assumptions: marginal cost/benefit is estimable per unit.
- Works because: unit costs differ by orders of magnitude (21,754 B of maps vs 295,588 B
  of exceptions).
- Fails when: decisions interact (dictionary growth, shared anchors).
- Prior art: materialised-view selection, facility location.
- Compatible: everything. Remaining question: R240 (not executed).
- Known negative: R197–R205 learned selection over an inferior search space did not help.

### 1.13 Physical storage budgeting
- Problem: charge every byte that survives finalization, not just payload.
- Evidence: R224 audit found SQLite page overhead of 38% over the sum of payloads
  (917,504 B file vs ~600 kB of blobs); R235 reports both.
- Assumptions: the file is the archive.
- Works because: page alignment, indexes and free pages are real.
- Fails: payload-only accounting systematically flatters fine-grained layouts (R235 SL1).
- Prior art: standard DB engineering; the *reporting discipline* is the contribution here.
- Remaining question: none; it is a reporting requirement.

### 1.14 Byte-bounded application caching
- Problem: compare arms at equal memory.
- Evidence: `cache.py` charges tokens, postings, positions, vectors; measured RSS reported
  beside the estimate.
- Assumptions: the charge model approximates CPython residency.
- Works because: it removes the R217 defect (4,096 *entries* vs 4 MiB).
- Fails: the charge model is an estimate; RSS is 44.6 MB at 4 MiB budget for the control,
  so the cache is not the process.
- Prior art: buffer-pool equivalence in DB benchmarking.
- Remaining question: whether decoded-position caches should use a compressed resident
  representation (not attempted).

### 1.15 Historical evidence commitments
- Problem: an answer must be verifiable against the exact historical source.
- Evidence: R119 receipts, R128 verified ranking, R184 pinned FINAL_RESULTS.
- Assumptions: content hashes are stable identifiers.
- Works because: receipts bind ranking → tf → source bytes.
- Fails: a receipt cannot prove the archive was not rebuilt inconsistently.
- Prior art: provenance systems; not IR-standard.
- Remaining question: receipts for *projected* positions (R235 positions are derived, and
  the receipt chain currently stops at the anchor).

### 1.16 Transactional source/index consistency
- Problem: an append must leave source and index agreeing.
- Evidence: R137 transactional pack, R145 dedup, R146 batch verification.
- Assumptions: single-writer append.
- Works because: both sides commit in one transaction.
- Fails: projection adds a *derived* dependency (map), which must be invalidated together
  with the anchor (R235 caches key on (doc, seq), so a re-anchor invalidates cleanly).
- Prior art: WAL, MVCC.
- Remaining question: append cost of the projection (R240, not executed).

### 1.17 Storage-constrained RAG evidence retrieval
- Problem: which evidence survives a storage budget.
- Evidence: R92–R98; R196 compared only against matched-schema controls (a documented
  weakness, corrected only in part).
- Assumptions: retention policy is the variable.
- Works because: coverage degrades gracefully.
- Fails: weak baselines overstate the benefit.
- Prior art: DPR/ColBERT-style retrieval under budget; not comparable here.
- Remaining question: R244 (not executed; no dataset access in this environment).

### 1.18 Decompression-constrained evidence accessibility
- Problem: evidence access under a decode budget.
- Evidence: R194/R195/R196 triple budget.
- Assumptions: decode cost is measurable per access.
- Works because: it separates storage from decode.
- Fails: without a per-access contract the budget is a global accounting fiction.
- Prior art: none directly; this is the closest thing to an original contract.
- Remaining question: R237 formalization (partly executed in R224/R227).

## 2. Interactions that produce a capability neither mechanism has alone

1. **Term-major anchor + document-shared map (measured, R235).** The map alone (R219-E)
   gives bytes without term-addressability. Term-major postings alone (the compact control)
   give addressability without map sharing. Together: 20% fewer bytes *and* a per-term read
   that decodes one anchor list instead of one anchor list per document. This is the only
   interaction in the programme that changed the Pareto front in this sprint.
2. **Projection + content dedup.** If two documents share an anchor, the posting list and
   the map are both shareable. Measured duplicate rate is 0 on both available corpora, so
   the interaction is currently untestable — an honest ceiling, not a result.
3. **Tx event stage + projected positional fallback.** Candidate generation from the 405 kB
   event index, exact verification from the projection. Not implemented; the risk is that
   the event index already costs 16,838 µs median, more than the whole compact index.
4. **Blocked (measured, negative): phrase-specific persistence (R213) + projection.** R213
   failed on correction volume; the projection already removes the need for persisted
   phrase corrections.

## 3. Candidate hypotheses

| id | hypothesis | significance | novelty | feasibility | falsifiable by | expected gain |
|---|---|---|---|---|---|---|
| H1 | Term-addressable anchor slices remove the projection's latency penalty at equal storage | high (it decides whether the projection is usable) | medium (block layout is engineering; the *measurement at equal bytes* is not in the literature) | high | P95 within 20% of the compact control at 4 MiB with ≥20% archive savings | 2.5x latency, 0% bytes |
| H2 | Per-term resource contracts (depth, replay, activated bytes, logical bytes) admit a storage-cost curve | high (a systems contract, not a codec) | medium-high | high (extends R227 contracts) | a contract that is never violated but cannot be met cheaper than unbounded | unknown bytes for a proof of bounded access |
| H3 | Occurrence projection is output-sensitive: work = O(a log I + a + e + o), independent of document length | high (turns an engineering trick into an algorithmic statement) | medium (related to rank/select bounds; not stated for projection) | high (the implementation already is) | a workload where work grows with document length at fixed a, e, o | explains and bounds the R235 tail |
| H4 | Edit-region phrase correction (m−1 halo) is exact and avoids positional intersection | medium | low-medium (piece-table / halo is known) | medium | a counterexample phrase whose survivors cross a halo boundary | unknown |
| H5 | Joint source+index admission yields a Pareto point unreachable by independent admission | high if true | high | low (needs a full optimizer) | an instance where independent admission dominates | none demonstrated |

Ranking by significance × feasibility, with falsifiability: **H1 > H3 > H2 > H4 > H5**.

Selected for substantive implementation in this sprint: **H1** (R235, primary) and **H3**
(R236, as a conditional bound plus instrumented validation on the R235 archives). H2 is
executed at the *measurement* level (contracts are reported per layout) but its admission
algorithm is left as specified future work; H4 and H5 are specified and left.

Justification for the selection rule the brief imposed ("rank by significance, novelty,
feasibility, falsifiability, expected improvement over strong baselines"): H1 is the only
hypothesis whose failure mode is already measured (R224's 2.5x), whose baseline is the
strongest available control, and whose budget is one hour. H5 is the most novel and the
least falsifiable within the budget; promoting it would have produced prose, not evidence.

## 4. What this round did not do

- No new dataset was acquired (no network dataset access in this environment; R242 is
  therefore not executed and no cross-domain claim is made).
- No external compressed-index implementation is executable here (PISA/FastPFor/Stream
  VByte are not vendored), so no external baseline and no codec claim (R243 partial).
- No figures were generated (nothing was visually inspected).
