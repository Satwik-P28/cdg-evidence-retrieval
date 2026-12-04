# HECG implementation notes (development branch)

This branch implements a measured, development-tier HECG prototype. It does not
claim a production result, a novelty claim, or answer quality: no reader model
is trained, so EM/F1 and unsupported-claim rate are reported as `not_measured`.

## What is reused

- `cdg.compressed_store.content_defined_chunks` for content-defined chunking.
- `cdg.tokenizer.token_texts` indirectly through the benchmark tokenizer helpers.
- `cdg.receipts.canonical_bytes` for canonical JSON hashing.
- The original `benchmarks/integrated/hecg_phase1.py` pilot is imported,
  executed and audited, never edited or deleted.

## What is new

| Module | Role |
|---|---|
| `cdg/hecg/store.py` | Hierarchical compressed source store: CDC/whole chunking, content-addressed chunks, Zstandard dictionaries (none/group/hierarchical), parent dictionaries, optional cross-version delta metadata, random byte ranges, append updates, exact reconstruction, generation-bound receipts. |
| `cdg/hecg/ids.py` | Immutable SHA-256 evidence ids; random and lexical ids; hashed TF-IDF embeddings; two-level k-means semantic paths; product and residual quantisers; `tiktoken/cl100k_base` length measurement with an explicit `utf8-proxy` fallback; purity and silhouette. |
| `cdg/hecg/navigator.py` | Logistic, MLP, histogram-GBDT, hierarchical root+child and contrastive query-to-key routers; deterministic training, wall time, tokens, FLOPs estimate, inference time and peak tracemalloc. |
| `cdg/hecg/policy.py` | Weighted facility-location evidence utility; density greedy under byte and token budgets; additive-cost `(1-1/e)/2` statement; shared-cost heuristic with no guarantee; uncertainty fallback; exhaustive optimum for small instances. |
| `cdg/hecg/datasets.py` | Pinned HotpotQA, MuSiQue and BEIR SciFact loaders; sentence spans; deterministic fit/dev splits; optional git-history family; offline cache with SHA-256 verification. |
| `benchmarks/integrated/hecg/` | Phase runners: `audit.py`, `compression.py`, `addressing.py`, `navigation.py`, `retrieval.py`, `run_suite.py`, `verify_receipts.py`. |
| `tests/test_hecg.py` | Contract tests: exact reconstruction, ranges, reload, receipts, corruption, delta, dedup, append, policy budget/bound, identifier determinism, quantiser shape, router determinism, span exactness. |

## Store contract

- A document is stored under its immutable SHA-256 evidence id and an
  application key/version. Byte-identical sources collapse to one record.
- Every chunk is compressed independently and identified by the SHA-256 of its
  raw bytes. Dictionary assignment is per leaf group; the tree is at most
  `max_dict_depth`.
- Delta metadata is selected only when it is smaller than the full canonical
  chunk-index list; whole-document reads remain random-access through the
  canonical list. Delta chains are bounded by `max_delta_depth`.
- `serialize()` writes a Zstandard-compressed manifest plus a pack of
  dictionaries and chunk payloads. Every byte is charged to
  `total_bytes`; `manifest_bytes`, `dictionary_bytes` and `chunk_bytes` are
  reported separately.
- `verify(deep=True)` reconstructs every document and checks the chunk hash,
  source hash, dictionary depth bound and dependency depth. Corrupted payloads
  and stale receipts raise.
- Dictionaries are trained on the corpus being compressed (transductive). This
  is declared, not treated as held-out generalisation. Colliding parent
  dictionary bytes are skipped rather than allowed to create a self-parent
  cycle.

## Measurement fixes relative to the pilot

The audit in `phase1_audit.json` records ten findings. The new suite addresses
them as follows:

1. Latency includes BM25, query embedding, routing, policy selection, document
   reconstruction and exact gold-span reads.
2. Bytes are decomposed into manifest, dictionaries, chunk payloads and the
   shared retrieval index; the index is serialized and charged once per arm.
3. The adaptive fallback is measured (`fallback_fraction`), not assumed.
4. C/D/E share one physical store; this is declared and the index is charged
   once, so no fake storage difference is claimed.
5. Dictionary training remains transductive; no compression-generalisation
   claim.
6. One BM25 index is charged; the store does not persist a duplicate IDF table.
7. Every arm reports `n_queries` and `n_latency_samples`.
8. Storage uses Zstandard 19 as required.
9. Chunks are not truncated for dictionary training.
10. Build time, peak memory, update amplification and span checks are recorded.

## Running

```bash
python -m unittest tests.test_hecg -v
python benchmarks/integrated/hecg_phase1.py --smoke
python benchmarks/integrated/hecg/run_suite.py --smoke
python benchmarks/integrated/hecg/run_suite.py --quick --output evidence/hecg
python benchmarks/integrated/hecg/verify_receipts.py --results evidence/hecg/results.json
```

The pinned datasets are cached under `$HECG_DATA_DIR` or `/tmp/hecg-cache`; no
raw data is committed. `tiktoken` downloads its BPE on first use; if it is
unavailable the identifier report explicitly says `utf8-proxy` instead of
calling characters tokens.

## Post-audit corrections (2026-12-04)

The first audit found that F's policy charged only leaf dictionaries while the
reader also walked parent dictionaries, that the paired recall interval used a
median and collapsed to zero on tied queries, and that the semantic address
model and router were not charged. The final code now:

- exposes `HierarchicalStore.acquisition_cost`, the single owner of dependency
  accounting, with warm query bytes (unseen chunks + record) and cold resident
  dictionary bytes reported separately;
- caps every policy selection at `top_k` and adds contract tests for the cap and
  the dictionary closure;
- replaces the median recall interval with a paired source-cluster bootstrap of
  the mean;
- charges the semantic codebook, id-to-path table and logistic router to D/E/F
  storage, and stops serializing the recomputable IDF table;
- reports full F storage separately from the best storage arm instead of
  presenting `global_semantic` as the full system.

## Known limitations

- No reader model: no answer quality, hallucination or end-to-end generation
  measurement.
- Storage target of 30% against independent Zstandard is a research target, not
  an established result; the measured development reduction is reported in
  `results.md`.
- The semantic codebook is transductive and refitting changes most identifiers;
  only a frozen codebook gives stable ids.
- Leaf-level routing with few labelled queries is weak; the retrieval arms use
  coarse root-prefix routing, and the fallback is explicitly charged.
- RAPTOR, DSI, NCI, ColBERTv2, PLAID, PISA and BEAR are discussed as prior art
  but not executed; no comparative claim about them is made.
- Latency is in-process warm-cache, not cold-device I/O, and excludes the
  one-time dictionary load; cold dictionary bytes are reported separately.
- Full F storage is larger than the B+index baseline once the address model is
  charged; the best storage arm is not the full adaptive system.
