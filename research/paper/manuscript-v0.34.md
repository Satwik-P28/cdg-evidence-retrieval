# Storage-Efficient Reproducible Evidence Retrieval in Evolving Document Collections

**Manuscript v0.34 | 2026-11-28 | R206 pre-publication audit: new-corpus validation, native pack control, drift on real ancestry.**

## Abstract

Historical evidence replay requires both retained source bytes and snapshot-specific ranking
statistics. We evaluate a transactional revision archive that combines causal byte-bounded delta
selection, exact-content positional-index sharing, and externally retained provenance
commitments. Unlike a dependency-depth limit alone, the source policy admits deltas under separate
per-request bounds on logical decoded bytes and activated compressed-frame bytes. Our central
measurement is that the binding constraint in such an archive is the retrieval index, not the
source payload. On 74,364 derived NewsEdits revisions, a matched deduplicated snapshot archive
with the same retrieval and provenance contract occupies 245.41 MB, compared with 220.33 MB using
bounded anchors (10.22% less); adding marginal frame-cost selection and content-quotient indexing
reduces that bounded-anchor archive to 157.26 MB (28.63% less), with identical tested receipt
contents and zero observed native BM25 score error, and mean logical decoded amplification falling
from 1.643 to 1.337 (maximum observed 2.488). On two previously unused real Git histories (Django
documentation, 621 revisions across 159 documents; Flask documentation, 609 revisions across 38
documents), bounded source coding removes 41.98% and 33.28% of the complete archive while the
full-detail positional index remains 2-3x the compressed payload; a native Git packfile at depth
one is 9.80% and 15.68% smaller than the same bounded archive, but exposes 2.81x and 4.90x
worst-case single-request reconstruction against 2.11x and 2.32x, rising to 25.54x and 23.28x at
pack depth fifty. Content-quotient indexing costs 0.96% and 2.30% of complete archive on these
documentation histories, so it is not a general optimisation. Replaying the same historical
queries against current content instead of the historical revision loses the cited line in
1.4-65.5% of citations and removes up to 40% of historical top-ten documents, while the archive
recovers every cited source byte exactly. A matched efficient revision scorer and the quotient
scorer exhibit similar median rank-receipt times (1.103 and 1.128 ms), so we do not claim inherent
retrieval acceleration. Process-death tests exercise atomic visibility and orphan recovery, not
power-loss durability. A pinned TimIR scoring-component reproduction and finalized Git pack
comparisons establish relevant prior-art context, not complete-system superiority. The contribution
is the measured joint source/index/replay contract, not a new general compression or temporal
retrieval algorithm. The largest news workload uses synthetic global ingestion order, and all
query workloads are source-derived lexical probes rather than observed user queries.

## 1 Introduction

A citation to a mutable document is insufficient to reproduce the evidence observed by an earlier retrieval run. Even if the original source bytes remain available, ranking may drift because newly added documents alter the collection size, document-frequency statistics and average length. Historical retrieval therefore requires both source identity and snapshot-specific scoring. Maintaining a separate complete archive and index for each state is straightforward but potentially redundant.

We study a practical implementation that retains exact source revisions, indexes retained content using native full-detail SQLite FTS5 while retaining separate revision identities, and derives active-snapshot relevance from validity intervals and historical collection statistics. Source compression is decoupled from the retrieval scorer. This permits a feature-matched evaluation in which alternative source representations cannot obtain storage savings merely by dropping positions, ranking data, or evidence metadata.

Our evaluated contributions are (i) a causal dual-budget source admission rule with explicit logical reconstruction bounds, including marginal encoded-frame cost selection; (ii) an exact-content quotient positional index with active revision multiplicities, integrated with transactional source, index, and origin commitments; and (iii) matched archive, replay, failure-injection and fair-ranking evaluations that isolate storage gains and correct the legacy latency confound. The contribution is a measured system design point rather than an asserted first-of-kind algorithm. We do not claim that temporal retrieval, delta compression, BM25, hash commitments, or positional indexing are new. The contribution is an integrated evaluation, not a claim to invent any component; a full external-system comparison remains outstanding. Dataset versioning has already formalized storage versus recreation-cost optimization [6]; our proposed evaluation concerns this specific source/ranking contract, not novelty of that optimization problem.

## 2 Related work

Berberich et al. established efficient temporal full-text retrieval through temporal extensions of inverted indexes [1]. Staudinger et al. explicitly address reproducible ranked lists in evolving corpora with historical retrieval [2,3]. These are particularly close baselines for the ranking-replay objective; historical BM25 reproducibility alone is not a novelty claim. He and Suel exploit redundant fragments to compress positional indexes for versioned documents [4]; our exploratory R124–R127 controls confirm that positional parity and physical page overhead matter. Source delta compression and anchor selection are also established, including WikECD's revision-history compression and reconstruction framework [5]. Our scope is the jointly accounted source/index/receipt implementation and bounded source reconstruction policy, subject to comparison against these prior systems. We have not reproduced their full implementations or established superiority over them.

The graph optimization work of Guo et al. [7] and Git's established pack candidate-window and depth controls [8] further preclude novelty claims about bounded dependencies or candidate search in general. TimIR already reconstructs sparse historical rankings and uses result-list hashes for verification. WikECD already selects anchors dynamically. Our comparison concerns the precise joint source/ranking contract and the measured complete-archive costs. We have not established superiority to these complete systems.

## 3 System and contract

### 3.1 Revision identity and active snapshots

Let g be an append-only generation, a a document identifier, and i its within-document ordinal. The record stores original UTF-8 bytes, byte length, SHA-256 digest, encoding type, and optional earlier source dependency. At cutoff c the active version of each document is the latest indexed generation not exceeding c. A half-open validity interval [start, end) is maintained for each revision, with NULL representing an unbounded end. The study supports additions and updates; deletions and renames are outside the tested contract. In the Git evaluation we only expose complete commit-state cutoffs; multi-file changes are ingested one file at a time, not as a single atomic Git commit.

### 3.2 Bounded source encoding

The baseline compresses each revision independently using Zstandard level 6. In the bounded policy, the source encoder evaluates at most the four most recent independently compressed revisions of the same document. Let x be a new source, F(x) its independent compressed frame, and D(x|b) a Zstandard frame with prior raw source b as a raw-content dictionary. A candidate anchor b is eligible only when:

- |b| + |x| <= 2.5|x| (decoded-source byte bound);
- |D(x|b)| <= 0.8|F(x)| (individual frame saving);
- |F(b)| + |D(x|b)| <= 1.5|F(x)| (logical activated-frame bound).

Among eligible anchors choose the smallest delta frame, breaking ties toward the newest anchor; otherwise store F(x). Anchors have depth zero, so dependencies have depth at most one. The decoder verifies source length and SHA-256 for both anchor and requested revision. These bounds cover logical payload bytes under this recovery algorithm, not SQLite page access, memory allocation, or physical I/O. The implementation and thresholds were previously developed on Versions, then frozen before R129 evaluation.

### 3.3 Historical ranking

Both policies index each revision using a single-column, contentless, full-detail native FTS5 index with the default Unicode61 tokenizer. Validity metadata identifies active rows and a ledger records per-revision token length, cumulative token count and a chained prefix commitment. A trigger updates historical active-document counts and active-token totals on each appended revision. Exact active phrase frequencies are obtained using a native FTS5 extension and interval filtering; BM25 is evaluated with active snapshot statistics rather than all retained versions. The contract is distinct, unweighted quoted phrases with AND/OR composition, top ten results and increasing generation as score tie-breaker. It is not arbitrary native FTS5 grammar or a vector retrieval method.

For cutoff c, active document count N_c, token total T_c, phrase document frequency df_c, and active document length l, use average length T_c/N_c and the native-compatible parameters k1=1.2 and b=0.75. Phrase IDF is log((N_c-df_c+0.5)/(df_c+0.5)), clamped to 1e-6 if nonpositive; sum the native-compatible term contributions and negate the score for ascending ranking. All eligible phrase counts are collected before ranking; no speculative top-k truncation.

### 3.4 Atomicity and receipts

The source frame, version identity, full-text row, Git-origin row, token ledger, validity/stats updates, and head generation are committed in a single SQLite transaction using WAL with synchronous FULL. A ranking receipt records cutoff, normalized query, scorer contract, prefix commitment, active corpus statistics, phrase DFs, ranked generation/ordinal/source digest and hexadecimal floating score. Replay reissues the query and reconstructs all hit sources, comparing the body and its digest to a separately trusted expected commitment. Git origin is audited against the pinned manifest; the receipt chain does not authenticate Git metadata. The digest is not a signature or a proof against malicious database replacement.

## 4 Evaluation

### 4.1 Datasets and protocol

R129 uses two repositories absent from previous Versions tuning: CPython library documentation at commit 60403a5409ff2c3f3b07dd2ca91a7a3e096839c7 (v3.13.0), and Bitcoin Improvement Proposal documents at commit 0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814. Select the last 400 first-parent path-touch commits, take their earliest commit's first parent as the common baseline, hash-select 80 eligible baseline paths with fixed salt, and exclude paths missing from any observed snapshot. Neither selected cohort lost a path. Source bytes are recovered directly from Git blobs, verified against Git SHA-1 object identities and separately SHA-256 hashed. No normalization of source bytes is used. Commit ancestry provides the order; timestamps are recorded rather than used to reorder commits. We do not reconstruct all side-branch edits or initial document creation histories. CPython supplies 355 revisions across 80 files (66 changed), and BIPs 395 revisions across 80 files (80 changed).

For both corpora, the baseline active index determines a fixed set of 80 term/phrase and mixed AND/OR queries, reused at four commit-boundary cutoffs. Independently rebuilt native active indexes provide the rank oracle. Both policies use identical index schema and scorer, source and Git metadata, ledger, transaction settings, and query plan. Physical file sizes include the full index and metadata after VACUUM. Source payload sizes are reported separately, as are WAL file sizes before checkpoint and external receipt bytes. No source blobs are redistributed; the source pins, manifest and workload are in the artifact. CPython is PSF-licensed; BIPs contain per-document licensing declarations.

### 4.2 Integrated physical storage

| Corpus | Revisions | Raw source B | Snapshot archive B | Bounded anchor B | Reduction |
|---|---:|---:|---:|---:|---:|
| cpython | 355 | 15653966 | 9166848 | 5210112 | 43.16% |
| bips | 395 | 10814604 | 7589888 | 4780032 | 37.02% |

The complete-archive saving is smaller than the source-payload saving because full-detail positional index and replay metadata remain in both policies. Compressed source payloads fall from 4,406,056 to 745,283 bytes for CPython and 3,051,292 to 568,414 bytes for BIPs. The observed savings are not a comparison with uncompressed storage and do not rely on sacrificing positional data.

### 4.3 Retrieval and reconstruction costs

| Corpus | Policy | Append median (us) | Source read median (us) | Rank median (us) | Receipt median (us) |
|---|---|---:|---:|---:|---:|
| cpython | snapshot | 2005.95 | 144.19 | 100.07 | 1240.71 |
| cpython | bounded_anchor | 2222.06 | 157.63 | 98.47 | 1220.47 |
| bips | snapshot | 1263.40 | 72.85 | 73.22 | 1043.35 |
| bips | bounded_anchor | 1278.66 | 69.73 | 72.57 | 898.30 |

Logical decoded-byte amplification is 1.8557x for CPython and 1.8559x for BIPs; all requests satisfy the explicit bounds. Anchor reads can activate more total compressed payload than independent snapshots when every revision is requested. CPython median append and source read costs increase by approximately 10.8% and 9.3%; BIPs observed medians are similar. The rank and receipt timings are three randomized warm passes, with policies interleaved after reopen; append measurements are sequential builds, snapshot first in both jobs. Timings are single-runner descriptive observations and not evidence for a general speedup. WAL file sizes before checkpoint decrease from 58,969,592 to 54,322,232 bytes (CPython) and 63,439,792 to 59,575,232 bytes (BIPs), but these are allocated file sizes, not physical write traffic.

### 4.4 Correctness and failure tests

All 750 retained sources reconstruct byte-exactly under each policy. Each policy passes 640 native ranking comparisons (3,378 ranked hit positions) across the two corpora with zero observed score error. Receipt bodies and digests match across policies. Each corpus and policy passes 80 pinned-snapshot and 80 later-snapshot replay checks and 320 reopen checks. Five process-death stages (source, index, ledger, meta, commit) per policy per corpus test rollback or visibility of a committed state; process termination is not a power-loss experiment. External receipt exports are not in the archive sizes; they are 397,017 and 410,807 bytes per policy respectively.

### 4.5 Development controls

The earlier Versions corpus was repeatedly used for development and must not be reported as independent validation. R120 demonstrated rank drift when all-history statistics were used instead of active statistics. R123 showed large savings for term-frequency-only indexes but not position-matched functionality. R124 and R125 reconstructed positions exactly but incurred high latency. R126 reduced phrase reconstruction overhead but added storage. R127 selective TF accelerated common-term and tail latency at a small storage premium, while losing median latency; R128 speculative candidate ordering reduced full scoring but incurred excessive bound-construction cost. These are secondary ablations, not cumulative speedups and not the primary R129 system.

### 4.6 Matched stronger controls (R130)

The next evaluation reuses the exact R129 source manifests and query plans, which are verified before accepting results. Nine causal source policies share the same full positional archive and replay contract: independent snapshots, previous-revision dictionaries with maximum depths 1/2/4/8, latest literal anchors with maximum ordinal distances 4/8, a previous-only literal dictionary with the same frame/activation/decode bounds as the proposed policy, and the unchanged four-candidate bounded-anchor policy. The matched-budget previous-only arm isolates the benefit of searching older eligible anchors. We report nondominance over complete archive storage, aggregate decoded-byte amplification, worst-request decoded and activated ratios, and maximum dependency depth. Timing remains descriptive pending repeated runners. These are reused validation cohorts, not newly independent held-out tests.

Both final jobs passed on commit a327ad56d530968f7732d30b7f74a3e9b9c99476, run https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45493072346. Exact R129 manifests and query plans matched. Across nine arms, 6750 source readbacks, 5760 historical ranking comparisons, 90 process-death stage checks, zero observed rank-score error. CDG is nondominated on both corpora using the five declared objectives; it is the smallest of the tested one-hop policies. The depth-8 chains are smaller by 57,344 B (CPython) and 69,632 B (BIPs); CDG incurs 1.11%/1.48% more archive bytes but 53.93%/53.79% less aggregate decoded work. Compared to the matched-budget immediate predecessor, CDG reduces archive size by 24.29%/19.57% at higher aggregate decoded work. Compared with anchor8 the reduction is only 1.32%/1.44%. Neither general compression superiority nor timing superiority follows. The R130 cohorts are reused validation, and depth-8 may be preferable for storage-only workloads.

| Corpus | Policy | Archive B | Payload B | Mean decode ratio | Max decode ratio | Max activation ratio | Depth |
|---|---|---:|---:|---:|---:|---:|---:|
| bips | prev_budget | 5943296 | 1652336 | 1.4692 | 2.1435 | 1.2024 | 1 |
| bips | prev1 | 5943296 | 1650415 | 1.4700 | 2.2849 | 1.6256 | 1 |
| bips | snapshot | 7589888 | 3051292 | 1.0000 | 1.0000 | 1.0000 | 0 |
| bips | prev8 | 4710400 | 610268 | 4.0162 | 9.4258 | 1.6898 | 8 |
| bips | prev4 | 4894720 | 771101 | 2.7875 | 5.8305 | 1.6464 | 4 |
| bips | anchor4 | 4952064 | 794612 | 1.7600 | 2.2851 | 1.6263 | 1 |
| bips | prev2 | 5365760 | 1175193 | 1.9074 | 3.1263 | 1.2519 | 2 |
| bips | anchor8 | 4849664 | 672462 | 1.8119 | 2.2992 | 1.6530 | 1 |
| bips | bounded_anchor | 4780032 | 568414 | 1.8559 | 2.0696 | 1.2077 | 1 |
| cpython | prev_budget | 6881280 | 2357525 | 1.4681 | 2.0363 | 1.0837 | 1 |
| cpython | prev1 | 6881280 | 2357525 | 1.4681 | 2.0363 | 1.0837 | 1 |
| cpython | snapshot | 9166848 | 4406056 | 1.0000 | 1.0000 | 1.0000 | 0 |
| cpython | prev8 | 5152768 | 804822 | 4.0278 | 8.9986 | 1.2038 | 8 |
| cpython | prev4 | 5521408 | 1139618 | 2.7395 | 5.0647 | 1.2038 | 4 |
| cpython | anchor4 | 5586944 | 1169022 | 1.7427 | 2.0360 | 1.0961 | 1 |
| cpython | prev2 | 6123520 | 1689774 | 1.9029 | 3.0446 | 1.1059 | 2 |
| cpython | anchor8 | 5279744 | 868378 | 1.8148 | 2.0360 | 1.1523 | 1 |
| cpython | bounded_anchor | 5210112 | 745283 | 1.8557 | 2.0360 | 1.1583 | 1 |

### 4.7 Budget sensitivity and codec screening (R131)

Both jobs passed at 302fb912d41b1baef77d5850954346a3402b8e6b, run https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45494253552. R129 manifests and workloads matched. Across 11 integrated arms: 8250 exact source readbacks, 7040 ranking comparisons, 110 process-death checks; zero observed score error. Candidate counts 1,2,4,8 have identical deterministic metrics on both corpora; this does not prove identical choices or universal equivalence. Tight activation (1.1x) strictly dominates bounded_anchor on CPython under the five declared objectives (5,185,536 vs 5,210,112 B), but the frozen policy remains nondominated on BIPs (4,780,032 vs 4,800,512 B). Tight decode (1.75x) nearly eliminates useful deltas. Relaxed activation does not improve storage. Local choices alter future anchor availability; specific causal mechanisms require anchor tracing. Source-only xdelta3 3.0.11 has larger payloads than matched Zstd predecessor policies at depths 1/4/8 on both corpora. This is not an integrated VCDIFF archive comparison. Do not retrospectively replace the frozen policy.

| Corpus | Policy | Archive B | Payload B | Mean decoded ratio | Max decoded ratio | Max activated ratio | Depth |
|---|---|---:|---:|---:|---:|---:|---:|
| cpython | relaxed_activation | 5210112 | 745283 | 1.8557 | 2.0360 | 1.1583 | 1 |
| cpython | tight_decode | 9166848 | 4406056 | 1.0000 | 1.0000 | 1.0000 | 0 |
| cpython | k2 | 5210112 | 745283 | 1.8557 | 2.0360 | 1.1583 | 1 |
| cpython | k8 | 5210112 | 745283 | 1.8557 | 2.0360 | 1.1583 | 1 |
| cpython | snapshot | 9166848 | 4406056 | 1.0000 | 1.0000 | 1.0000 | 0 |
| cpython | anchor8 | 5279744 | 868378 | 1.8148 | 2.0360 | 1.1523 | 1 |
| cpython | k1 | 5210112 | 745283 | 1.8557 | 2.0360 | 1.1583 | 1 |
| cpython | prev8 | 5152768 | 804822 | 4.0278 | 8.9986 | 1.2038 | 8 |
| cpython | tight_activation | 5185536 | 740820 | 1.8537 | 2.0360 | 1.0973 | 1 |
| cpython | relaxed_frame | 5210112 | 745283 | 1.8557 | 2.0360 | 1.1583 | 1 |
| cpython | bounded_anchor | 5210112 | 745283 | 1.8557 | 2.0360 | 1.1583 | 1 |
| bips | relaxed_activation | 4792320 | 568561 | 1.8571 | 2.2992 | 1.6530 | 1 |
| bips | tight_decode | 7565312 | 3030643 | 1.0059 | 1.5203 | 1.0862 | 1 |
| bips | k2 | 4780032 | 568414 | 1.8559 | 2.0696 | 1.2077 | 1 |
| bips | k8 | 4780032 | 568414 | 1.8559 | 2.0696 | 1.2077 | 1 |
| bips | snapshot | 7589888 | 3051292 | 1.0000 | 1.0000 | 1.0000 | 0 |
| bips | anchor8 | 4849664 | 672462 | 1.8119 | 2.2992 | 1.6530 | 1 |
| bips | k1 | 4780032 | 568414 | 1.8559 | 2.0696 | 1.2077 | 1 |
| bips | prev8 | 4710400 | 610268 | 4.0162 | 9.4258 | 1.6898 | 8 |
| bips | tight_activation | 4800512 | 598762 | 1.8380 | 2.0696 | 1.0992 | 1 |
| bips | relaxed_frame | 4780032 | 568414 | 1.8559 | 2.0696 | 1.2077 | 1 |
| bips | bounded_anchor | 4780032 | 568414 | 1.8559 | 2.0696 | 1.2077 | 1 |

### 4.8 Fresh histories and runner re-execution (R132)

All six jobs passed on d7be66b25d0c7084b8d5cfe163b817238f453a70, https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45496514345. Four unique corpus/window configurations; repeated large jobs must not be counted as new datasets. Frozen bounded policy is nondominated in all four measured configurations. Latest-only and original four-candidate encodings match exactly in all four configurations by ordered dependency and payload digest. Large replicates agree on manifests, workload, deterministic metrics and encoding digests for every policy. Conventional anchor8 is smaller on both Kubernetes configurations; CDG has lower worst-case activation and decode ratios, not universal storage superiority. Exclusions of missing paths and different baseline windows limit pure scaling interpretation. Two runner repetitions are descriptive, not a confidence interval. They are a re-execution of the same code on different hardware, not an independent reproduction, and are not described as one.

| Corpus | Window | Retained docs | Revisions | Snapshot B | Bounded B | Saving | Depth-8 premium | Decode reduction vs prev8 | Anchor8 B |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| gitdocs | 400 | 80 | 221 | 3526656 | 2187264 | 37.98% | 0.00% | 44.20% | 2203648 |
| gitdocs | 800 | 160 | 667 | 9461760 | 5582848 | 41.00% | 5.09% | 53.97% | 5615616 |
| k8sdocs | 400 | 69 | 144 | 1269760 | 929792 | 26.77% | 1.79% | 40.37% | 925696 |
| k8sdocs | 800 | 141 | 378 | 3334144 | 2215936 | 33.54% | 3.84% | 50.86% | 2207744 |

| Corpus | Runner CPU | Seed | Append median us | Source read median us |
|---|---|---:|---:|---:|
| gitdocs | Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz | 133 | 1286.16 | 78.01 |
| gitdocs | AMD EPYC 7763 64-Core Processor | 132 | 1506.54 | 81.51 |
| k8sdocs | AMD EPYC 9V74 80-Core Processor | 133 | 860.81 | 39.20 |
| k8sdocs | Intel(R) Xeon(R) 6975P-C | 132 | 783.80 | 36.48 |

### 4.9 Claim audit (R133)

The explicit one-hop logical byte inequalities follow directly from eligibility and the decoder visiting only a literal parent and the requested revision. They do not bound page reads, execution time or memory, nor imply global optimality of greedy selection. See the R133 audit for proof scope and a preregistered restricted offline oracle. Both R133 jobs passed (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45497029658). On Git (667 revisions), greedy payload 884,795 B versus restricted offline optimum 871,706 B (1.48% less); six of 160 documents improved. On Kubernetes (378 revisions), greedy 349,176 B versus 344,556 B (1.32% less); four of 141 documents improved. These are source-only comparisons, not archive size or general optimality. The oracle verifies the frozen R132 manifest and reproduces the k1 payload totals. Further tuning of this restricted policy has little measured headroom on these two cohorts.

### 4.10 External Git pack comparison (R134)

All four original-code jobs passed on 6635c9d163c1dea640ccf1ccd4f5593032af2512 (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45498911419), with 8,975 exact source readbacks, 6,400 historical rank checks and zero observed BM25 score error. Native Git packfiles at depth 1 produce smaller finalized archives than CDG in every corpus: CDG incurs a 6.4–11.5% complete-archive premium. Worst-request logical decoded ratios for CDG are 2.04–2.25x versus 3.04–12.66x for depth-1 Git. Mean logical decoded work is also lower for CDG, but the difference is modest. Git pack depth does not constrain relative reconstructed byte volume: a single large parent can exceed a small requested object by an arbitrary factor. These are empirical finalized readback comparisons, not matched incremental updates or crash semantics. Git uses offline cross-document selection and charges entry headers in activation accounting. Its compressed objects reside outside SQLite, unlike CDG, so page-layout effects contribute to total size differences. This motivates an additional layout-matched control; no pure codec or timing superiority claim.

| Corpus | Policy | Total archive B | Mean decode ratio | Max decode ratio | Max activated ratio | Depth |
|---|---|---:|---:|---:|---:|---:|
| k8sdocs | snapshot | 3334144 | 1.0000 | 1.0000 | 1.0000 | 0 |
| k8sdocs | bounded_anchor | 2215936 | 1.7797 | 2.2496 | 1.4090 | 1 |
| k8sdocs | git_pack_depth1 | 1987197 | 1.9217 | 11.2576 | 8.4506 | 1 |
| k8sdocs | git_pack_depth8 | 1937308 | 2.8807 | 30.5929 | 10.9250 | 5 |
| k8sdocs | git_pack_depth50 | 1936778 | 3.5098 | 30.5929 | 10.9250 | 7 |
| bips | snapshot | 7589888 | 1.0000 | 1.0000 | 1.0000 | 0 |
| bips | bounded_anchor | 4780032 | 1.8559 | 2.0696 | 1.2077 | 1 |
| bips | git_pack_depth1 | 4481814 | 1.9100 | 3.0444 | 2.5605 | 1 |
| bips | git_pack_depth8 | 4423074 | 3.0208 | 8.3150 | 2.7034 | 7 |
| bips | git_pack_depth50 | 4422008 | 3.5723 | 10.4394 | 2.7168 | 9 |
| cpython | snapshot | 9166848 | 1.0000 | 1.0000 | 1.0000 | 0 |
| cpython | bounded_anchor | 5210112 | 1.8557 | 2.0360 | 1.1583 | 1 |
| cpython | git_pack_depth1 | 4896182 | 1.9061 | 12.6649 | 9.0721 | 1 |
| cpython | git_pack_depth8 | 4807716 | 3.1593 | 8.2150 | 1.6265 | 7 |
| cpython | git_pack_depth50 | 4806305 | 3.8686 | 12.3863 | 1.6265 | 11 |
| gitdocs | snapshot | 9461760 | 1.0000 | 1.0000 | 1.0000 | 0 |
| gitdocs | bounded_anchor | 5582848 | 1.8203 | 2.1584 | 1.2603 | 1 |
| gitdocs | git_pack_depth1 | 5008193 | 1.8711 | 3.0358 | 1.9381 | 1 |
| gitdocs | git_pack_depth8 | 4932777 | 2.8900 | 8.1857 | 1.9752 | 7 |
| gitdocs | git_pack_depth50 | 4930576 | 3.2654 | 11.4523 | 1.9785 | 10 |

### 4.11 Physical layout and published WikECD (R135)

All four jobs passed on 79bd29fd747d95134e578179e71a46787a209b5e, https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45499545120. 10,770 exact readbacks and 7,680 historical ranking comparisons, zero observed score error. Packed CDG is within -0.39% to +1.17% of finalized Git depth-1 total size from R134; the logical reconstruction metrics are unchanged from inline CDG. Relative to matched packed independent snapshots it reduces total bytes by 30.9–42.6%. Published WikECD 0.1.1 default artifacts occupy 24.9–57.9% more-reducible total archive bytes (CDG reduction relative to WikECD). Both tested WikECD settings produce almost entirely literal anchors; neither establishes a strong tuned WikECD frontier, and no Wikipedia-native corpus has been tested here. WikECD partition-prefix source volume is a proxy, not actual decoder byte traffic; separately measured full JSON inflation/activation must not be conflated with it. Sidecar layout does not have atomic append/crash parity.

| Corpus | Policy | Total archive B | SQLite B | Sidecar B | Mean logical decode ratio | Max activation ratio |
|---|---|---:|---:|---:|---:|---:|
| bips | snapshot | 7589888 | 7589888 | 0 | 1.0000 | 1.0000 |
| bips | bounded_anchor | 4780032 | 4780032 | 0 | 1.8559 | 1.2077 |
| bips | snapshot_sidecar | 6983452 | 3932160 | 3051292 | 1.0000 | 1.0000 |
| bips | bounded_anchor_sidecar | 4500574 | 3932160 | 568414 | 1.8559 | 1.2077 |
| bips | wiki_default | 7843814 | 3932160 | 3911654 | 1.0000 | 47.5466 |
| bips | wiki_large_budget | 7848411 | 3932160 | 3916251 | 1.0010 | 47.5468 |
| cpython | snapshot | 9166848 | 9166848 | 0 | 1.0000 | 1.0000 |
| cpython | bounded_anchor | 5210112 | 5210112 | 0 | 1.8557 | 1.1583 |
| cpython | snapshot_sidecar | 8600360 | 4194304 | 4406056 | 1.0000 | 1.0000 |
| cpython | bounded_anchor_sidecar | 4939587 | 4194304 | 745283 | 1.8557 | 1.1583 |
| cpython | wiki_default | 11719088 | 4194304 | 7524784 | 1.0000 | 53.5656 |
| cpython | wiki_large_budget | 11719636 | 4194304 | 7525332 | 1.0000 | 53.5658 |
| k8sdocs | snapshot | 3334144 | 3334144 | 0 | 1.0000 | 1.0000 |
| k8sdocs | bounded_anchor | 2215936 | 2215936 | 0 | 1.7797 | 1.4090 |
| k8sdocs | snapshot_sidecar | 2864806 | 1630208 | 1234598 | 1.0000 | 1.0000 |
| k8sdocs | bounded_anchor_sidecar | 1979384 | 1630208 | 349176 | 1.7797 | 1.4090 |
| k8sdocs | wiki_default | 2637350 | 1630208 | 1007142 | 1.0000 | 34.9299 |
| k8sdocs | wiki_large_budget | 2638392 | 1630208 | 1008184 | 1.0008 | 34.9305 |
| gitdocs | snapshot | 9461760 | 9461760 | 0 | 1.0000 | 1.0000 |
| gitdocs | bounded_anchor | 5582848 | 5582848 | 0 | 1.8203 | 1.2603 |
| gitdocs | snapshot_sidecar | 8358433 | 4182016 | 4176417 | 1.0000 | 1.0000 |
| gitdocs | bounded_anchor_sidecar | 5066811 | 4182016 | 884795 | 1.8203 | 1.2603 |
| gitdocs | wiki_default | 8355922 | 4182016 | 4173906 | 1.0000 | 36.6238 |
| gitdocs | wiki_large_budget | 8361662 | 4182016 | 4179646 | 1.0024 | 36.6243 |

### 4.12 Large real news revision workload (R136)

R136 completed on commit 9b06f135 (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45500923265). Exhausted all 12,841 eligible AP documents, yielding 74,364 derived text revisions (target 100,000 not reached), 327,838,512 raw bytes and 446,184 exact readbacks across six policies. Source-only SQLite bytes fall from 300,437,504 to 132,505,600 (55.90% reduction) for bounded_anchor. Relative to prev8 the archive premium is 17.68% and mean logical decoded work falls 54.84%. Worst-case decoded ratios: prev8 489.02x, anchor8 128.89x, CDG 2.4877x; worst activation CDG 1.5x. Four candidates improve source SQLite size by 4.15% and payload by 4.41% against k1, reversing the small-corpus equivalence finding. This is evidence of workload sensitivity, not universal multi-anchor superiority. NewsEdits is derived sentence text; no original news byte identity, FTS index, chronological global replay, or RAG accuracy is tested. The source database and selection hashes are recorded in results.

| Policy | Source SQLite B | Payload B | Mean decode | Max decode | Max activation |
|---|---:|---:|---:|---:|---:|
| snapshot | 300437504 | 149369811 | 1.0000 | 1.0000 | 1.0000 |
| prev8 | 112594944 | 51566108 | 3.6380 | 489.0189 | 86.8889 |
| anchor8 | 148963328 | 67227462 | 1.7436 | 128.8889 | 50.5926 |
| k1 | 138244096 | 62752187 | 1.6220 | 2.4877 | 1.5000 |
| bounded_anchor | 132505600 | 59982761 | 1.6428 | 2.4877 | 1.5000 |
| tight_activation | 134160384 | 62421909 | 1.5921 | 2.3164 | 1.1000 |

### 4.13 Commit-last packed source storage (R137)

All four original-code jobs passed on 17e8c5ef, https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45501430997. Across two packed arms and four cohorts: 3,590 exact source readbacks, 2,560 historical rank comparisons, 640 pinned receipt comparisons, zero observed score error, 36 enumerated process-death cases (additional duplicate unit executions not counted). All nine stages per corpus recovered with expected generation visibility and successful retry, including old pinned readers. Packed snapshot and bounded payload totals match frozen controls. Packed transactional archive adds 4,128 bytes relative to R135 finalized CDG on each corpus, remaining between -0.19% and +1.25% of finalized native depth-1 Git bytes. The comparison is storage/readback parity only, not Git update parity. Append latency includes per-frame fsync; no same-run inline timing arm. Process death is not power loss, cooperating writers only, no file creation crash or compaction guarantee.

| Corpus | Policy | Archive B | Payload B | Append median us | Read median us | Mean decode | Max decode |
|---|---|---:|---:|---:|---:|---:|---:|
| k8sdocs | snapshot | 2868934 | 1234598 | 1275.43 | 28.39 | 1.0000 | 1.0000 |
| k8sdocs | bounded_anchor | 1983512 | 349176 | 1353.57 | 39.58 | 1.7797 | 2.2496 |
| gitdocs | snapshot | 8362561 | 4176417 | 2063.23 | 27.61 | 1.0000 | 1.0000 |
| gitdocs | bounded_anchor | 5070939 | 884795 | 1805.60 | 44.52 | 1.8203 | 2.1584 |
| bips | snapshot | 6987580 | 3051292 | 1545.94 | 36.51 | 1.0000 | 1.0000 |
| bips | bounded_anchor | 4504702 | 568414 | 1620.41 | 52.22 | 1.8559 | 2.0696 |
| cpython | snapshot | 8604488 | 4406056 | 2912.61 | 84.29 | 1.0000 | 1.0000 |
| cpython | bounded_anchor | 4943715 | 745283 | 3250.46 | 122.72 | 1.8557 | 2.0360 |

### 4.14 Integrated historical retrieval at news scale (R138)

Both original-code jobs passed, https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45501922438 (3e41b275). Full AP: 74,364 revisions, 12,841 articles, complete archive 312,521,715 -> 223,142,857 bytes (28.60% reduction), payload 149,369,811 -> 59,982,761 bytes. 168,746 exact source readbacks across both nested cohorts and both policies, 1,024 historical ranking comparisons and receipt replays per operation type, 7,632 extractive packets; zero observed BM25 score error. Full cohort: 395/1,430 historical hit occurrences lose their exact query-matching line in the latest version, 578/1,430 have changed source bytes. These are repeated query-hit occurrences, not unique documents; historical current-only comparison uses synthetic ordinal schedule and lexical probes without relevance labels. Both snapshot and compressed archive replay exactly; compression does not improve evidence correctness over version-preserving snapshots. Timings descriptive, no LLM answers, no claim of semantic hallucination reduction. Smaller cohort is nested, not independent.

| Revisions | Policy | Complete bytes | Payload bytes | Append median us | Source read median us | Mean decode | Max decode |
|---:|---|---:|---:|---:|---:|---:|---:|
| 10009 | snapshot | 42846800 | 20175408 | 697.53 | 13.54 | 1.0000 | 1.0000 |
| 10009 | bounded_anchor | 30691764 | 8020372 | 749.07 | 23.77 | 1.6459 | 2.4826 |
| 74364 | snapshot | 312521715 | 149369811 | 785.51 | 20.63 | 1.0000 | 1.0000 |
| 74364 | bounded_anchor | 223142857 | 59982761 | 863.19 | 32.12 | 1.6428 | 2.4877 |

| Revisions | Cutoff | Article ranking changed | Hits | Changed source bytes | Missing exact query-matching line |
|---:|---:|---:|---:|---:|---:|
| 10009 | 1744 | 56/64 | 465 | 340 | 226 |
| 10009 | 4499 | 53/64 | 477 | 190 | 142 |
| 10009 | 7254 | 50/64 | 486 | 94 | 76 |
| 74364 | 12841 | 55/64 | 473 | 344 | 232 |
| 74364 | 33348 | 55/64 | 480 | 157 | 109 |
| 74364 | 53856 | 46/64 | 477 | 77 | 54 |

### 4.15 Negative result: query-conditioned materialization (R139)

Both original-code jobs passed (029cabdf, https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45503944736). Query-density materialization does not transfer reliably: on the full 74,364-revision cohort, at 50 bp of prefix payload (166,337 B budget), training avoided 403,380 decoded bytes, heldout avoided 5,790 of 4,999,880 bytes (0.116%); LFU saved 12,867 (0.257%), uniform saved 12,735 (0.255%). Fractional hindsight upper bound 818,703 bytes (16.37%) is not achieved or necessarily feasible as an integer allocation. At 1, 5 and 10 bp query-density saves zero heldout bytes; on nested 10,009-revision cohort it saves zero at every budget. Sparse disjoint lexical probes limit generalization; results do not establish that real access prediction is impossible. No physical rewrite or online performance claim. Exclude materialization from main contribution, retain negative result.

### 4.16 TimIR component reproduction (R140)

All three original-code jobs passed on 39110266 (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45508779561). Unmodified upstream backend builds. On BIPs and Git documentation, the actual pinned TimIR DAO scoring SQL running on MonetDB 11.55.7 with Lucene 8.4.1 tokenization/norms exactly matches the ordered native Lucene result names for all 576 single-term historical comparisons, with 576 exact repeat checks; maximum common-score discrepancies 0.000587771 and 0.000800752, respectively. These are distinct scorer semantics, not directly comparable to FTS5 score errors. Upstream SHA256 SQL fingerprint is in raw results. Docker image digest sha256:a71e6e8c8402beadc51aebf944b465ee5b185c7ae4a9e6808b5d9133ee921786. This is a strong existing historical rank competitor; no claim CDG improves TimIR rank quality, size or speed. Component-level reproduction, not full-service ingestion or full matched source storage.

### 4.17 Dated labeled retrieval (R141)

R141 passed on b8f28140 (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45510196315). 1,161 released source texts for 1,157 URLs (only four multiversion URLs), six distinct cutoffs, 256 deterministic cases of 1,621 eligible; 3,700 ambiguous/nonextractive cases excluded. Historical vs latest-only answer-token coverage: top-1 93/256 vs 82/256, top-5 140 vs 144, top-10 146 vs 151. Two historical-only and seven latest-only top-10 successes. Ordered document lists change on 220/256; latest-URL resolution of original hits retains 146/256 top-10 coverage. Both snapshot and CDG replay all 256 historical receipts exactly, zero observed score error, 2,322 exact source readbacks and 5,094 evidence hit occurrences across arms. Complete archive 6,583,848 -> 6,564,548 bytes (0.293% reduction). Little revision redundancy explains limited compression benefit; no claim of semantic answer accuracy or consistent relevance superiority. Actual released read timestamps, not event timestamps; extracted text, relation-derived questions with human-validated sources, lexical gold presence proxy.

### 4.18 Large-scale external pack controls (R142)

R142 both jobs passed on e3258cb7 (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45511038427). Full AP has 41,282 unique source objects, 33,082 duplicate revision occurrences. Transactional CDG 223,142,857 B; coalesced CDG 215,190,054 B; coalesced snapshots 240,460,559 B; Git depth-one 214,888,975 B. Coalesced CDG premium 0.1401%, transactional CDG premium 3.84%; mean decode 1.64283 vs Git1 1.39757; maximum decode 2.48765 vs 32.58966 (92.37% lower), maximum activation 1.5 vs 19.10818. All seven arms on both nested cohorts: 590,611 exact readbacks, 3,584 ranking comparisons, zero observed score error. Coalescing is finalized read-only, not transactional. Git average logical decoding wins; no CPU or I/O superiority claim.

| Revisions | Policy | Complete B | Mean decode | Max decode | Max activation |
|---:|---|---:|---:|---:|---:|
| 74364 | snapshot | 312521715 | 1.0000 | 1.0000 | 1.0000 |
| 74364 | bounded_anchor | 223142857 | 1.6428 | 2.4877 | 1.5000 |
| 74364 | snapshot_coalesced | 240460559 | 1.0000 | 1.0000 | 1.0000 |
| 74364 | bounded_anchor_coalesced | 215190054 | 1.6428 | 2.4877 | 1.5000 |
| 74364 | git_pack_depth1 | 214888975 | 1.3976 | 32.5897 | 19.1082 |
| 74364 | git_pack_depth8 | 215040168 | 1.4361 | 22.4914 | 12.8679 |
| 74364 | git_pack_depth50 | 214965895 | 1.4584 | 44.3464 | 20.5990 |
| 10009 | snapshot | 42846800 | 1.0000 | 1.0000 | 1.0000 |
| 10009 | bounded_anchor | 30691764 | 1.6459 | 2.4826 | 1.4983 |
| 10009 | snapshot_coalesced | 33415658 | 1.0000 | 1.0000 | 1.0000 |
| 10009 | bounded_anchor_coalesced | 29820949 | 1.6459 | 2.4826 | 1.4983 |
| 10009 | git_pack_depth1 | 29657017 | 1.4379 | 14.4250 | 9.9435 |
| 10009 | git_pack_depth8 | 29566234 | 1.5139 | 30.1449 | 14.9159 |
| 10009 | git_pack_depth50 | 29557987 | 1.5352 | 38.9305 | 14.9159 |

### 4.19 Adversarial transactional validation (R143)

R143 both stress jobs passed on 24b5114b (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45511276311). 1,280 acknowledged operations across eight concurrent process-death cases, 1,290 committed source checks, 168 pinned-reader checks, 96 native rank comparisons, 12 injected failure cases. All expected commit visibility and retry conditions pass. Eight source/pointer corruption cases rejected; two origin-metadata mutations leave v1 receipt unchanged, confirming known provenance-binding gap. Python fault injection, not VFS or power-loss validation.

### 4.20 Provenance commitment repair (R144)

Corrected R144 commit 0e4ce97d passed both jobs (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45568478507). 19 unit tests per job: nine mutation cases, nine process-death stages, SQL UDF regression. Both v1/v2 arms on both nested AP cohorts: 256 historical ranking/replay checks, zero observed score error, 168,746 audited source occurrences (one complete audit per arm/cohort, repeated audits not counted). Identical compressed payloads. Full AP v2 adds 3,080,192 B (1.38%) and 5.11% median append latency in this run, but median replay rises from 45.217 to 393.885 ms (8.71x), p95 49.850 to 626.075 ms. Linear metadata-prefix scan is expensive. V2 binds manifest and origin rows against a trusted external digest; no publisher authentication or full nonhit-source verification per replay. Timings descriptive, sequential builds.

| Revisions | Receipt | Complete archive B | Append median us | Replay median us | Replay p95 us |
|---:|---|---:|---:|---:|---:|
| 74364 | v1 | 223142857 | 1093.43 | 45217.02 | 49850.16 |
| 74364 | v2 | 226223049 | 1149.30 | 393884.73 | 626075.08 |
| 10009 | v1 | 30691764 | 1028.61 | 6142.74 | 7009.25 |
| 10009 | v2 | 31109556 | 1053.82 | 47086.75 | 74877.05 |

### 4.21 Transactional encoded-frame reuse (R145, partial)

Corrected R145 commit 0028b46a: 10,009-revision job passed (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45691626610); full job still pending at archival. Snapshot 42,846,800 B, snapshot reuse 33,673,706 B, bounded anchor 30,691,764 B, bounded anchor reuse 30,111,765 B. Reuses 3,566 encoded frames, identical logical reconstruction metrics, 40,036 exact reads and 1,024 historical rank comparisons with zero observed score error. Catalog overhead charged. No full cohort claim.

### 4.22 Snapshot-local batch verification (R146)

Both R146 jobs passed on 911f44f3 (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45691769935). Small cohort 16/64 receipt median total speedups 6.47x/5.76x; full cohort 7.50x/7.08x (6.652s to 0.887s; 16.488s to 2.329s). Full mixed metadata rows 2,790,544 to 74,364 (37.53x reduction). Single receipt unchanged/slightly slower; no asymptotic gain for single queries. All verified receipt bodies identical. Three warm randomized method-order repeats, no cross-transaction trust cache, no extra archive storage.

### 4.23 Full transactional deduplication (R145)

Both corrected R145 jobs passed on 0028b46a (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45691626610). Full AP: ordinary transactional snapshots 312,521,715 B, snapshot reuse 242,336,527 B, bounded-anchor 223,142,857 B, bounded-anchor reuse 217,258,534 B. Reuse eliminates 28,649 encoded frames and saves 5,884,323 complete archive bytes after catalog overhead (2.637%). Identical logical costs and source bytes. Across both cohorts, 337,492 exact source reads, 2,048 ranking comparisons, zero observed score error. Seventeen tests per job including 15 process-death configurations. No v2 provenance in these arms.

### 4.24 Integrated archive (R147)

Both R147 jobs passed on 0ff28386 (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45692480729). Integrated archive 30,525,461 B (10,009 revisions) and 220,334,630 B (74,364 revisions). Full source payload 52,029,958 B, 45,715 distinct encoded frames, 28,649 redundant occurrences. Full maximum decoded ratio 2.4876543, activation 1.5, mean decoded ratio 1.6428339. Across nested cohorts 84,373 source reads, 512 native ranking checks, 128 batch receipt replays, 32 pinned checks; zero observed score error. Sixteen unit tests per job including new/reuse crash paths and independent provenance mutation. Full archive 29.50% smaller than original R138 transactional snapshots and 2.53% larger than finalized Git depth one, but neither comparator has v2 provenance. No feature-matched v2 snapshot comparison yet. Full 64-receipt batch 2.309s, descriptive single execution. No power-loss durability, publisher authentication or cross-run latency superiority claim.

### 4.25 Final matched v2 control (R148)

Both R148 jobs passed on 3860a079 (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45695155698). Fully matched v2 transactional deduplicated snapshots vs bounded anchors: 34,087,402 -> 30,525,461 B (10.45%) and 245,412,623 -> 220,334,630 B (10.22%). Full payload 77,308,655 -> 52,029,958 B. Same ordered receipt commitment fingerprints; 168,746 exact source reads, 1,024 rank comparisons, 256 batch receipt replays, zero observed score error. Full matched median append 745.8 vs 868.9 us, descriptive. This supersedes unmatched snapshot reduction as the incremental encoding effect. Both cohorts nested; Git lacks v2/update parity.

### 4.26 Exploratory source and index improvements

Full AP job passed on 2af1dea6; 52,029,958 B baseline payload, 51,804,679 B marginal (mean logical decode 1.642834 -> 1.337043), 51,482,132 B global recipe (1.341151), 49,911,202 B sketch (1.372171). All exact source reconstructions and hard bounds passed; sketch elapsed 56.97 s vs baseline 22.51 s, descriptive. Marginal maintains per-article local anchor schema and is simplest candidate. Source-only, not complete archive.

All three R150 jobs passed on 6e019a15 (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45699732587). Full AP revision index 143,298,560 B vs quotient 78,172,160 B (45.45% reduction); 74,364 vs 41,282 indexed rows. Median prepared grouped query 437.562 vs revision 725.741 us; preparation 18.397 vs 15.474 ms. Small AP 19,525,632 -> 11,018,240 B. CLARK 2,715,648 -> 2,756,608 B (1.51% increase), negative control. 2,880 rank comparisons across all arms/corpora, zero observed score error; exact per-query df equivalence. Index-only, offline construction, not integrated archive. Prior art: document retrieval on repetitive string collections https://doi.org/10.1007/s10791-017-9297-7, universal indexes for highly repetitive document collections, temporal coalescing. No claim general index sharing is novel.

### 4.27 Joint transactional archive (R151)

Both R151 jobs passed on 4fe8797f (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45703003670). Full AP: original 220,334,630 B, marginal/revision 219,925,031 B, original/quotient 157,665,830 B, marginal/quotient 157,256,231 B (28.63% reduction vs original). Mean decoded amplification 1.642834 -> 1.337043; same maxima 2.487654 and 1.5. 337,492 exact readbacks, 2,048 native rank comparisons, 512 batch replays and identical receipt commitments. Median full rank receipt 43.128 -> 1.559 ms; batch 3.380 -> 0.768 s. The revision path also loads the entire rank ledger per query, whereas quotient uses native phrase joins and local lengths; timing does NOT isolate index sharing. R152 must compare a matched efficient revision query. Sequential same runner descriptive timings, no independent full corpus, power-loss or publisher authentication claim.

### 4.28 Native token equivalence and fair ranking controls

All four R152 jobs passed (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45881355795). Full AP: revision 144,404,480 B, raw quotient 79,261,696 B (41,282 indexed contents), token quotient 78,897,152 B (41,136 contents). Incremental token quotient saving 0.46%, 338 byte-distinct reuse occurrences; CLARK no additional equivalence; synthetic variants 20.81% saving not representative of real corpus. 11,520 native rank checks across four configurations, zero observed score error. Native tokenizer-vocab test passed. Token quotient not promoted.

Small AP R153 job passed (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45881449946). Legacy, optimized revision, quotient median rank receipt 6044.067, 1109.637, 971.505 us; median batch 485.275,184.625,171.543 ms. Most legacy-to-quotient speedup due to removing full ledger scan. Quotient vs fast revision 1.142x median rank speedup; 1.076x batch. All 2,304 rank comparisons exact and 576 v2 receipt replays across methods/repeats. Full job pending. Descriptive warm measurements.

### 4.29 Full fair timing control (R153)

Both R153 jobs passed on 6fe108d3 (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45881449946). Full AP median rank receipt legacy 21.711 ms, optimized revision 1.103 ms, quotient 1.128 ms; p95 25.412, 6.328, 5.841 ms. Median 64-receipt v2 batch 1.732 s, 0.453 s, 0.435 s. Quotient median rank ~2.3% slower than fast revision; batch ~3.8% lower elapsed time. No demonstrated material inherent median latency advantage of quotient at full scale; legacy comparison confounded by ledger scan. 4,608 native rank comparisons and 1,152 batch receipt replays across both cohorts, zero observed score error. Three warm interleaved repetitions, descriptive. Retain fast revision as latency baseline; storage advantage remains independently verified.

### 4.30 Bounded phrase fragment index (R154)

All three R154 jobs passed on af08061f (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45882031896). 9,984 native rank comparisons across three configurations, four arms, two repeats, 104 probes and four cutoffs; zero observed score error and identical df across arms. Small AP raw quotient 11,153,408 B vs CDC64 14,295,040 B, CLARK 2,777,088 vs 4,591,616 B. Full AP raw 79261696 B vs CDC64 96403456 B. Physical catalog and mapping overhead charged, query timings descriptive. No promotion; R155 tests a finalized compact mapping and boundary bridge separately. Index-only, phrase length <=8, not exact-source reconstruction.

| Corpus | Revisions | Index | Physical B | FTS B | Median query us |
|---|---:|---|---:|---:|---:|
| ap | 74364 | raw | 79261696 | 73351168 | 537.169 |
| ap | 74364 | fixed32 | 187731968 | 101036032 | 1050.151 |
| ap | 74364 | cdc32 | 125558784 | 69537792 | 815.433 |
| ap | 74364 | cdc64 | 96403456 | 63143936 | 772.808 |
| ap | 10009 | raw | 11153408 | 10387456 | 133.704 |
| ap | 10009 | fixed32 | 26726400 | 14606336 | 384.976 |
| ap | 10009 | cdc32 | 18771968 | 10657792 | 310.731 |
| ap | 10009 | cdc64 | 14295040 | 9580544 | 262.159 |
| clark | 1161 | raw | 2777088 | 2527232 | 147.795 |
| clark | 1161 | fixed32 | 7049216 | 3944448 | 298.753 |
| clark | 1161 | cdc32 | 6275072 | 3694592 | 279.010 |
| clark | 1161 | cdc64 | 4591616 | 3145728 | 252.079 |

### 4.31 Finalized compact fragment representations (R155)

All three R155 jobs passed on 28a12aa6 (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45882429528). Full AP compact raw 77,455,360 B vs halo64 73,670,656 B (4.89% smaller), bridge64 85,602,304 B, bridge128 76,771,328 B. Median query raw 378.353 us vs halo64 831.601 us (2.20x slower); common prepared active mapping 12.343 vs 12.588 ms. Small AP halo64 10,993,664 vs raw 10,907,648 B (0.79% larger); CLARK all fragment arms larger. 9,984 native rank comparisons across all 3 corpora/configurations and 4 arms, identical df and scores. Finalized only; insertion catalogs dropped equally. No transactional or source recovery claim, phrases at most eight tokens. R155 supports a storage/latency tradeoff on the full cohort, not general dominance. R151 remains preferred integrated architecture.

| Corpus | Revisions | Arm | Final bytes | Pre-final bytes | Median query us |
|---|---:|---|---:|---:|---:|
| ap | 10009 | raw | 10907648 | 11153408 | 163.909 |
| ap | 10009 | halo64 | 10993664 | 14295040 | 360.733 |
| ap | 10009 | bridge64 | 12832768 | 18681856 | 386.989 |
| ap | 10009 | bridge128 | 11370496 | 14516224 | 305.415 |
| clark | 1161 | raw | 2719744 | 2777088 | 80.364 |
| clark | 1161 | halo64 | 3604480 | 4591616 | 196.072 |
| clark | 1161 | bridge64 | 4292608 | 6131712 | 193.247 |
| clark | 1161 | bridge128 | 3596288 | 4562944 | 160.969 |
| ap | 74364 | raw | 77455360 | 79261696 | 378.352 |
| ap | 74364 | halo64 | 73670656 | 96403456 | 831.601 |
| ap | 74364 | bridge64 | 85602304 | 125140992 | 847.714 |
| ap | 74364 | bridge128 | 76771328 | 98394112 | 801.510 |

### 4.32 Reversible positional self-index (R156)

All three R156 jobs passed on 82908b15 (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45882890268). Full AP marginal 148,455,424 B vs unsharded self-index 109,293,568 B (26.38% reduction); payload 51,804,679 vs 24,251,132 B (53.19% reduction). Median random read over 12 samples 47.25 us vs 1.143 s. 512 and 128 shards: 121,499,648 and 138,362,880 B; read medians 16.690 and 4.781 ms; query median 1.776 and 8.844 ms vs marginal 0.348 ms. CLARK 5,988,352 -> 3,981,312 B unsharded, median read 27.171 us -> 47.902 ms. All 342,136 source checks and 3,840 native rank comparisons passed. Read samples small, warm descriptive. Finalized source+index subset only, no provenance/transaction or physical byte-bound claim; shard size is object count. Full inverted-posting extraction impractical; R157 will materialize compressed forward predictor and replace positional postings with presence-only filtering, compare direct raw decode control.

| Corpus | Revisions | Arm | Physical B | Payload B | Median read us | Median query us |
|---|---:|---|---:|---:|---:|---:|
| ap | 74364 | marginal | 148455424 | 51804679 | 47.250 | 347.873 |
| ap | 74364 | self_unsharded | 109293568 | 24251132 | 1143346.008 | 332.440 |
| ap | 74364 | self_512 | 121499648 | 24251132 | 16690.454 | 1776.048 |
| ap | 74364 | self_128 | 138362880 | 24251132 | 4781.251 | 8843.878 |
| ap | 10009 | marginal | 20680704 | 7149439 | 34.186 | 316.129 |
| ap | 10009 | self_unsharded | 15331328 | 3365491 | 196657.709 | 310.645 |
| ap | 10009 | self_512 | 16605184 | 3365491 | 20291.122 | 550.908 |
| ap | 10009 | self_128 | 18788352 | 3365491 | 5547.042 | 1179.639 |
| clark | 1161 | marginal | 5988352 | 2538073 | 27.171 | 175.868 |
| clark | 1161 | self_unsharded | 3981312 | 1016466 | 47902.061 | 171.845 |
| clark | 1161 | self_512 | 4161536 | 1016466 | 21642.755 | 212.782 |
| clark | 1161 | self_128 | 4591616 | 1016466 | 5955.357 | 343.576 |

### 4.33 Forward representation (R157, partial)

Two R157 jobs passed on a69fa82b (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45884498231), full AP pending. Small AP marginal positional 20,684,800 B, marginal presence 12,734,464 B, forward positional 27,938,816 B, forward presence 19,988,480 B. Median query 287.937, 17,920.943,295.595,1274.113 us respectively. Median read 32.607,31.760,55.886,55.835 us. CLARK marginal positional 5,992,448 B, marginal presence 4,145,152 B, forward positional 6,660,096 B, forward presence 4,812,800 B. All 44,680 exact reads and 2,560 rank comparisons pass, hard logical source bounds preserved. Materialized predictor storage erases much of R156 advantage; presence-only marginal saves physical storage but retokenization makes queries expensive. R158 tests exact compressed frequency lists with longer phrase fallback; finalized subset only, no production or full archive claim.

### 4.34 Full forward and frequency controls (R157–R158)

All three R157 jobs passed. Full AP positional/marginal 148,459,520 B; presence/marginal 91,381,760 B; positional/forward 200,138,752 B; presence/forward 143,060,992 B. Median query 362.591, 25,434.407, 353.117, 1,895.014 us respectively. Forward source read 44.275 us vs marginal 27.761 us, descriptive. Predictor 69,065,255 B erases much of unmaterialized self-index saving. 342,136 exact readbacks, 3,840 native ranks across all three configurations, zero observed errors. All logical source bounds passed; finalized subset only.

All three R158 jobs passed on bf7dbf8d (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45884824561). Full AP positional 148,459,520 B vs presence 91,381,760 B vs frequency 101,048,320 B (31.93% reduction vs positional). Median unigram-only query 747.578 vs 42,767.501 vs 501.691 us; phrase-containing median 195.722 vs 18,106.271 vs 24,331.536 us. Frequency saves 31.93% but phrase tail is severe; no promotion. Across 3 configurations, 256,602 exact reads and 5,760 native rank comparisons pass. Warm prepared timings, finalized subset, no physical I/O claims.

### 4.35 Matched quotient snapshot and physical IO (R159, partial)

Small AP R159 job passed (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45890279028); full AP pending. All arms: 34,087,402 B snapshot/revision; 25,424,362 snapshot/quotient; 30,492,575 marginal/revision; 21,829,535 marginal/quotient. Matched quotient encoding reduction 14.14%; combined reduction 35.96%. Reopen-advised source read_bytes summed 4,362,240 vs 4,489,216 B (snapshot/revision vs marginal/quotient), rank 30,892,032 vs 24,514,560 B; ingestion write_bytes 1,529,303,040 vs 1,342,320,640 B. Warm source read_bytes all zero. 64 source, 32 rank samples and three batch measurements per condition, descriptive process accounting only. No advice errors, not guaranteed cold. 40,036 exact source checks, 1,024 rank checks and 256 verified receipt replays. Small cohort only.

### 4.36 Full matched I/O and real histories (R159–160)

Both R159 jobs passed on 0810bce0. Full AP snapshot/revision 245,412,623 B, snapshot/quotient 182,743,823 B, marginal/revision 219,925,031 B, marginal/quotient 157,256,231 B. Combined reduction 35.92%; feature-matched quotient encoding effect 13.95%. Reopen-advised rank process read_bytes 74,625,024 vs 58,961,920 B, source 4,308,992 vs 4,431,872 B, batch 74,969,088 vs 76,640,256 B; ingestion write_bytes 12,808,536,064 vs 10,874,417,152 B (snapshot/revision vs marginal/quotient). Median rank 25.028 vs 34.364 ms after advice; no latency superiority. Across nested cohorts 337,492 exact source checks, 2,048 rank checks, 512 receipt replays. Process-accounted IO, no guaranteed cold or device-sector measurements.

All four corrected R160 jobs passed on 2b81042f, https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45890757389. CPython 8,601,555 -> 4,975,688 B; BIPs 7,033,959 -> 4,611,175 B; Git 8,440,385 -> 5,242,971 B; K8s 2,912,939 -> 2,094,000 B (snapshot/revision vs marginal/quotient). 7,180 exact source checks, 5,120 native rank checks, 1,280 receipts, 7,757 Git-tree path checks. Quotient increases complete size on Git/BIPs/K8s vs marginal/revision, decreases slightly on CPython. All byte budgets and commitments pass. First-parent actual commit boundaries, not globally sorted time, no whole-commit atomicity, no deleted/new paths, previously studied technical corpora.

### 4.37 Exploratory proof dependency packing (R161; not core ACMSE claim)

All three R161 jobs passed on deb1494e (https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45892354341). Readable GRH individual 8,753,147 B, path 8,173,303 B; compact individual 3,240,841 B, path 2,617,071 B; Masullo individual 7,794,310 B, topological 7,466,268 B. All grouped layouts increase aggregate closure activation vs independent frames: e.g. 128KiB topological ratios 1.377,1.878,1.108 respectively; affinity32k 1.013,1.305,1.019. No dominance. Actual pinned NetworkX source and proof repositories fetched and used in CI. Syntactic local import approximation only, not verified theorem dependencies. Neither proof theorem nor proof rewriting implies a compression result. R162 will test bounded merge selection with actual frame costs and held-out roots.

### 4.38 Pre-publication audit: unseen histories, native packs and real ancestry (R206)

All numbers below were produced in one environment (Python 3.12.3, SQLite 3.45.1, Git 2.43.0) and
are in `experiments/round-206/`; `research/FINAL_RESULTS.json` re-derives every published figure
from the committed JSON. Two histories no earlier round had used were selected by the frozen
R132 rule: `django/django` documentation at `c896b3e5` (621 revisions, 159 documents, 20,301,109
raw bytes) and `pallets/flask` documentation at `49943b5a` (609 revisions, 38 documents, 7,117,786
raw bytes). Both are first-parent path-touch ancestries with Git blob identities; 2,703 and 608
Git-tree path checks agree with the ingested origins.

Complete archive bytes, four frozen configurations on the same schema, scorer and receipts:
snapshot/revision 11,779,776 and 5,070,188; snapshot/quotient 11,845,312 and 5,148,012;
marginal/revision 6,834,858 and 3,383,025; marginal/quotient 6,900,394 and 3,460,849. Marginal
coding therefore saves 41.98% and 33.28% of the complete archive, while quotient indexing costs
0.96% and 2.30%. The region split explains the limit: on Django the FTS index is 5,361,664 B, the
metadata 421,888 B and the compressed payload only 1,018,506 B. Each arm verified every retained
source byte-exactly (621 and 609 reconstructions), 320 native ranking comparisons and 80 receipt
replays, with zero observed score error and identical receipt commitment digests across arms.

The matched native control uses the frozen R134 harness on the R132 schema, so both sides of this
comparison share one schema: snapshots 12,746,752 and 6,045,696; bounded anchors 7,344,128 and
3,776,512; `git pack-objects` depth 1 6,624,082 and 3,184,306; depth 8 6,380,199 and 2,758,620;
depth 50 6,375,930 and 2,750,129. Git is 9.80% and 15.68% smaller at depth one and 13.18% and
27.18% smaller at depth fifty. The bounded policy instead bounds worst-case reconstruction:
maximum single-request logical decoded ratios are 2.1076 and 2.3223, against 2.8127 and 4.9020 at
depth one and 25.5357 and 23.2800 at depth fifty; mean ratios are 1.8739 and 1.8589 against
1.9897-5.5099 and 2.0728-6.2842. These are measured maxima on this evaluation, not the contract:
a request is admitted only if its logical decoded bytes are at most 2.5x and its activated
compressed frames at most 1.5x the requesting source, and both inequalities are asserted per
request. The pack comparison runs on the frozen R132 source schema, which carries no positional
index and no quotient encoding, so its percentages are never applied to integrated archive
totals; the two families are tabulated separately. This reproduces the R134 and R142 trade-off
on corpora neither round saw, and is the strongest external control this programme has
reproduced faithfully.

Historical evidence drift was measured on real commit ancestry rather than a synthetic ordinal
schedule. Query probes are selected deterministically from the first cutoff's own vocabulary and
are source-derived synthetic probes, not observed user queries; the evidence-span rule is the
frozen R138 rule. At cutoffs 159/379/488 in Django, 37/14/7 of 504/504/510 extractable cited
spans (7.34%/2.78%/1.37%), out of 507/507/513 cited occurrences, have no matching line in the
latest revision, and 19/16/9 historical top-ten documents fall out of the current top ten. At
cutoffs 38/199/426 in Flask the figures are 213/175/101 of 325/320/319 extractable spans
(65.54%/54.69%/31.66%) out of 328/325/325 cited occurrences, and 131/107/71 documents. The span
denominator and the citation denominator are different objects, and a revision whose bytes
changed is not a missing span: 396 of 507 Django citations changed bytes while 37 lost the line.
Ranking order changes for 27-48 of 64 Django queries and 41-45 of 48 Flask queries. A second,
independently rebuilt native index reproduced all 192 and 144 `(cutoff, query)` rankings exactly
(zero mismatches), and 36 receipts replayed through the marginal/quotient archive recovered 165 of
165 hit sources byte-exactly. Drift tracks edit pressure rather than corpus size: Flask's
documentation was rewritten wholesale, Django's mostly grew by adding files.

Costs on the new corpora: append median 2,647.0/2,029.2 us (p95 7,181.2/4,696.8), source
reconstruction median 66.4/61.0 us warm and 287.1/274.7 us after reopen with advisory cache
dropping, historical rank median 688.8/568.5 us warm and 2,174.8/2,154.0 us after reopen, process
peak RSS 180,448/51,208 KiB. Single execution per arm, one runner, warm cache: descriptive only,
and `read_bytes` are page-cache misses, not device traffic.

## 5 Limitations and remaining submission gates

The largest integrated evaluation uses 74,364 derived NewsEdits AP revisions from 12,841 articles; the 10,009-revision cohort is nested and not an independent corpus. Its global ingestion order is synthetic. CLARK-News uses released source-read timestamps and relation-derived questions, but only four URLs have multiple versions. Gold-token coverage is not semantic answer correctness, and latest-only coverage can improve despite ranking drift. Technical-document cohorts exclude deleted paths; additions after cohort selection, deletion/rename semantics, and commit-wide atomic ingestion are not evaluated. Query probes are lexical and no generated-answer, vector retrieval, or hallucination benefit is established.

The R137 receipt v1 commits to source digests, rank statistics and cutoff, but not separate origin records or the corpus manifest; it requires a trusted externally retained receipt digest. Changing an origin commit ID or timestamp without changing source bytes or ranking can leave the receipt unchanged. This is a known contract limitation identified by code inspection; R143 confirms this with two explicit negative controls. Atomic origin-row storage is not cryptographic provenance authentication. R137 process-death tests are not hardware power-loss or filesystem fault tests, and assume cooperating local writers and no compaction. R143 verifies concurrent process-death and Python-layer I/O injections, not VFS faults.

Git pack parity is established only for finalized readback on four technical corpora, not equivalent transactional updates; R142 extends finalized parity to NewsEdits, with 0.14% coalesced premium and 3.84% transactional premium relative to depth-one Git. WikECD was tested at two mostly-literal settings, not a full tuned frontier. R140 reproduces actual TimIR historical-scoring SQL and native Lucene statistics, not the full deployed service or cross-engine performance parity. R139 query-aware materialization fails heldout generalization. Timing is descriptive, not cold device I/O or statistically established speed superiority. R159 process-level IO and quotient snapshot controls passed; the R148 snapshot control already matches R147. R160 validates latest archive on real Git ancestry. These do not guarantee cold device I/O or actual news chronology. Independent human reproduction remains outstanding; the R206 reruns are automated re-executions on new data, not independent replication. R206 shows that content-quotient indexing costs bytes on documentation histories and that a native Git packfile is smaller than the bounded archive, so no storage or latency superiority is claimed. R206's query probes are source-derived, and its corpus coverage remains English technical documentation and news. See the [reviewer audit](acmse-reviewer-audit.md) for a reproduction handoff and restricted claims.

## 6 Conclusion

Explicit byte budgets address a failure mode that depth limits alone do not bound. The integrated archive preserves tested historical source bytes and active-snapshot ranks while reducing complete storage relative to matched transactional snapshots, including 28.6% on the full derived AP corpus. Native Git and TimIR remain strong external controls; the evidence supports a systems contribution under the declared contract, not a universally superior codec or novel historical-ranking primitive. Limited redundancy in CLARK-News and negative heldout materialization results identify meaningful boundaries. R144 strengthens the provenance commitment under an externally retained digest, at substantial verification overhead; v1 results retain their original limited contract.

## References (working)

[1] K. Berberich, S. Bedathur, T. Neumann, G. Weikum. A Time Machine for Text Search. SIGIR 2007. https://doi.org/10.1145/1277741.1277831

[2] M. Staudinger, F. Piroi, A. Rauber. Reproducible Hybrid Time-Travel Retrieval in Evolving Corpora. 2024 preprint. https://arxiv.org/abs/2411.04051

[3] M. Staudinger et al. TimIR: Time-Traveling Through IR History. https://repositum.tuwien.at/handle/20.500.12708/224602

[4] J. He, T. Suel. Optimizing Positional Index Structures for Versioned Document Collections. SIGIR 2012. https://doi.org/10.1145/2348283.2348319

[5] A. Verma, S. Setia, G. Demartini. Scalable Methods for Storing and Retrieving Wikipedia Revision Histories for Large-Scale Analysis. ACM Transactions on the Web 20(3):1-27, 2026. https://doi.org/10.1145/3787449

[6] S. Bhattacherjee et al. Principles of Dataset Versioning: Exploring the Recreation/Storage Tradeoff. https://pmc.ncbi.nlm.nih.gov/articles/PMC5526644/

[7] A. Guo et al. To Store or Not to Store: A Graph Theoretical Approach for Dataset Versioning. IPDPS 2024. https://arxiv.org/abs/2402.11741

[8] Git documentation. git-pack-objects. https://git-scm.com/docs/git-pack-objects

## Artifact evidence

- [R156 self-index](../rounds/round-156/report.md)

- [R155 compact fragments](../rounds/round-155/report.md)

- [R154 fragment index](../rounds/round-154/report.md)

- [R152 native token equivalence](../rounds/round-152/report.md)
- [R153 fair receipt timing](../rounds/round-153/report.md)

- [R151 joint archive](../rounds/round-151/report.md)

- [R149 marginal recipes](../rounds/round-149/report.md)
- [R150 content quotient](../rounds/round-150/report.md)

- [R148 final matched comparison](../rounds/round-148/report.md)

- [R147 integrated archive](../rounds/round-147/report.md)

- [R145 frame reuse](../rounds/round-145/report.md)
- [R146 batch verification](../rounds/round-146/report.md)

- [R144 provenance-bound receipt](../rounds/round-144/report.md)

- [R142 large-scale native Git](../rounds/round-142/report.md)
- [R143 adversarial archive](../rounds/round-143/report.md)

- [R141 CLARK-News](../rounds/round-141/report.md)

- [R140 TimIR component reproduction](../rounds/round-140/report.md)

- [R139 negative materialization ablation](../rounds/round-139/report.md)

- [R138 integrated news retrieval](../rounds/round-138/report.md)

- [R137 transactional packed storage](../rounds/round-137/report.md)

- [R136 NewsEdits scale](../rounds/round-136/report.md)

- [R135 packed layout and WikECD](../rounds/round-135/report.md)

- [R134 external Git pack comparison](../rounds/round-134/report.md)

- [R133 claim and novelty audit](../rounds/round-133/report.md)

- [R132 fresh histories and replication](../rounds/round-132/report.md)
- [R131 sensitivity and codec results](../rounds/round-131/report.md)
- [R130 matched-control results](../rounds/round-130/report.md)
- [R129 protocol and report](../rounds/round-129/report.md)
- [CPython manifest and measurements](../../experiments/round-129/results-cpython.json)
- [BIPs manifest and measurements](../../experiments/round-129/results-bips.json)
- [R129 original-code CI](https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/45491997407)
- [v0.1 development evidence index](manuscript-v0.1.md)
