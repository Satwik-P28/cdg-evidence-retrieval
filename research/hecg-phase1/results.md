# HECG phases 2–5: development results

This is a development run on pinned public data, not a held-out confirmation. It has no
reader, so answer quality is **not measured**. The raw artifacts are in
`evidence/hecg/`; `evidence/hecg/RESULTS.md` is machine-generated from
`evidence/hecg/results.json`. This page is the reviewable summary.

## Receipt

| Item | Value |
|---|---|
| Code | `2b986b7` (`research/hecg-phase2-20261204`, merge of `3dfa5b8`) |
| Command | `.venv/bin/python benchmarks/integrated/hecg/run_suite.py --output evidence/hecg` |
| Wall time | 851.3 s |
| Host | Linux x86_64, Python 3.12.3, zstandard 0.25.0, tiktoken 0.14.0 |
| Protocol SHA-256 | `b71eac416c120ae83355eccb3b3f5c68c55aaef918e1fdf1e958ee3f313515c24` |
| Unit tests | 18/18 pass (`.venv/bin/python -m unittest tests.test_hecg`) |
| Integrity gate | pass (`.venv/bin/python benchmarks/integrated/hecg/verify_receipts.py --results evidence/hecg/results.json`) |

| Family | Documents | Queries | Pinned revision | Raw SHA-256 prefix | Licence |
|---|---:|---:|---|---|---|
| HotpotQA distractor dev | 1,986 | 200 | `7e54db46…` | `e3da074d…` | CC BY-SA 4.0 |
| MuSiQue answerable dev | 2,688 | 160 | `c8f4f8c9…` | `15fa6379…` | CC BY 4.0 |
| SciFact (BEIR) | 5,183 | 234 | `beir-scifact-2021-04-20` | `536e1444…` | CC BY 4.0 |

Queries were split deterministically into codebook-fit and development partitions before
any model fit. The codebook-fit partition is disjoint from every retrieval and routing
measurement. Dictionary training is **transductive** over the store being compressed and is
declared as such; it is not a held-out generalisation result.

## Targets (preregistered in `protocol.md`)

| Target | Result |
|---|---|
| ≥30% storage reduction vs strong compressed baseline | **Not met.** Best store-only 20.19–26.27%; with the shared index 14.26–19.64%. Full F is 1.2–5.5% **larger** than B+index once its address model is charged. |
| ≥20% latency improvement | **Not met.** F is 23.8–40.4% slower than B after charging its shared BM25 search and policy. |
| Complete-evidence recall noninferior or better | **Not met.** F 0.545/0.083/0.638 vs B 0.705/0.111/0.690; paired 95% intervals exclude noninferiority. |
| Exact reconstruction | **Met** for every built store (every document decode-equal). |
| No material answer degradation | **Not measured** (no reader); this run is retrieval-only. |
| Reduced compute where demonstrated | **Not demonstrated**; one-time build cost is reported separately. |
| ≥3 independent dataset families | **Met** (three). |

## Storage (Phase 2)

Every arm is charged its manifest, dictionary pack, metadata, references, chunk payload and
its share of the single BM25 index. The IDF table is recomputed from counts and is not
serialized. `zstd_archive` and `sqlite_fts5` are non-random-access reference points, not the
primary baseline.

| Family | Independent Zstd (store) | Independent + shared BM25 | Best HECG arm | Reduction vs independent (store) | Reduction incl. index | Monolithic archive |
|---|---:|---:|---|---:|---:|---:|
| HotpotQA | 896,656 | 1,271,845 | `global_semantic` | 20.95% | 14.77% | 426,151 |
| MuSiQue | 1,104,242 | 1,562,974 | `global_semantic` | 20.19% | 14.26% | 512,087 |
| SciFact | 4,457,192 | 5,961,348 | `global_semantic` | 26.27% | 19.64% | 2,090,010 |

The monolithic archive is smaller, as expected: a single stream has no random-access index,
metadata or per-chunk frames. Against the strong random-access baseline, one shared 32 KiB
dictionary per corpus beats grouped dictionaries but misses 30%.

Full F is not the best storage arm. Its hierarchical store, semantic codebook/router and
shared index together are **larger** than B+index:

| Family | F store | F address model | Shared index | F total | Reduction vs B+index |
|---|---:|---:|---:|---:|---:|
| HotpotQA | 855,515 | 91,109 | 375,189 | 1,321,813 | −3.93% |
| MuSiQue | 1,075,566 | 115,250 | 458,732 | 1,649,548 | −5.54% |
| SciFact | 4,327,788 | 200,949 | 1,504,156 | 6,032,893 | −1.20% |

Other measured arms (store-only reduction vs independent):

| Family | CDC | Grouped lexical | Grouped semantic | Shared dictionary | Hierarchical |
|---|---:|---:|---:|---:|---:|
| HotpotQA | −9.00% | 3.00% | 5.87% | −2.05% | 4.98% |
| MuSiQue | −8.51% | 3.28% | 5.14% | −2.29% | 3.15% |
| SciFact | −19.81% | 2.71% | 12.56% | −2.52% | 2.62% |

Content-defined chunking, multiple dictionaries and recursive grouping all lose to one
well-trained shared dictionary on these corpora. Larger dictionaries were tried during
development and did not close the gap either; the recorded 32 KiB arm is the best measured
configuration in this artifact.

## Retrieval (Phases 5 and 8)

Development queries, BM25 reader-free relevance, fixed k = 10, byte budget 3× the median
flat evidence size, token budget top-k × mean evidence tokens. Latency is wall-clock per
query and includes query encoding, routing, selection and evidence materialisation on a warm
process. The paired interval is a source-cluster bootstrap of the mean recall difference.

| Family | Arm | Recall@10 | Complete recall | p50 ms | p95 ms | Median warm bytes | Median tokens | Route recall | Fallback |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| HotpotQA | B flat | 0.830 | 0.705 | 5.45 | 8.11 | 3,738 | 828 | 1.000 | 0.00 |
| HotpotQA | C lexical | 0.614 | 0.341 | 1.42 | 1.76 | 2,966 | 1,012 | 0.614 | 0.00 |
| HotpotQA | E learned | 0.136 | 0.023 | 0.93 | 1.22 | 2,838 | 1,016 | 0.148 | 0.00 |
| HotpotQA | F adaptive | 0.693 | 0.545 | 7.65 | 13.55 | 2,391 | 846 | 0.148 | 0.77 |
| MuSiQue | B flat | 0.387 | 0.111 | 8.62 | 12.15 | 3,559 | 911 | 1.000 | 0.00 |
| MuSiQue | C lexical | 0.306 | 0.056 | 2.15 | 2.50 | 2,958 | 1,044 | 0.356 | 0.00 |
| MuSiQue | E learned | 0.106 | 0.000 | 1.36 | 2.20 | 2,586 | 893 | 0.169 | 0.00 |
| MuSiQue | F adaptive | 0.296 | 0.083 | 11.66 | 15.56 | 2,228 | 784 | 0.169 | 0.75 |
| SciFact | B flat | 0.703 | 0.690 | 17.28 | 29.02 | 7,952 | 2,330 | 1.000 | 0.00 |
| SciFact | C lexical | 0.476 | 0.466 | 3.65 | 4.92 | 6,335 | 2,436 | 0.476 | 0.00 |
| SciFact | E learned | 0.193 | 0.172 | 2.25 | 4.40 | 5,783 | 2,248 | 0.244 | 0.00 |
| SciFact | F adaptive | 0.649 | 0.638 | 21.39 | 34.83 | 5,600 | 2,151 | 0.244 | 0.88 |

F charges the shared flat BM25 search because its fallback uses that pool. Its warm evidence
is **smaller** than B (2.2–5.6 KB vs 3.6–8.0 KB), but it is 23.8–40.4% slower because routing,
policy selection and fallback search dominate; its cold resident dictionaries are 50–80 KB
and are charged to the store, not to every query. The policy budget is respected: median
policy bytes are 2.7/2.7/5.9 KB against budgets 14.9/12.5/42.8 KB, and F selects at most 10
documents.

Routing diagnostics show where the loss is:

| Family | Root top-2 coverage | C doc recall | E doc recall | F fallback |
|---|---:|---:|---:|---:|
| HotpotQA | 0.159 | 0.614 | 0.136 | 0.77 |
| MuSiQue | 0.278 | 0.306 | 0.106 | 0.75 |
| SciFact | 0.224 | 0.476 | 0.193 | 0.88 |

C uses deterministic title/term prefixes and covers 0.61/0.31/0.48 of gold documents, while
the unsupervised semantic roots cover 0.16/0.28/0.22. A root prediction therefore does not
imply document recall, and the learned leaf router generalises poorly with 124–176 training
queries. F falls back on 75–88% of queries rather than trust a wrong route.

## Identifiers (Phase 3)

| Family | Semantic path tokens | Evidence SHA-256 tokens | Reduction | PQ tokens | RVQ tokens | Purity | Chance | Refit unchanged |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| HotpotQA | 3.18 | 36.66 | 91.3% | 6.18 | 5.18 | 0.275 | 0.085 | 0.006 |
| MuSiQue | 3.14 | 36.58 | 91.4% | 6.14 | 5.14 | 0.305 | 0.085 | 0.010 |
| SciFact | 3.17 | 36.63 | 91.3% | 6.17 | 5.17 | 0.240 | 0.085 | 0.008 |

Token counts use the actual `cl100k_base` tokenizer, not whitespace. The 91% saving is real,
but the semantic path is a **lossy locator**, not an identity: only 0.6–1.0% of documents keep
their path after a full codebook refit. PQ/RVQ add 2–3 tokens and remain lossy. This is the
central tension: compact addresses are cheap to route over but cannot replace immutable
evidence IDs.

## Navigation (Phase 4)

Queries fit on 124–176 examples, evaluated on 36–58. Inference is single-query CPU.

| Family | Model | Top-1 path | Gold leaf R@3 | Train s | Infer µs | Tokens | FLOPs | Peak MB | Fallback |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| HotpotQA | logistic | 0.000 | 0.000 | 87.3 | 294 | 152,460 | 2.59e8 | 0.2 | 0.86 |
| HotpotQA | MLP | 0.000 | 0.000 | 63.0 | 284 | 127,050 | 2.16e8 | 0.3 | 0.34 |
| HotpotQA | GBDT | 0.000 | 0.045 | 14.6 | 176 | 25,410 | 2.59e8 | 0.7 | 0.93 |
| HotpotQA | contrastive | 0.000 | 0.068 | 14.3 | 377 | 38,115 | 2.7e6 | 0.2 | 0.00 |
| MuSiQue | logistic | 0.083 | 0.194 | 66.2 | 238 | 136,200 | 1.99e8 | 0.2 | 0.69 |
| MuSiQue | MLP | 0.028 | 0.250 | 44.4 | 256 | 113,500 | 1.68e8 | 0.2 | 0.31 |
| MuSiQue | GBDT | 0.028 | 0.222 | 10.8 | 142 | 22,700 | 1.99e8 | 0.6 | 0.92 |
| MuSiQue | contrastive | 0.083 | 0.222 | 11.1 | 373 | 34,050 | 2.1e6 | 0.2 | 0.00 |
| SciFact | logistic | 0.069 | 0.121 | 101.1 | 273 | 141,360 | 2.92e8 | 0.3 | 0.67 |
| SciFact | MLP | 0.052 | 0.138 | 76.7 | 296 | 117,800 | 2.43e8 | 0.3 | 0.24 |
| SciFact | GBDT | 0.103 | 0.121 | 16.0 | 153 | 23,560 | 2.92e8 | 0.7 | 0.84 |
| SciFact | contrastive | 0.086 | 0.121 | 15.3 | 378 | 35,340 | 3.0e6 | 0.2 | 0.00 |

The majority-path baseline already gets 0.045/0.056/0.034 top-1, so most learned models are at
or near a trivial baseline. GBDT is 5–7× faster to train and 1.6–1.8× faster to infer than the
MLP, but none of the routers is accurate enough to replace flat search.

## Audit findings

`evidence/hecg/phase1_audit.json` reproduces ten pilot findings. The measured fixes are:
serialized index bytes are charged (AUD-1/2/6), complete recall and latency use the same
repetitions (AUD-7), Zstandard replaces zlib (AUD-8), the fallback is exercised on 75–88% of
F queries (AUD-3), route arms pay their index share (AUD-4), dictionary generalisation is
declared transductive (AUD-5), update amplification and random-access spans are recorded
(AUD-10), and truncation remains non-triggered (AUD-9). The post-audit pass also removed the
duplicate IDF table, charged the semantic address model and router, separated cold dictionary
bytes from warm query bytes, capped F at top-k, and replaced the degenerate median recall
interval with a paired cluster bootstrap of the mean.

## Negative findings

1. Content-defined chunking is 8.5–19.8% **worse** than document-level independent Zstandard
   at this granularity: chunk table and per-chunk frame costs exceed boundary-shift savings.
2. More dictionaries lose: 25 small group dictionaries cost more than one corpus dictionary.
3. Semantic paths save 91% of tokens but churn on refit and are weak locators (purity ~3×
   chance, not identity). Only 0.6–1.0% survive a full refit.
4. Learned query-to-path routing does not beat a deterministic lexical baseline; root coverage
   is near or only modestly above chance (0.167) and routed document recall is worse still.
5. Adaptive F is 23.8–40.4% slower than flat B, its paired recall interval excludes
   noninferiority, and full F storage is 1.2–5.5% larger once the address model is charged.
   It does keep warm evidence bytes below B and respects its own byte and token budgets.
6. The 30% storage and 20% latency targets are not met. The monolithic archive remains smaller
   than any random-access store.

## Not run

RAPTOR, DSI, NCI, ColBERTv2, PLAID, PISA, BEAR and conventional compressed-RAG baselines;
QASPER, RAGTruth, KILT, Wikipedia and Git-history corpora; reader-based answer EM/F1 and
unsupported-claim rate; held-out confirmation; multi-node distributed build. These are
required before any generalisation claim and are the next experiments, not results.

## Strongest next experiment

Cross-document reference encoding on near-duplicate clusters, combined with deterministic
lexical prefixes instead of unsupervised semantic roots. Store-only reduction is 20.19–26.27%
and the shared dictionary cannot reach 30%; the largest measured win available is to encode
one document and express its near-duplicates as bounded deltas while keeping exact
reconstruction. On the routing side, C (lexical) already doubles E's document recall, so
improving the address space should come before adding model capacity.
