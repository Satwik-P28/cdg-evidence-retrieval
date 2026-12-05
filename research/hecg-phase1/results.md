> **Historical development evidence:** The later 2026-12-05 correction withdraws the dual-budget approximation guarantee and changes the acquisition and online latency accounting contract. This report retains the original observations for provenance, not as current logical-budget or physical-I/O evidence. See the protocol amendment and new CI receipts.

# HECG phases 2–5: development results

This is a development run on pinned public data, not a held-out confirmation. It has no
reader, so answer quality is **not measured**; this is a retrieval-only result. A and B are
flat BM25 packs (uncompressed and independently Zstandard-compressed), not full RAG systems
with a reader. The raw artifacts are in `evidence/hecg/`; `evidence/hecg/RESULTS.md` is
machine-generated from `evidence/hecg/results.json`. This page is the reviewable summary.

## Receipt

| Item | Value |
|---|---|
| Reviewed tree | `research/hecg-phase2-20261204` (final head recorded in PR #128) |
| Measurement code | `bf5a5ab`; later commits only change report labels, evidence wording and base merges, not the measured numerical artifacts |
| Command | `.venv/bin/python benchmarks/integrated/hecg/run_suite.py --output evidence/hecg` |
| Wall time | 877.6 s |
| Host | Linux x86_64, Python 3.12.3, zstandard 0.25.0, tiktoken 0.14.0 |
| Protocol SHA-256 | `b71eac416c120ae83355eccb3b3f5c68c55aaef918e1fdf1e958ee3f313515c24` |
| Unit tests | 18/18 pass (`.venv/bin/python -m unittest tests.test_hecg`) |
| Integrity gate | pass (`.venv/bin/python benchmarks/integrated/hecg/verify_receipts.py --results evidence/hecg/results.json`) |
| Digest check | pass (`(cd evidence/hecg && sha256sum -c SHA256SUMS)`) |
| CI | run `47442543739` passed for `a74931b`; run `47445777157` passed for `a245a47`; the final-head run is recorded in PR #128 |

The earlier `SHA256SUMS` instruction omitted the `cd`; the file contains bare filenames and
must be checked from `evidence/hecg/`. The HECG measurement files are unchanged by the
later report-only accounting labels and the phase 1 review merge.

| Family | Documents | Queries (fit/dev) | Pinned revision | Raw SHA-256 prefix | Licence |
|---|---:|---:|---|---|---|
| HotpotQA distractor dev | 1,986 | 200 (156/44) | `7e54db46…` | `e3da074d…` | CC BY-SA 4.0 |
| MuSiQue answerable dev | 2,688 | 160 (124/36) | `c8f4f8c9…` | `15fa6379…` | CC BY 4.0 |
| SciFact (BEIR) | 5,183 | 234 (176/58) | `beir-scifact-2021-04-20` | `536e1444…` | CC BY 4.0 |

Queries were split deterministically into codebook-fit and development partitions before
any model fit. The codebook-fit partition is disjoint from every retrieval and routing
measurement. The `n` in every retrieval and navigation table is the development count
(44/36/58); the intervals are over 36–58 source clusters, not 160–234 independent queries.
Dictionary training is **transductive** over the store being compressed and is declared as
such; it is not a held-out generalisation result.

## Targets (preregistered in `protocol.md`)

| Target | Result |
|---|---|
| ≥30% storage reduction vs strong compressed baseline | **Not met in any family.** Best store-only 20.19–26.27%; with the shared index 14.26–19.64%. Full F is 1.2–5.5% **larger** than B+index once its address model is charged. |
| ≥20% latency improvement | **Not met in any family.** F is 27.0–38.7% slower than B after charging its shared BM25 search and policy. |
| Complete-evidence recall noninferior or better | **Not met.** F complete recall is 0.545/0.083/0.638 vs B 0.705/0.111/0.690. Mean-recall intervals are entirely below zero: HotpotQA [−0.250, −0.045], MuSiQue [−0.157, −0.032], SciFact [−0.120, −0.006]. The complete-recall intervals are [−0.295, −0.045], [−0.083, 0.000] and [−0.121, 0.000]: only HotpotQA excludes a −0.02 margin; MuSiQue and SciFact include zero, so their noninferiority is not established at n = 36/58. |
| Exact reconstruction | **Met** for every built store; 68,999 document-arm checks, each decode-equal (the same documents recur across arms, so this is not a unique-document count). |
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
shared index together are **larger** than B+index. F is built from its own semantic codebook,
so its store can differ slightly from the Phase 2 `hierarchical_semantic` arm:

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

C uses a separate lexical-routing store and recomputes title/term groups from source, so its
routing index is **not charged**; C is a diagnostic routing arm and its recall should not be
read as a storage-controlled win. D/E/F pay the semantic address model and router shown above.

## Retrieval (Phases 5 and 8)

Development queries, BM25 reader-free relevance, fixed k = 10, byte budget 3× the median
flat evidence size, token budget top-k × mean evidence tokens. Latency is wall-clock per
query and includes query encoding, routing, selection and evidence materialisation on a warm
process. Read bytes are compressed chunks plus one 64-byte record per selected document,
before the evaluation-only gold-span re-read; the span column is that separate verification
cost. Physical reads can re-read a shared chunk while the policy charges the deduplicated
chunk union. Cold resident dictionaries are reported separately. Paired intervals are
source-cluster bootstraps over mean recall and complete recall separately.

| Family | n | B recall@10 | F recall@10 | F mean Δ vs B [95% CI] | B complete | F complete | F complete Δ vs B [95% CI] |
|---|---:|---:|---:|---|---:|---:|---|
| HotpotQA | 44 | 0.830 | 0.693 | [−0.250, −0.045] | 0.705 | 0.545 | [−0.295, −0.045] |
| MuSiQue | 36 | 0.387 | 0.296 | [−0.157, −0.032] | 0.111 | 0.083 | [−0.083, 0.000] |
| SciFact | 58 (57 clusters) | 0.703 | 0.649 | [−0.120, −0.006] | 0.690 | 0.638 | [−0.121, 0.000] |

| Family | B p50 ms | F p50 ms | F latency change | B total bytes (read+span) | F total bytes (read+span) | F span-verify bytes | F policy bytes | F fallback |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| HotpotQA | 5.24 | 7.27 | −38.7% | 4,378 | 3,031 | 307 | 2,695 | 0.77 |
| MuSiQue | 8.58 | 11.32 | −32.0% | 4,199 | 2,868 | 132 | 2,690 | 0.75 |
| SciFact | 19.21 | 24.39 | −27.0% | 8,592 | 6,238 | 419 | 5,885 | 0.88 |

F charges the shared flat BM25 search because its fallback uses that pool. Its **total**
evidence bytes are smaller than B (2.9–6.2 KB vs 4.2–8.6 KB), but that total includes the
evaluation-only span re-read; this artifact does not contain per-query rows, so it cannot
backfill an exact median read excluding span. The current code records `median_read_bytes`
for future runs, and the policy charge already separates the deduplicated warm union. F is
27.0–38.7% slower because routing, policy selection and fallback search dominate; its cold
resident dictionaries are 50–80 KB and are charged to store size, not to every query. The
policy budget is respected: median policy bytes are 2.7/2.7/5.9 KB and maxima
3.4/3.0/6.7 KB against budgets 14.9/12.5/42.8 KB; `queries_over_budget` is 0 and
`max_selected` is 10 in every family. The maximum total evidence read with span verification
is 3.9/3.5/9.0 KB, so policy bytes, physical reads and span verification are not
interchangeable.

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

Token counts use the actual `cl100k_base` tokenizer, not whitespace. The three-token path is
**not a unique identifier**: it has only 96 possible buckets (12 roots × 8 children) on every
corpus. It is a compact routing label whose collision rate is 95.2–98.1%; the 91% token
reduction is real only in that locator sense.

| Family | Documents | Unique paths | Paths/doc | Collision | Path tokens | Evidence SHA-256 tokens | Reduction | Refit unchanged |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| HotpotQA | 1,986 | 96 | 0.048 | 95.2% | 3.18 | 36.66 | 91.3% | 0.006 |
| MuSiQue | 2,688 | 96 | 0.036 | 96.4% | 3.14 | 36.58 | 91.4% | 0.010 |
| SciFact | 5,183 | 96 | 0.019 | 98.1% | 3.17 | 36.63 | 91.3% | 0.008 |

| Family | PQ tokens | PQ unique | RVQ tokens | RVQ unique | Neighbour consistency | Chance |
|---|---:|---:|---:|---:|---:|---:|
| HotpotQA | 6.18 | 1,956 | 5.18 | 1,164 | 0.275 | 0.085 |
| MuSiQue | 6.14 | 2,603 | 5.14 | 1,380 | 0.305 | 0.085 |
| SciFact | 6.17 | 5,026 | 5.17 | 2,125 | 0.240 | 0.085 |

PQ/RVQ token counts include the path and are lossy; uniqueness is measured over documents,
not over arbitrary future queries. “Neighbour consistency” is self-consistency of the same
hashed TF-IDF embedding (the fraction of neighbours sharing a root), not ground-truth
semantic purity. Only 0.6–1.0% of documents keep their path after a full codebook refit, so
the compact address is a locator, never an identity. The immutable SHA-256 evidence id
remains the source identity.

## Navigation (Phase 4)

Queries fit on 156/124/176 examples and are evaluated on 44/36/58. Inference is single-query
CPU.

| Family | Model | Top-1 path | Gold leaf R@3 | Train s | Infer µs | Tokens | FLOPs | Peak MB | Fallback |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| HotpotQA | logistic | 0.000 | 0.000 | 90.9 | 303 | 152,460 | 2.59e8 | 0.2 | 0.86 |
| HotpotQA | MLP | 0.000 | 0.000 | 63.7 | 262 | 127,050 | 2.16e8 | 0.3 | 0.34 |
| HotpotQA | GBDT | 0.000 | 0.045 | 13.8 | 171 | 25,410 | 2.59e8 | 0.7 | 0.93 |
| HotpotQA | contrastive | 0.000 | 0.068 | 15.0 | 374 | 38,115 | 2.7e6 | 0.2 | 0.00 |
| MuSiQue | logistic | 0.083 | 0.194 | 67.7 | 301 | 136,200 | 1.99e8 | 0.2 | 0.69 |
| MuSiQue | MLP | 0.028 | 0.250 | 45.8 | 277 | 113,500 | 1.68e8 | 0.2 | 0.31 |
| MuSiQue | GBDT | 0.028 | 0.222 | 10.9 | 169 | 22,700 | 1.99e8 | 0.6 | 0.92 |
| MuSiQue | contrastive | 0.083 | 0.222 | 11.5 | 376 | 34,050 | 2.1e6 | 0.2 | 0.00 |
| SciFact | logistic | 0.069 | 0.121 | 100.5 | 256 | 141,360 | 2.92e8 | 0.3 | 0.67 |
| SciFact | MLP | 0.052 | 0.138 | 77.1 | 427 | 117,800 | 2.43e8 | 0.3 | 0.24 |
| SciFact | GBDT | 0.103 | 0.121 | 15.5 | 168 | 23,560 | 2.92e8 | 0.7 | 0.84 |
| SciFact | contrastive | 0.086 | 0.121 | 16.4 | 373 | 35,340 | 3.0e6 | 0.2 | 0.00 |

The majority-path baseline already gets 0.045/0.056/0.034 top-1, so most learned models are at
or near a trivial baseline. GBDT is 5–7× faster to train than logistic and 1.5–2.5× faster to
infer than the MLP on this run, but none of the routers is accurate enough to replace flat search.

## Audit findings

`evidence/hecg/phase1_audit.json` reproduces ten pilot findings. The measured fixes are:
serialized index bytes are charged (AUD-1/2/6), complete recall and latency use the same
repetitions (AUD-7), Zstandard replaces zlib (AUD-8), the fallback is exercised on 75–88% of
F queries (AUD-3), D/E/F pay their semantic address-model share while C's recomputed lexical
route index is uncharged and diagnostic (AUD-4), dictionary generalisation is declared
transductive (AUD-5), update amplification and random-access spans are recorded (AUD-10),
and truncation remains non-triggered (AUD-9). The post-audit passes also removed the
duplicate IDF table, charged the semantic address model and router, separated cold dictionary
bytes from warm query bytes, included the per-document record in read bytes, separated
evaluation-only span verification, capped F at top-k, exposed per-query maxima and
over-budget counts, required every family for aggregate targets, and replaced the degenerate
median recall interval with a paired cluster bootstrap of the mean. C uses its own lexical
store; D/E/F share the semantic store, so the accounting sentence is about the charged
index, not a single physical store for all four arms.

## Negative findings

1. Content-defined chunking is 8.5–19.8% **worse** than document-level independent Zstandard
   at this granularity: chunk table and per-chunk frame costs exceed boundary-shift savings.
2. More dictionaries lose: 25 small group dictionaries cost more than one corpus dictionary.
3. Semantic paths save 91% of tokens but are a 96-bucket locator, not an identity: 95–98%
   of documents collide, only 0.6–1.0% survive a full refit, and neighbour consistency is
   self-consistency rather than semantic ground truth.
4. Learned query-to-path routing does not beat a deterministic lexical baseline; root coverage
   is near or only modestly above chance (0.167) and routed document recall is worse still.
5. Adaptive F is 27.0–38.7% slower than flat B; its mean-recall interval excludes zero in all
   three families, its complete-recall interval includes zero in MuSiQue and SciFact, and
   full F storage is 1.2–5.5% larger once the address model is charged. It does keep
   physical read bytes below B and respects its own byte, token and item budgets.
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
improving the address space should come before adding model capacity. After that, one strong
external baseline (RAPTOR or ColBERTv2/PLAID) and one fixed reader are required before any
comparative or answer-quality claim.
