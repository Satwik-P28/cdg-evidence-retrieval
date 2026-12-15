# CDG-LOOKUP-001 — prior-art screen, written before any implementation

Status: **closed as a prior-art negative** —
`KILLED_BY_PRIOR_ART_AS_METHOD_CLAIM`. No candidate is implemented, no protocol
is frozen, no benchmark is run, no re-measurement is authorised and no paid
source is contacted. Zero spend. This file is the only artefact of this task.

**Consultant ruling, 2026-12-15.** Close the screen. The narrow empirical
opportunity recorded in §4 is **not pursued**: it would only characterise
adoption of an established lookup method inside an already well-studied synthetic
workload, which is not enough research value against the tracejit economics
question, the priority. Future adoption of ordinary lookup optimisations is
engineering maintenance, justified by a demonstrated user need, not by a search
for novelty. CDG returns to maintenance mode. No new question is opened and no
follow-up is proposed.

Markers: **LOCAL** = read in this repository at `main` = `4e26a827` during this
task. **PUBLISHED** = read from a named source during this task, on 2026-12-15,
either the full text or the abstract and reference list named in §3. Nothing here
is marked reviewed or accepted. This screen edits no existing record and touches
no CDG-COST-002 or CDG-ROUTE-001 file.

## 1. The question, the metric, and the baseline

The consultant authorised one narrowly bounded opportunity. The question is:
**does a batched lookup of sorted query token ids reduce authenticated
partial-read latency, compared with the strongest established lookup methods,
without additional durable storage and without weaker integrity?**

The mechanism under consideration is the one the repository has: `cdg-pblock/3`
stores a fixed-size entry per block of posting records (`cdg/partial_frame.py:80`,
`ENTRY_BYTES = 44`), and `FrameBlockIndex.read_tokens` (`:511`) walks the
requested ids in sorted order (`for token_id in sorted(wanted)`, `:561`) but runs
**an independent binary search for each id** (`_hint`, `:440`, one `_entry`
`pread` at `:422` per probe) over the whole entry table, with a per-lookup entry
cache. The candidate is to replace those `k`
independent searches with one monotone pass — finger or galloping from the last
position, or a merge of the sorted id list against the sorted entry table — and
to keep the same digests.

**The exact metric.** Latency of the partial path on the cells that already
exist, as CDG-COST-002 defines them (**LOCAL**, `research/cdg-cost-002/REPORT.md`
§3, §6.2, `results/cost-model.json`): the **median paired ratio
`t_partial / t_full`** per cell (3 documents × 3 rounds, 8 pairs per cell) on the
same 15-frame synthetic family, B = 32, both page-cache profiles, judged at that
record's **0.0032 resolution floor** (§5.2). The supporting scalar is the fitted
per-token term **`κ`**, 1.99 / 2.57 / 4.10 / 5.50 / 3.02 µs per token id at
S1…S5 (warm), and its directly measured analogue at S1: 128 extra token ids cost
266 µs warm and 244 µs dropped, i.e. **2.08 and 1.91 µs per extra id with no
extra byte fetched** (§6.3).

**The baseline it would have to beat, with the numbers.** CDG-COST-002 leaves
the partial read losing in two classes, and only there:

| cell | θ | ratio warm (95% interval) | ratio dropped | what the record attributes it to |
|---|---:|---:|---:|---|
| S1 `all` | 0.537 | **1.126** [1.093, 1.197] | 1.158 [1.139, 1.222] | 144 tokens × ~1.88 µs of side-car search = 241 µs of a 612 µs body (39%), against a 606 µs full decode |
| S2 `all` | 0.527 | **1.047** [1.002, 1.070] | 1.066 [1.023, 1.076] | 394 tokens × ~2.6 µs against a 2,102 µs full decode |
| S3 `all` | 0.497 | 0.970 | 0.980 | a win of only 2–3%; the token term eats the decode saving |

The measured crossing is θ = **0.536** at S1 and **0.511** at S2 (warm), and
there is **no crossing at S3, S4 or S5**. So the claim a candidate would have to
establish is narrow and numeric: **bring S1 `all` and S2 `all` below 1.0, and
move or remove the θ crossing, on the same cells, with an interval clear of
0.0032** — and do it against the strongest published lookup method, not against
the current code.

**Why that baseline is not the strongest method.** The `κ` above is fitted
against *this* implementation's per-id binary search over 44-byte entries fetched
one `pread` at a time (`_entry`, one syscall per probe). That is not the
strongest established method for the same job; it is the method the code happens
to use. Any head-to-head must include the alternatives in §2.1, or the
"improvement" is measured against a straw man.

**The two side constraints, made numeric** (**LOCAL**, same files).

1. **No additional durable storage.** The durable cost is `S = 112 + 44·n_blocks`
   bytes per frame: 376 B at S1 (6 blocks) and 2,884 B at S5 (63 blocks), i.e.
   32.4% of a 1.2 KB frame down to 1.2% of a 231 KB frame (§6.1). The entry table
   *is* almost the whole side-car, so a "read the table once" strategy costs at
   most 2,884 B, which at the measured read term is 0.35 µs warm and 1.4 µs
   dropped — negligible against `v_S` = 44–51 µs. A candidate that adds a second
   durable structure must charge that structure against 376–2,884 B, and
   Culpepper and Moffat's auxiliary index (2 bits per pointer, §2.1) is the
   cheapest published version of that.
2. **No weaker integrity.** The contract is: header digest over magic, identity
   and ten fields; one `SHA-256(domain ‖ identity ‖ block index ‖ offset ‖ span
   ‖ first token id ‖ region bytes)` per block; **the binary search is a hint**
   and the selected block must authenticate the result; absence is proved by an
   authenticated first-id, failing closed. A batched search changes no byte of
   this, so the constraint is satisfied by construction — it is a constraint, not
   a contribution.

**Where the CDG-ROUTE-001 numbers are.** `research/cdg-route-001/` is **not on
`main`** at `4e26a827`; it is on branch `research/cdg-route-001`, draft PR #182,
and its own text says it does not bypass PR #181's acceptance gate. Its
per-unit decision charge (0.29–0.32 µs per unit at the state medians, a fitted
route at 2.84 µs per decision, 3,092.6 µs warm over 540 units) is therefore
**not** used as a baseline in this screen. Nothing below depends on it.

**What would not count as a result.** A per-token cost reduction that leaves the
full arm unchanged is arithmetic, not a finding. The `all` levels at S1 and S2
already read the same 5 blocks and 53.4–53.7% of the frame as `rand16`; the sign
there is decided by the token term alone (§6.3). So a batched lookup is expected
to move exactly those two cells and nothing else. If it does not move them, the
candidate has no effect; if it moves them, the effect is a **number inside an
existing cost model**, not a new capability. That distinction is the whole
question: §4 answers it, and §5 records the closure.

## 2. The lines of work, closest first

Each entry: what the work does, and whether our distinction survives against it.

### 2.1 Batched lookup and intersection of sorted lists

This is the line that contains the candidate. The candidate is not adjacent to
this line; it is a member of it.

| work | what it does | does our distinction survive? |
|---|---|---|
| **Bentley, Yao, "An almost optimal algorithm for unbounded searching", Information Processing Letters 5(3):82–87, 1976**, doi:10.1016/0020-0190(76)90071-5, <https://doi.org/10.1016/0020-0190(76)90071-5> | Introduces one-sided (galloping, exponential) search: probe 1, 3, 7, 15, … then binary search the bracket, giving `2·log2(d+1)` comparisons to search a distance `d` away. This **is** the "use the last position as the lower bound" idea, from 1976, with a proof. | **No.** The per-key mechanism of the candidate is this paper. The module docstring of `cdg/partial_frame.py` cites no lookup literature; that is an omission in the code, not a gap in the literature. |
| **Demaine, López-Ortiz, Munro, "Adaptive Set Intersections, Unions, and Differences", SODA 2000, pp. 743–752**, <https://erikdemaine.org/papers/SODA2000> | Defines adaptive complexity — cost relative to the shortest proof of the answer — and gives algorithms within a constant factor of it, with galloping as the primitive. The model and the algorithms are for exactly "intersect a query set with stored sorted sets". | **No.** Batching the lookups and exploiting sortedness is the paper's subject. |
| **Barbay, Kenyon, "Adaptive intersection and t-threshold problems", SODA 2002**, <https://dl.acm.org/doi/10.5555/545381.545432> | Lower bound in the same adaptive model; implies Demaine et al. is usually optimal. | **No.** Establishes that no asymptotically better batching exists in the comparison model. |
| **Baeza-Yates, "A fast set intersection algorithm for sorted sequences", CPM 2004, LNCS 3109, pp. 400–408** | Divide-and-conquer intersection by locating the median of the smaller set in the larger and recursing. | **No.** Another member of the same family, with a different search order. |
| **Culpepper, Moffat, "Compact Set Representation for Information Retrieval", SPIRE 2007**, <https://jsc.github.io/publications/cm07spire.pdf> | The closest single work. Compares set-versus-set (svs), adaptive binary search, galloping and Baeza-Yates intersection on TREC GOV2 (19.8M lists, 15,208 queries), **on compressed sets**, and introduces a **low-cost auxiliary index** — every `p`-th gap stored expanded plus a byte offset, `O(n/k)` bits — so a search costs `O(log(n/p))` in the auxiliary array plus `O(p)` decoded in the block. Reports: 32-bit integers 22.6 GB vs d-gaps + byte code + auxiliary index (`k = 2`) 8.5 GB, and the query set 14.1 vs 4.4 units; `svs+bc+aux` is the fastest compressed arrangement tested. | **Mostly no.** It is the published, measured head-to-head between per-key search and a blocked/auxiliary directory, including the space price of the extra structure — which is precisely the comparison the candidate would run. What survives: their auxiliary index costs durable space, and `cdg-pblock/3` already holds the equivalent directory at 44 B per block, so the CDG variant needs **no new bytes**. That is a saving over their arrangement, and it is already banked in the existing format. |
| **Barbay, López-Ortiz, Lu, Salinger, "An experimental investigation of set intersection algorithms for text searching", ACM JEA 14(3), 2009**, <https://cs.uwaterloo.ca/~ajsaling/papers/fiats.pdf> | Implements and times Galloping, Adaptive Binary, Baeza-Yates, Barbay-Kenyon and others on real inverted lists; notes that using the previous position as a lower bound reduces comparisons but can be **slower in CPU time** when the array is large and partly cached, so "Total Binary" can win despite more comparisons. | **No, and it cuts against the candidate.** A screen that claims a bit-set reduction must answer this measured cache caveat. The CDG entry table is 376–2,884 B and fits one cache line set, so the caveat is unlikely to bite — but "unlikely" is the argument that has to be measured, not asserted. |
| **Lemire, Boytsov, Kurz, "SIMD Compression and the Intersection of Sorted Integers", SPE 46(6):723–749, 2016**, doi:10.1002/spe.2326 | Block-at-a-time vectorised intersection of sorted integer lists, about 0.7 cycles per integer, measured against scalar alternatives. | **No.** This is the strongest established method for the same primitive, and it is stronger than a galloping pass. A candidate that does not compare against a vectorised/blocked variant has not compared against the strongest method. |
| **Inoue, Ohara, Taura, "Faster Set Intersection with SIMD instructions by Reducing Branch Mispredictions", PVLDB 8(3):293–304, 2014**, <https://www.vldb.org/pvldb/vol8/p293-inoue.pdf> | Extends merge-based intersection by reading several elements from each array and comparing all pairs with SIMD, to cut branch misses; measured speedups over scalar merge and over binary search. | **No.** Same conclusion: the batching axis includes a branch-misprediction treatment the candidate does not have. |
| **Han, Wang, "Efficient Parallel Lists Intersection and Index Compression Algorithms using Graphics Processing Units", PVLDB 4(8):470–481, 2011**, <https://www.vldb.org/pvldb/vol4/p470-ao.pdf> | Batched intersection of many lists on a GPU, with linear-regression and hash-segmentation bounds to contract the search interval. | **No.** "Batch the lookups, bound the interval" is the published idea; the GPU is a different substrate for it. |
| **RocksDB, "Asynchronous IO in RocksDB", 2022**, <http://rocksdb.org/blog/2022/10/07/asynchronous-io-in-rocksdb.html>, and the RocksDB `MultiGet` material | `MultiGet` takes a batch of keys and reads multiple data blocks from one SST file in one `MultiRead`, instead of a loop of `Get`s, "greatly reduc[ing] the latency of the request". Blocks are checksummed, so the batch keeps the integrity check. | **No.** This is the engineering statement of the candidate, in a storage engine that already checksums its blocks: batch the lookups, keep the checksum, cut per-key overhead. |

**What §2.1 settles.** The mechanism of the candidate — exploit the sortedness of
the query ids, use the previous position, batch the probes — is 50 years old, has
a lower bound, has three independent measured evaluations on real inverted
indexes, has a vectorised variant that is stronger than the candidate, and is
standard practice in a checksummed key-value engine. Every one of those is what a
reviewer would cite. The candidate cannot claim the method, the speedup, or the
absence of an integrity cost.

### 2.2 Dictionary fetch under an integrity check

The CDG entry table is a small dictionary (first token id per block), fetched
under a digest. The question is whether "fetch it in one batch and keep the same
guarantee" is already treated.

| work | what it does | does our distinction survive? |
|---|---|---|
| **Crosby, Wallach, "Efficient Data Structures for Tamper-Evident Logging", USENIX Security 2009, pp. 317–334**, <https://static.usenix.org/event/sec09/tech/full_papers/crosby.pdf> | History tree with `O(log n)` proofs, plus **Merkle aggregation**, which encodes auxiliary information into the tree so content searches are tamper-evident and unauthorised deletions are detected. | **No.** Authenticated dictionaries over sorted content, with the digest doing the work, are the paper's subject. |
| **Trillian**, Google, <https://google.github.io/trillian> and `https://transparency.dev/verifiable-data-structures` | Serves a Merkle tree whose leaves come from a separate storage layer, with inclusion and consistency proofs. The pattern is "metadata in the tree, bytes in the store, verify on fetch". | **No.** Same shape as `cdg-pblock/3`: identity and header digest on open, per-region digest on read. |
| **Tomescu, Bhupatiraju, Papadopoulos, Papamanthou, Triandopoulos, Devadas, "Transparency Logs via Append-Only Authenticated Dictionaries", CCS 2019**, doi:10.1145/3319535.3345652, eprint <https://eprint.iacr.org/2018/721> | Append-only authenticated dictionary: small lookup proofs **and** small append-only proofs, both polylogarithmic, for key lookups into a sorted, authenticated dictionary. | **No.** Key lookup with a proof from a sorted authenticated dictionary is the primitive. |
| **Verkle trees**, EIP-6800, <https://eips.ethereum.org/EIPS/eip-6800>, and the batch-proof description at <https://docs.hyperbridge.network/protocol/cryptography/verkle-tries/> | Vector-commitment tree: proofs for many keys are merged into **one** KZG proof, `O(1)` size, so verification is amortised over the batch; the page states the alternative of `O(log k · n)` separate intermediate proofs. | **No.** "Batch the keys, verify once, do not weaken the binding" is the published construction. |
| **Boneh, Bünz, Fisch, "Batching Techniques for Accumulators with Applications to IOPs and Stateless Blockchains", CRYPTO 2019, pp. 561–586**, doi:10.1007/978-3-030-26948-7_20, eprint <https://eprint.iacr.org/2018/1188> | Non-interactively **aggregates membership proofs** for many elements, verified with a constant number of group operations, plus a constant-size batch **non-membership** proof. Batching many lookups' proofs without weakening soundness is the result. | **No.** The exact sentence the candidate needs — "batching does not weaken integrity" — is a theorem here, for a stronger setting than CDG's. |
| **Reckle Trees**, eprint 2024/493, <https://eprint.iacr.org/2024/493.pdf>; **Merkle²**, USENIX Security 2021, eprint <https://eprint.iacr.org/2021/453> | Updatable Merkle batch proofs; and a transparency log with low-latency updates and lookup proofs over a forest of trees. | **No.** Both are batch verification of many membership claims against one commitment. |
| **vChain / vChain+**, Xu et al., SIGMOD 2019, doi:10.1145/3299869.3300083; and ICDE 2022 | Verifiable Boolean range queries with an accumulator-based authenticated structure and indexes that aggregate records "for efficient query processing and verification", i.e. batch verification over a range. | **No.** Batch verification of a multi-key lookup is the design goal. |

**What §2.2 settles.** "No weaker integrity" is not a differentiator; it is the
published default of every batched authenticated lookup. The CDG path is weaker
than these by its own admission — the per-region digest does not prove the whole
frame, and a writer who rebuilds a consistent index is not detected
(`cdg/partial_frame.py`, "Not verified: the rest of the frame"). A candidate that
leaves that contract exactly as it is cannot claim an integrity contribution, and
must not imply it improved one.

### 2.3 Snapshot and partial-read latency in immutable indexes

| work | what it does | does our distinction survive? |
|---|---|---|
| **Armbrust et al., "Delta Lake: High-Performance ACID Table Storage over Cloud Object Stores", PVLDB 13(12):3411–3424, 2020**, <https://www.vldb.org/pvldb/vol13/p3411-armbrust.pdf> | States the per-request cost that governs immutable-format reads: "at least 5–10 ms of base latency", then 50–100 MB/s; footer/statistics checks "can take longer than the actual query". | **No, but it is not our regime.** These are object-store numbers. CDG's measured local read is 0.0001–0.023 µs/B (§3), so the crossover here is set by decode and by the token term, not by first-byte latency. |
| **Zeng et al., "An Empirical Evaluation of Columnar Storage Formats", PVLDB 17, 2024**, <https://www.vldb.org/pvldb/vol17/p148-zeng.pdf> | Measures that reading a Parquet file "requires several round trips, including fetching the footer length, the footer, and lastly the column chunks"; on fast NVMe the I/O is negligible and decompression dominates, on S3 the round trips are noticeable. | **No, and it is the same finding as CDG-COST-002's decode-dominates result**, at format scale. It also shows the regime split the candidate would rely on: at local-device speed, per-request overhead is small and per-item CPU is what remains. |
| **Durner, Leis, Neumann, "Exploiting Cloud Object Storage for High-Performance Analytics", PVLDB 16(11), 2023**, doi:10.14778/3611479.3611486 | Already screened in `research/cdg-cost-002/PRIOR-ART.md` §4: base + size·per-MiB latency, request count rather than bytes as the cost driver. | **No.** Cited here only to keep the regime boundary explicit; not re-measured. |
| **Firebolt, "Iceberg performance" documentation**, <https://docs.firebolt.io/performance-and-observability/runtime/iceberg-performance> | Iceberg metadata has several hops (catalog → metadata file → manifest list → manifests → data files), and "uncached Iceberg reads typically have at least 200 ms of pure metadata overhead". | **No.** Immutable-snapshot metadata fan-out is a known, documented cost. |
| **Nimble**, Meta, <https://github.com/facebookincubator/nimble> | Columnar format with FlatBuffers metadata, block rather than stream encoding, and pluggable encodings, built to "efficiently access large metadata sections" and give predictable memory while decoding. No peer-reviewed benchmark was found in this screen. | **No.** A design response to the same metadata-fetch cost; its own README states no stability guarantees. |

**What §2.3 settles.** Local immutable-index partial reads are governed by decode
and by per-item bookkeeping, which is exactly what CDG-COST-002 measured. Nothing
here contradicts the candidate; nothing here supports a novelty claim either.

### 2.4 Succinct and learned index lookups, with and without authentication

| work | what it does | does our distinction survive? |
|---|---|---|
| **Marcus, Kipf, van Renen, Stoian, Misra, Kemper, Neumann, Kraska, "Benchmarking Learned Indexes", PVLDB 14(1):1–13, 2021**, <https://www.vldb.org/pvldb/vol14/p1-marcus.pdf>; **SOSD**, <https://github.com/learnedsystems/SOSD> | Unified benchmark of learned indexes against tuned traditional baselines on equality lookup over sorted data, with a standard harness; learned indexes win on read-only in-memory dense arrays. | **Partly.** These structures add a model as durable state and are compared on single-key lookup, so they occupy a different point on the storage/latency trade. The CDG constraint (no new durable bytes, 376–2,884 B) excludes them; that exclusion is a constraint on the question, not a finding. |
| **Amato et al., "Standard versus uniform binary search and their variants in learned static indexing", SPE 2023**, doi:10.1002/spe.3150 | Shows on SOSD that the **final search routine inside the sorted block** (`lower_bound` vs k-ary search) changes performance, and that the best choice depends on the CPU (Intel vs Apple M1). | **No, and it is the closest work to the candidate's actual content.** "Which search over a sorted block is fastest" is a measured research question with architecture dependence. A CDG record that claims a lookup improvement must cite it and must report the architecture. |
| **Sun, Zhou, Li, "Learned Index: A Comprehensive Experimental Evaluation", PVLDB 16, 2023**, <https://www.vldb.org/pvldb/vol16/p1992-li.pdf> | Evaluates learned indexes on 200M-key datasets with 20M lookups, P50/P99 latency, and finds no learned index wins on every dataset. | **No.** Establishes that lookup latency comparisons are dataset- and structure-dependent, which is the standard the candidate would be held to. |
| **Cui, Wang, Zhu, Li, Cheng, Li, Yang, "Consistency-Aware Scalable and Authenticated Learned Index for Range Query", ICDE 2025, pp. 3778–3791**, doi:10.1109/ICDE65448.2025.00282 | Authenticated learned index (PVL-tree, PVLB-tree, hybrid HPVL-tree) for verifiable range queries, with versioned digests; reports up to 2.28× / 3.96× / 2.51× on search / update / verification. | **No.** Authenticated lookup over a learned index, with batching of the verification, is published and recent. Abstract only was read (§3). |
| **Cao, Niu, Li, "LETIndex: A Secure Learned Index with TEE", PVLDB 18(12):5403–5406, 2025**, doi:10.14778/3750601.3750682 | Learned index inside a TEE with an adaptive prefetch mechanism; evaluated on SOSD. | **No.** Prefetch of the next probe is the same family as batching the probes. |
| **Systematic review of learned indexes, Journal of Big Data, 2026**, doi:10.1186/s40537-026-01542-1 | Reports typical CPU speedups of 1.4–5×, and "up to 174×" only under **GPU-parallel batch inference**, across 49 peer-reviewed articles. | **No.** Confirms the batching axis is well studied and that its size depends on parallel hardware, not on the data structure alone. |
| **Pibiri, Venturini** (survey and codec line for compressed inverted indexes, e.g. "Inverted Index Compression", EDBT 2019 tutorial material, <https://jermp.github.io/assets/pdf/papers/EBDT2019.pdf>), and **Ottaviano, Venturini, "Partitioned Elias-Fano Indexes", SIGIR 2014** (already screened in `research/cdg-cost-002/PRIOR-ART.md` §2) | Succinct/compressed sorted structures with `O(1)`-ish random access, giving an authenticated-lookup target with far less space than 44 B per block. | **Partly.** These are stronger on space than the CDG entry table, and CDG's format is fixed by an already-merged record. A succinct directory is a different candidate, not this one. |

**What §2.4 settles.** The strongest established lookups in a sorted structure are
a learned or succinct index, frequently with batched or prefetched probes. The CDG
candidate is neither: it is a better-inner-loop version of a plain sorted-block
search. Amato et al. is the work that makes this a measured question rather than a
self-evident win, and it also makes architecture a required disclosure.

## 3. Papers I could not open

Honest list. "Metadata" means the publisher's landing page, DOI record or Crossref
entry was read; the full text was not.

**Behind a paywall, metadata only.**

1. Bentley and Yao, *An almost optimal algorithm for unbounded searching*, IPL
   5(3), 1976. ScienceDirect shows the abstract-free landing page and a purchase
   link; the full text was not read. The algorithm and its `2·log2(d+1)` bound in
   §2.1 come from the description in Barbay et al. 2009 §3.2.2, which was read.
2. Lemire, Boytsov, Kurz, *SIMD Compression and the Intersection of Sorted
   Integers*, SPE 46(6), 2016. Wiley serves the abstract and summary only. The
   "~0.7 cycles per integer, beats scalar decoding" claim is quoted from that
   summary and from `research/cdg-cost-002/PRIOR-ART.md` §2, not from the body.
3. Amato et al., *Standard versus uniform binary search …*, SPE 2023. Abstract
   only.
4. Cui et al., ICDE 2025 (authenticated learned index). The IEEE CSDL page serves
   the abstract and puts the PDF behind a member/`$36` gate, so the 2.28×/3.96×/
   2.51× figures are the authors' abstract claims, not verified measurements.
5. Inoue, Ohara, Taura, PVLDB 8(3), 2015. The PDF is open and was not downloaded
   during this screen; the description in §2.1 is from the paper's own abstract.
6. Tomescu et al., CCS 2019. The ACM page is open access but the body was not
   read; the claims are from the eprint abstract (`2018/721`).
7. Reckle Trees, eprint 2024/493, and Merkle², eprint 2021/453. Preprints; the
   extracts quoted are from the eprint PDFs' first pages, and neither is a
   peer-reviewed venue record in this screen.
8. Nimble. No peer-reviewed paper was found; the claims are from the project
   README, which states the format is a work in progress with no versioning
   guarantees.

**Could not verify at all.** No canonical head-to-head was found for "batched
lookup inside an *authenticated* block directory on a local content-addressed
store". That absence is the space §4 reasons about, and it is not evidence that
the result is new: a screen that fails to find a paper is a gap in the screen
first.

## 4. Verdict

**Disposition: `KILLED_BY_PRIOR_ART_AS_METHOD_CLAIM`.** No method claim survives,
and the consultant has closed the line: no re-measurement is authorised, the
narrow empirical opportunity in item 2 below is recorded and **not pursued**, and
CDG returns to maintenance mode (§5).

Stated bluntly, in three parts.

1. **The method is prior art, and the killing citations are named.** Batched
   lookup of sorted ids, using the previous position, is Bentley and Yao (1976),
   with an adaptive lower bound by Demaine, López-Ortiz and Munro (SODA 2000) and
   Barbay and Kenyon (SODA 2002). It has been measured on real inverted indexes
   by Culpepper and Moffat (SPIRE 2007), Barbay et al. (JEA 2009) and Inoue et al.
   (PVLDB 8(3), 2014), and vectorised by Lemire, Boytsov and Kurz (SPE 2016), which is
   stronger than the candidate. Its integrity claim — batching does not weaken
   verification — is a theorem in Boneh, Bünz and Fisch (CRYPTO 2019) and a
   construction in Verkle batch proofs. **Any claim that "batched sorted lookup
   is faster and does not weaken integrity" is killed by these, and this screen
   would reject such a claim.**
2. **What survives is one number, not a capability — and it is not pursued.**
   The only statement not already published is the specific one: *in the `cdg-pblock/3` authenticated
   partial-read path, replacing per-id binary search with a single pass over the
   existing 376–2,884 B entry table removes the S1 `all` 1.126 and S2 `all` 1.047
   loss cells and moves the measured θ crossing of CDG-COST-002, at unchanged
   durable bytes and unchanged digests, on one machine and this synthetic
   family.* That is a re-measurement inside an existing model. The arithmetic
   says it is plausible — 300 µs of per-id search at S1 `all` (144 ids × the
   2.08 µs measured delta; the record's own attribution is 241 µs at 1.88 µs per
   id), against a body of 612 µs — and a full table read costs under 1.5 µs at
   the measured read term —
   but plausibility is not a result, and the candidate is adoption of a published
   method plus a measurement of its effect on a published number.
3. **The baseline problem is the sharpest objection.** The 1.99–5.50 µs per token
   in CDG-COST-002 is measured against this code's per-id search over 44 B
   entries with one `pread` per probe. Against the strongest established method —
   a merge or galloping pass, or a vectorised block search — the candidate *is*
   the weaker side. Beating the current implementation therefore does not
   establish an improvement; it establishes that a 50-year-old method is faster
   than the loop in `read_tokens`, which a reviewer will say in one sentence.

**What this means for the authorised opportunity — decided.** CDG has no
defensible *technical* contribution here: the mechanism, its lower bound, its
measured speedups and its integrity properties are all published, and the one
open quantity was a re-measurement of an existing cost model's crossing on one
machine and this synthetic family. The consultant ruled that this is not enough
research value against the tracejit economics question, so the outcome is fixed:

* **Maintenance mode.** The line is closed as a prior-art negative. The
  strongest available improvement is adoption of a known method, and the
  programme's own precedent (`research/cdg-prune-001/PRIOR-ART.md` §2, §6)
  treats a published mechanism as a stop even where the exact result form
  differs.
* **The head-to-head is not run.** Three arms — current per-id search, monotone
  galloping within the existing table, one full-table pass with an in-memory
  merge — on the existing CDG-COST-002 cells were the only way to revise that
  record's loss region. They are **not pursued**: no protocol, no run, no
  re-measurement, no spend. Adoption of ordinary lookup optimisation is
  engineering maintenance, justified by a demonstrated user need, not by a
  search for novelty.

**The killing paper, for any method claim, is Culpepper and Moffat, "Compact Set
Representation for Information Retrieval", SPIRE 2007** (reference 5), because it
is the published, measured comparison of per-key search against a blocked
directory with an auxiliary index on real inverted lists, including the space
price of the extra structure — the same experiment, on the same primitive,
nineteen years earlier. Bentley and Yao (1976), Demaine et al. (SODA 2000),
Lemire et al. (SPE 2016) and Boneh et al. (CRYPTO 2019) kill the rest of any
method claim; Culpepper and Moffat is the one that kills the measured head-to-head.

## 5. Disposition — closed, not pursued

**`KILLED_BY_PRIOR_ART_AS_METHOD_CLAIM`.** No method claim, no measurement, no
implementation, no protocol, no freeze, no run. The record stays as the screen it
is, with the narrow empirical opportunity of §4 item 2 documented for
traceability and marked **not pursued**. The killing paper for any method claim is
Culpepper and Moffat, SPIRE 2007, reference 5. CDG is in maintenance mode; this
line is closed and no follow-up is proposed.

## References

1. J. L. Bentley, A. C.-C. Yao, "An almost optimal algorithm for unbounded
   searching", Information Processing Letters 5(3):82–87, 1976,
   doi:10.1016/0020-0190(76)90071-5.
2. E. D. Demaine, A. López-Ortiz, J. I. Munro, "Adaptive Set Intersections,
   Unions, and Differences", SODA 2000, pp. 743–752,
   <https://erikdemaine.org/papers/SODA2000>.
3. J. Barbay, C. Kenyon, "Adaptive intersection and t-threshold problems", SODA
   2002, pp. 390–399, <https://dl.acm.org/doi/10.5555/545381.545432>.
4. R. Baeza-Yates, "A fast set intersection algorithm for sorted sequences", CPM
   2004, LNCS 3109, pp. 400–408.
5. J. S. Culpepper, A. Moffat, "Compact Set Representation for Information
   Retrieval", SPIRE 2007, <https://jsc.github.io/publications/cm07spire.pdf>.
6. J. Barbay, A. López-Ortiz, T. Lu, A. Salinger, "An experimental investigation
   of set intersection algorithms for text searching", ACM Journal of
   Experimental Algorithmics 14(3), 2009,
   <https://cs.uwaterloo.ca/~ajsaling/papers/fiats.pdf>.
7. D. Lemire, L. Boytsov, N. Kurz, "SIMD Compression and the Intersection of
   Sorted Integers", Software: Practice and Experience 46(6):723–749, 2016,
   doi:10.1002/spe.2326.
8. H. Inoue, M. Ohara, K. Taura, "Faster Set Intersection with SIMD instructions
   by Reducing Branch Mispredictions", PVLDB 8(3):293–304, 2014,
   <https://www.vldb.org/pvldb/vol8/p293-inoue.pdf>.
9. S. Han, J. Wang, "Efficient Parallel Lists Intersection and Index Compression
   Algorithms using Graphics Processing Units", PVLDB 4(8):470–481, 2011,
   <https://www.vldb.org/pvldb/vol4/p470-ao.pdf>.
10. RocksDB, "Asynchronous IO in RocksDB", 2022,
    <http://rocksdb.org/blog/2022/10/07/asynchronous-io-in-rocksdb.html>.
11. S. A. Crosby, D. S. Wallach, "Efficient Data Structures for Tamper-Evident
    Logging", USENIX Security 2009, pp. 317–334,
    <https://static.usenix.org/event/sec09/tech/full_papers/crosby.pdf>.
12. Google, Trillian, <https://google.github.io/trillian>; "Verifiable Data
    Structures", <https://transparency.dev/verifiable-data-structures>.
13. A. Tomescu, V. Bhupatiraju, D. Papadopoulos, C. Papamanthou,
    N. Triandopoulos, S. Devadas, "Transparency Logs via Append-Only
    Authenticated Dictionaries", CCS 2019, doi:10.1145/3319535.3345652.
14. Ethereum, EIP-6800 "Ethereum state using a unified verkle tree",
    <https://eips.ethereum.org/EIPS/eip-6800>; batch proof description,
    <https://docs.hyperbridge.network/protocol/cryptography/verkle-tries/>.
15. D. Boneh, B. Bünz, B. Fisch, "Batching Techniques for Accumulators with
    Applications to IOPs and Stateless Blockchains", CRYPTO 2019, pp. 561–586,
    doi:10.1007/978-3-030-26948-7_20; eprint <https://eprint.iacr.org/2018/1188>.
16. Reckle Trees, eprint 2024/493, <https://eprint.iacr.org/2024/493.pdf>.
17. Y. Hu, K. Hooshmand, H. Kalidhindi, S. J. Yang, R. A. Popa, "Merkle²: A
    Low-Latency Transparency Log System", USENIX Security 2021, eprint
    <https://eprint.iacr.org/2021/453>.
18. C. Xu et al., "vChain: Enabling Verifiable Boolean Range Queries over
    Blockchain Databases", SIGMOD 2019, doi:10.1145/3299869.3300083.
19. M. Armbrust et al., "Delta Lake: High-Performance ACID Table Storage over
    Cloud Object Stores", PVLDB 13(12):3411–3424, 2020,
    <https://www.vldb.org/pvldb/vol13/p3411-armbrust.pdf>.
20. X. Zeng et al., "An Empirical Evaluation of Columnar Storage Formats",
    PVLDB 17, 2024, <https://www.vldb.org/pvldb/vol17/p148-zeng.pdf>.
21. D. Durner, V. Leis, T. Neumann, "Exploiting Cloud Object Storage for
    High-Performance Analytics", PVLDB 16(11), 2023,
    doi:10.14778/3611479.3611486 (screened in `research/cdg-cost-002/PRIOR-ART.md`
    §4).
22. Firebolt, "Iceberg performance",
    <https://docs.firebolt.io/performance-and-observability/runtime/iceberg-performance>.
23. Meta, Nimble, <https://github.com/facebookincubator/nimble>.
24. R. Marcus et al., "Benchmarking Learned Indexes", PVLDB 14(1):1–13, 2021,
    <https://www.vldb.org/pvldb/vol14/p1-marcus.pdf>; SOSD,
    <https://github.com/learnedsystems/SOSD>.
25. G. Amato et al., "Standard versus uniform binary search and their variants in
    learned static indexing", Software: Practice and Experience, 2023,
    doi:10.1002/spe.3150.
26. Z. Sun, X. Zhou, G. Li, "Learned Index: A Comprehensive Experimental
    Evaluation", PVLDB 16, 2023,
    <https://www.vldb.org/pvldb/vol16/p1992-li.pdf>.
27. N. Cui et al., "Consistency-Aware Scalable and Authenticated Learned Index
    for Range Query", ICDE 2025, pp. 3778–3791,
    doi:10.1109/ICDE65448.2025.00282.
28. S. Cao, Z. Niu, G. Li, "LETIndex: A Secure Learned Index with TEE", PVLDB
    18(12):5403–5406, 2025, doi:10.14778/3750601.3750682.
29. "Indexing meets machine learning: a systematic literature review of learned
    indexes", Journal of Big Data, 2026, doi:10.1186/s40537-026-01542-1.
30. G. Ottaviano, R. Venturini, "Partitioned Elias-Fano Indexes", SIGIR 2014,
    doi:10.1145/2600428.2609615 (screened in `research/cdg-cost-002/PRIOR-ART.md`
    §2).

## 6. Repository inputs read, and what each supplied

| file | what it supplied |
|---|---|
| `research/cdg-cost-002/REPORT.md` | the metric, the ratios, the crossing, the terms `κ`, `v_S`, `q`, `S`, `A`, the resolution floor, the limits (§9) that bound any candidate |
| `research/cdg-cost-002/results/cost-model.json` | `κ`, `o_f`, `beta`, `q` per class and profile; the `S1/dropped` block was read in full |
| `research/cdg-cost-002/PRIOR-ART.md` | the 18 references already screened, so this screen does not re-cite them as new |
| `research/cdg-prune-001/PRIOR-ART.md` | the house form of a gate screen, and the precedent that a published mechanism is a stop |
| `cdg/partial_frame.py` | the actual mechanism: `_hint`, one binary search per id, `read_tokens`, `sorted(wanted)`, one `pread` per entry, the digest contract and its stated gap |
| `cdg/compressed_store.py` | the separate frame-integrity layers, and that a partial read verifies only the frames it touches |

`research/cdg-route-001/` was **read from its branch, not from `main`** (it is not
on `main` at `4e26a827`), and no number from it is used in this screen.
