# HECG development results

Development-only run at `bf5a5ab21bd5`. No novelty, answer-quality or held-out confirmation claim. Reader model: none.

## Provenance

- Protocol SHA-256: `b71eac416c120ae83355ecc3b3f5c68c55aaef918e1fdf1e958ee3f313515c24`
- Python: `3.12.3 (main, Aug 31 2026, 10:18:26) [GCC 13.3.0]`
- zstandard: `0.25.0`, tiktoken: `0.14.0`
- Quick mode: `False`
- hotpotqa: 1986 documents, 200 queries (confirmation 0, dev 44, fit 156), revision `7e54db4656209750ff487f6fdf8e39a66dba136b`, SHA-256 `e3da074df24e8369...`, CC BY-SA 4.0
- musique: 2688 documents, 160 queries (confirmation 0, dev 36, fit 124), revision `c8f4f8c9465fb69d31a8eae894c3fd509c4ca321`, SHA-256 `15fa63794d18a94c...`, CC BY 4.0
- scifact: 5183 documents, 234 queries (confirmation 0, dev 58, fit 176), revision `beir-scifact-2021-04-20`, SHA-256 `536e14446a0ba56e...`, CC BY 4.0

## Storage (Phase 2)

| Family | Independent B + shared BM25 index | Best HECG arm + index | Reduction incl. index | Store-only reduction | Target 30% |
|---|---:|---|---:|---:|---|
| hotpotqa | 1271845 | global_semantic | 14.77% | 20.95% | False |
| musique | 1562974 | global_semantic | 14.26% | 20.19% | False |
| scifact | 5961348 | global_semantic | 19.64% | 26.27% | False |

Full F storage (hierarchical store + semantic address model + shared BM25):

| Family | F store | F address model | Shared index | F total | Reduction vs B+index |
|---|---:|---:|---:|---:|---:|
| hotpotqa | 855515 | 91109 | 375189 | 1321813 | -3.93% |
| musique | 1075566 | 115250 | 458732 | 1649548 | -5.54% |
| scifact | 4327788 | 200949 | 1504156 | 6032893 | -1.20% |

## Retrieval (Phases 5 and 8)

| Family | n | B recall@10 | F recall@10 | F mean recall delta vs B [95% CI] | B complete | F complete | F complete delta vs B [95% CI] |
|---|---:|---:|---:|---|---:|---:|---|
| hotpotqa | 44 | 0.830 | 0.693 | [-0.250, -0.045] | 0.705 | 0.545 | [-0.295, -0.045] |
| musique | 36 | 0.387 | 0.296 | [-0.157, -0.032] | 0.111 | 0.083 | [-0.083, +0.000] |
| scifact | 58 | 0.703 | 0.649 | [-0.120, -0.006] | 0.690 | 0.638 | [-0.121, +0.000] |

| Family | B p50 ms | F p50 ms | F latency change | B read bytes | F read bytes | F span-verify bytes | F policy bytes | F fallback |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| hotpotqa | 5.24 | 7.27 | -38.7% | 3875 | 2724 | 306 | 2694 | 0.77 |
| musique | 8.58 | 11.32 | -32.0% | 3894 | 2736 | 132 | 2690 | 0.75 |
| scifact | 19.21 | 24.39 | -27.0% | 7964 | 5819 | 419 | 5884 | 0.88 |

Read bytes are compressed chunks plus the 64-byte records, before the evaluation-only gold-span re-read. Warm policy bytes are the deduplicated chunk union the policy is charged; physical reads can re-read shared chunks.

F guardrails (warm policy bytes exclude resident dictionaries):

| Family | Median policy bytes | Max policy bytes | Byte budget | Max selected | Queries over budget | Cold dictionary bytes |
|---|---:|---:|---:|---:|---:|---:|
| hotpotqa | 2694 | 3381 | 14880 | 10 | 0 | 50038 |
| musique | 2690 | 3003 | 12495 | 10 | 0 | 51526 |
| scifact | 5884 | 6674 | 42780 | 10 | 0 | 80053 |

## Identifiers (Phase 3)

| Family | Documents | Unique paths | Paths/doc | Collision | Path tokens | Evidence id tokens | Reduction | Refit unchanged |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| hotpotqa | 1986 | 96 | 0.048 | 95.2% | 3.18 | 36.66 | 91.3% | 0.006152125279642058 |
| musique | 2688 | 96 | 0.036 | 96.4% | 3.14 | 36.58 | 91.4% | 0.010330578512396695 |
| scifact | 5183 | 96 | 0.019 | 98.1% | 3.17 | 36.63 | 91.3% | 0.007502679528403001 |

| Family | PQ tokens | PQ unique | RVQ tokens | RVQ unique | Neighbour consistency | Chance |
|---|---:|---:|---:|---:|---:|---:|
| hotpotqa | 6.18 | 1956 | 5.18 | 1164 | 0.275 | 0.085 |
| musique | 6.14 | 2603 | 5.14 | 1380 | 0.305 | 0.085 |
| scifact | 6.17 | 5026 | 5.17 | 2125 | 0.240 | 0.085 |

The path is a routing bucket, not a unique identifier: report paths per document and the collision rate, not only token length. Neighbour consistency compares neighbours produced by the same embedding, so it is self-consistency rather than ground-truth semantic purity.

## Navigator (Phase 4)

| Family | Model | Top-1 path | Gold leaf R@3 | Train s | Inference us | Tokens | FLOPs |
|---|---|---:|---:|---:|---:|---:|---:|
| hotpotqa | contrastive | 0.000 | 0.068 | 15.040 | 374.1 | 38115 | 2.7e+06 |
| hotpotqa | gbdt | 0.000 | 0.045 | 13.781 | 171.4 | 25410 | 2.59e+08 |
| hotpotqa | hierarchical | 0.023 | 0.045 | 10.920 | 65.9 | 101640 | 1.94e+08 |
| hotpotqa | logistic | 0.000 | 0.000 | 90.898 | 303.1 | 152460 | 2.59e+08 |
| hotpotqa | mlp | 0.000 | 0.000 | 63.665 | 262.2 | 127050 | 2.16e+08 |
| musique | contrastive | 0.083 | 0.222 | 11.543 | 375.5 | 34050 | 2.14e+06 |
| musique | gbdt | 0.028 | 0.222 | 10.887 | 169.1 | 22700 | 1.99e+08 |
| musique | hierarchical | 0.028 | 0.167 | 8.244 | 52.4 | 90800 | 1.54e+08 |
| musique | logistic | 0.083 | 0.194 | 67.707 | 301.2 | 136200 | 1.99e+08 |
| musique | mlp | 0.028 | 0.250 | 45.786 | 277.2 | 113500 | 1.68e+08 |
| scifact | contrastive | 0.086 | 0.121 | 16.446 | 372.5 | 35340 | 3.04e+06 |
| scifact | gbdt | 0.103 | 0.121 | 15.453 | 167.6 | 23560 | 2.92e+08 |
| scifact | hierarchical | 0.034 | 0.103 | 11.459 | 51.1 | 94240 | 2.19e+08 |
| scifact | logistic | 0.069 | 0.121 | 100.519 | 255.8 | 141360 | 2.92e+08 |
| scifact | mlp | 0.052 | 0.138 | 77.140 | 427.3 | 117800 | 2.43e+08 |

## Acceptance

- storage_reduction_30pct: `False`
- latency_improvement_20pct: `False`
- storage_target_by_family: `{'hotpotqa': False, 'musique': False, 'scifact': False}`
- latency_target_by_family: `{'hotpotqa': False, 'musique': False, 'scifact': False}`
- recall_noninferior: `False`
- three_dataset_families: `True`
- answer_quality: `not measured: no reader model`
- Exact reconstruction document checks (same docs across arms, so not unique): `68999`

Negative findings:
- hotpotqa/shared_semantic: 915076 bytes >= independent 896656 bytes (no storage gain)
- musique/shared_semantic: 1129504 bytes >= independent 1104242 bytes (no storage gain)
- scifact/shared_semantic: 4569688 bytes >= independent 4457192 bytes (no storage gain)
- hotpotqa/C_lexical_route: recall 0.614 < B 0.830
- hotpotqa/D_semantic_route: recall 0.273 < B 0.830
- hotpotqa/D_semantic_route: route recall 0.318 leaves little oracle headroom
- hotpotqa/E_learned_route: recall 0.136 < B 0.830
- hotpotqa/E_learned_route: route recall 0.148 leaves little oracle headroom
- hotpotqa/F_adaptive: recall 0.693 < B 0.830
- hotpotqa/F_adaptive: route recall 0.148 leaves little oracle headroom
- musique/C_lexical_route: recall 0.306 < B 0.387
- musique/C_lexical_route: route recall 0.356 leaves little oracle headroom
- musique/D_semantic_route: recall 0.137 < B 0.387
- musique/D_semantic_route: route recall 0.167 leaves little oracle headroom
- musique/E_learned_route: recall 0.106 < B 0.387
- musique/E_learned_route: route recall 0.169 leaves little oracle headroom
- musique/F_adaptive: recall 0.296 < B 0.387
- musique/F_adaptive: route recall 0.169 leaves little oracle headroom
- scifact/C_lexical_route: recall 0.476 < B 0.703
- scifact/C_lexical_route: route recall 0.476 leaves little oracle headroom
- scifact/D_semantic_route: recall 0.241 < B 0.703
- scifact/D_semantic_route: route recall 0.280 leaves little oracle headroom
- scifact/E_learned_route: recall 0.193 < B 0.703
- scifact/E_learned_route: route recall 0.244 leaves little oracle headroom
- scifact/F_adaptive: recall 0.649 < B 0.703
- scifact/F_adaptive: route recall 0.244 leaves little oracle headroom

Strongest next experiment: Cross-document reference encoding on near-duplicate clusters is the strongest storage next step: the measured best store-only reduction was 0.263 (with the shared index, 0.196) against independent Zstandard, below the 0.30 target; larger dictionaries and multi-dictionary grouping both failed to close the gap in development sweeps. Deterministic lexical prefix routing covered 0.482 of gold documents versus 0.187 for the semantic root router, so replace the unsupervised semantic roots with learned or lexical prefixes before adding model capacity.

## Audit findings (Phase 1)

- **AUD-1 (measurement)**: Pilot timings operate on in-memory index objects; serialized index decode is never timed. Status: `confirmed`.
- **AUD-2 (measurement)**: Metadata/index bytes dominate the tiny sampled pool and are not decomposed by the pilot. Status: `confirmed`.
- **AUD-3 (design)**: The fallback branch is vacuous for every observed configuration: four groups already exceed k=10 candidates. Status: `confirmed`.
- **AUD-4 (design)**: Route arms have exactly the same storage as the flat dictionary arm because the routing index is shared and charged once. Status: `confirmed`.
- **AUD-5 (measurement)**: Dictionary training uses the same documents that are compressed; no held-out document measures generalisation of the shared dictionary. Status: `confirmed`.
- **AUD-6 (correctness)**: Shared index stores per-document term counts and a derived IDF table separately; the IDF table is recomputable from counts and N, so the pilot pays redundant index bytes. Status: `confirmed`.
- **AUD-7 (measurement)**: Complete-recall counts use only repetition 0 while latency uses all repetitions; the two endpoints have different sample sizes. Status: `confirmed`.
- **AUD-8 (portability)**: The codec is zlib, not Zstandard, so it does not test the pinned shared-dictionary mechanism used by CDG compressed storage. Status: `confirmed`.
- **AUD-9 (robustness)**: Dictionary construction truncates concatenated member prefixes to the last 32768 bytes; on this corpus no group reaches the limit, so bias is not triggered here. Status: `not_triggered`.
- **AUD-10 (measurement)**: The pilot reports serialized bytes but not peak memory, index-build time, update amplification or random-access span precision. Status: `confirmed`.

## Not measured

- hotpotqa/answer_exact_match: no reader model; not measured
- hotpotqa/answer_f1: no reader model; not measured
- hotpotqa/unsupported_claim_rate: no reader model; not measured
- musique/answer_exact_match: no reader model; not measured
- musique/answer_f1: no reader model; not measured
- musique/unsupported_claim_rate: no reader model; not measured
- scifact/answer_exact_match: no reader model; not measured
- scifact/answer_f1: no reader model; not measured
- scifact/unsupported_claim_rate: no reader model; not measured

