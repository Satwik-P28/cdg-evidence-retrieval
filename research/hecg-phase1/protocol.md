# HECG phase 1: frozen development pilot (2026-12-04)
Objective: joint physical source compression, compact semantic addressing, routing and exact evidence reconstruction. This is development only, not a novelty claim or held-out confirmation. Preserve existing production code and prior negative results.

## Pilot contract
- Public HotpotQA distractor dev mirror pinned to revision 7e54db4656209750ff487f6fdf8e39a66dba136b, 61,065,698 bytes, SHA256 e3da074df24e8369009918aa5cdbdd254dadcde4c63f7569d36afd6f2268caa8 (same source as R54; exposed). Select 128 valid questions by fixed SHA256 question-ID order, no label tuning. Pool their contexts globally by title+exact joined text SHA256; use title+text identity for gold docs; report closed sampled pool, not open Wikipedia.
- Flat raw, flat independent zlib6, grouped dictionary zlib6, grouped dictionary + title-prefix routing. All share same exact BM25 corpus statistics and document feature records. Groups of up to 16 sorted normalized titles; cheap title ordering is a deterministic control, NOT a learned semantic key. Group union terms for routing, top 4/8 groups with fallback if insufficient candidates. Evaluate top 5/10 complete support-document recall (not sentence/answer quality).
- Each group dictionary built from member source prefixes (max 32768 bytes); dictionary stored once; independently decodable member frames. Deduplicate identical source identities consistently in all arms. Use SHA256 check on every reconstructed selected document; fail on corruption. Store dictionary, compressed chunks, offsets/IDs and index/descriptors in explicit serialized byte accounting; record actual serialized representation sizes, not RSS or production filesystem footprint. Shared physical index included for all arms.
- Measure repeated paired query wall times with rotated arm order, include routing and source reconstruction. No cold-device I/O or claimed model FLOPs. Report per-query values and descriptive timings, no significance or promotion on this development pilot.
- No training at this stage. Next: implement genuine semantic clustering and query-to-path supervision on distinct train data; compare dense/lexical and RAPTOR-like controls, random IDs, compressed flat strong baseline; measure token count, training/inference time, exact source bytes, complete sentence evidence, fixed reader EM/F1, grounding. Freeze confirmation on new source families before running. Do not tune on evaluation.
- Mandatory separate verifier: data integrity, exact bytes, route/coverage, cost accounting, paired clustered intervals, actual executed jobs. No self-merge. Stop if no oracle headroom. Add robust manifest and reproducibility gates; no private raw data uploads.

## Phase 2 amendment: hierarchical compressed source store (preregistered before measurement)
- Store contract: immutable SHA-256 evidence ids; independently compressed content-defined chunks; cross-chunk content-addressed deduplication; shared Zstandard dictionaries; optional reference-based delta metadata; bounded dictionary tree; random-access byte ranges; version-aware append; exact whole-source reconstruction; generation-bound SHA-256 receipts.
- Arms measured on every family: content-addressed raw; independent whole-document Zstandard 19; independent CDC Zstandard 19; grouped dictionary with lexical title-prefix groups; grouped dictionary with semantic k-means groups; CDC + semantic shared dictionaries + deltas; recursive dictionary tree. Strong baselines: one whole-corpus Zstandard 19 frame (not random access) and native SQLite FTS5 (random access).
- Primary storage endpoint: total serialized bytes (manifest, dictionaries, compressed payloads, receipts) on identical documents. Target: at least 30% reduction versus independent Zstandard 19. The 30% number is a research target, not a promised outcome.
- Secondary: build seconds; peak tracemalloc bytes; update amplification on a 40-document / 40-version micro-benchmark; compressed bytes and decompressed bytes for exact gold spans; maximum dictionary and decompression dependency depth; every-document reconstruction verification.
- Charge every dictionary, index, manifest, reference and receipt byte. Do not compress already-compressed binaries. Report negative or zero reductions rather than dropping them.

### Post-audit addendum (2026-12-04)
A development sweep found that 25 small group dictionaries cost more than they saved on the sampled corpora. A single corpus-wide 32 KiB shared dictionary (`global_semantic`) was added as an exploratory arm and is reported separately from the preregistered arms; the retrieval index is serialized and charged to every arm. This addendum was written before the final suite run and after the exploratory sweep; it is not a preregistered confirmation.

## Phase 3 amendment: identifiers
- Keep compact semantic identifiers separate from immutable evidence identifiers. Compare random 128-bit hashes, deterministic lexical paths, two-level k-means semantic paths, and learned product/residual-quantised codes appended to paths.
- Measure length with `tiktoken/cl100k_base` when available; otherwise label the measurement `utf8-proxy` and do not report it as tokenizer tokens.
- Routing metrics: neighbourhood purity versus chance, root silhouette, prefix ambiguity, identifier uniqueness. Stability: frozen codebook (old identifiers must not change) and full refit (churn is reported as a negative property). Product and residual VQ reconstruction MSE is reported.

## Phase 4 amendment: navigator
- Cheap models only: multinomial logistic regression, one-hidden-layer MLP, histogram gradient-boosted depth-2 trees, hierarchical root+child logistic classifiers, and a contrastive linear query-to-key projection trained with InfoNCE against leaf centroids.
- Labels come only from `fit` queries; `dev` queries are untouched. The document codebook is unsupervised and transductive over the corpus, which is declared, not query supervision.
- Measure wall training time, processed query tokens, an explicit FLOPs estimate from implemented arithmetic, inference microseconds per query, peak tracemalloc bytes, top-1/top-3 path accuracy against a majority-class baseline, gold-leaf recall@3, all-gold-leaf coverage@3, and routed BM25 recall@10 against flat BM25. Unseen dev leaves are reported.
- Do not introduce a larger transformer unless these cheap models show measurable headroom.

## Phase 5 and 8 amendment: adaptive retrieval
- Arms A-F: conventional raw RAG; independent compressed RAG; hierarchical compressed RAG with title-order term-union routing; hierarchical RAG with semantic centroid routing; hierarchical RAG with learned routing; full adaptive HECG with cost-aware evidence selection, shared physical costs, uncertainty fallback, temporal decay hook and dual byte/token budgets.
- Utility: weighted facility location over candidate evidence (monotone submodular). Neither additive nor shared-cost density greedy claims an approximation guarantee under simultaneous byte, token and optional item budgets. The policy is additionally compared with exhaustive optima on small instances.
- Identical BM25, top-10 evidence budget, gold labels and exact-span verification across arms. Latency is in-process warm-cache with rotated arm order and three repetitions; p50/p95/p99 are reported. Byte accounting includes unseen compressed chunk and dictionary payloads.
- Primary endpoints: complete gold-document recall@10; exact supporting-sentence/span recall and verified span reads; median/p95 latency; acquired bytes; decompressed bytes; evidence tokens. Paired source-cluster bootstrap (1,000 resamples, seed 20261204) reports median latency ratios and recall differences. Independent source-family evaluation is mandatory.
- Reader-model endpoints (answer EM/F1, unsupported-claim rate) are **not measured** because no reader is included. They are never inferred from retrieval metrics.
- Stop rule: if learned route recall is at or below flat BM25 recall, or oracle headroom is below 0.02, the family is marked unproductive and no larger router is trained on it.

## Data, versions and attribution
- HotpotQA distractor development mirror, revision `7e54db4656209750ff487f6fdf8e39a66dba136b`, SHA-256 `e3da074d...`, CC BY-SA 4.0.
- MuSiQue answerable development, revision `c8f4f8c9465fb69d31a8eae894c3fd509c4ca321`, SHA-256 `15fa6379...`, CC BY 4.0.
- BEIR SciFact archive, SHA-256 `536e1444...`, canonical BEIR distribution, CC BY 4.0.
- Repository git history at the run commit for temporal storage measurements only.
- Zstandard 0.25.0; SQLite FTS5 from the Python standard library; `tiktoken` cl100k_base when available. No raw data or model checkpoints are committed.
- Prior art acknowledged, not reimplemented at full scale here: RAPTOR (arXiv:2401.18059), DSI (arXiv:2202.06991), NCI, ColBERTv2 (arXiv:2112.01488), PLAID, PISA, BEAR, Zstandard dictionary compression, SQLite FTS5, BM25 and conventional compressed RAG. RAPTOR/DSI/NCI/ColBERTv2/PLAID/PISA/BEAR are not executed in this suite; no comparative claim about them is made.

## Gates and non-claims
- No self-approval, no frozen holdout reuse, no direct production-code edit, no paid compute, no unbounded cron.
- No semantic completeness guarantee. No claim that a green workflow confirms a hypothesis.
- Preserve all prior negative results and report every unfavorable measurement.
- Any confirmation run must use a separate frozen source family and a separately committed protocol.

## 2026-12-05 logical acquisition correction (development only)
The earlier single-knapsack bound is withdrawn: an 11-candidate dual-budget counterexample attains 0.1 of optimum. Framed logical acquisition is now a separate measurement contract: 16-byte framing plus canonical UTF-8 JSON metadata and payload for each unique chunk and transitive dictionary, and one generation-bound document record per selected document. The raw control charges framed source bytes. Delta-base retrieval is rejected by this experiment; its current retrieval layouts disable deltas. Policy and online logical union must agree for every adaptive request, and both byte/token caps are enforced. Actual decoder payload counters and offline gold-span verification are separate; offline gold-span time is excluded from online latency. These are modeled logical bytes, not measured device I/O or a deployed wire format. Earlier evidence is preserved as historical and not directly comparable to revised endpoints. This amendment is not a held-out confirmation.
