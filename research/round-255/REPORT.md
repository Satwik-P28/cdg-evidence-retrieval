# R255–R259 research checkpoint: exact coordinate transport and boundary indexes

## Status and provenance
R255 protocol committed before measurement at b3a40e6, probe at b56a205, three raw batches at 1260e69, 1efdbc9 and 312f1b9. Thirty pinned revisions, five file histories, GitHub connector text re-encoded as UTF-8. The probe checks exact reconstruction, exact transported postings, and three phrase-query paths. R255 uses varints and no entropy codec. It is not a feature-matched CDG archive benchmark: no full temporal ranking, native tokenizer, physical I/O, cryptographic proof or ingestion measurement. Publication branch untouched.

| Corpus | independent total B | shared total B | independent index B | shared index B |
|---|---:|---:|---:|---:|
| CPython heapq | 69143 | 48971 | 30540 | 10368 |
| Bitcoin BIP | 106288 | 75282 | 46577 | 15571 |
| Apache license template | 50271 | 36325 | 20994 | 7048 |
| Rust README | 15334 | 12054 | 5679 | 2399 |
| Flask quickstart | 128204 | 94867 | 52551 | 19214 |
| Total | 369240 | 267499 | 156341 | 54600 |

30 source checks, 12,889 posting-list comparisons, 6,507 phrase-path comparisons, zero mismatches. The total includes the same source representation for both arms. R255 establishes savings against uncompressed independent postings, not superiority to compressed indexes.

## Local probes R256–R259
Executed in Python 3.13.5, zlib 1.3.1, Linux x86-64. Exact notebook cells, raw local results and input hashes preserved in companion conversation artifact CDG_R256_R259_experimental_evidence.zip; not yet imported into this Git branch. The standalone wrapper was syntax-checked but not rerun in a clean process.

Five local sources (heapq.py, GPL-3, tzdata.zi, json/decoder.py, pydoc_data/topics.py); first 1200 ASCII regex tokens with raw cells and prefix. Five mutation types, three edit intensities 1/5/20%, seeds 255/256/257. 225 developmental pairs. Synthetic changes, not actual histories. Greedy 3-token seed, 16 occurrences per seed, minimum matching length 4 for raw, 4/8/16 for semantic. Exact independent source/postings snapshots and dictionary frames with zlib level 6; raw fallback when smaller. Each pair includes its parent and lexicon. Dictionary control uses per-pair minimum of dictionary source+index and shared source recipe+dictionary index, without charging a selection tag (favorable to control). No global deduplication, complete archive catalog, physical storage, proof bytes, or ranking measurements. The tokenizer differs from production native tokenization.

Raw coordinate transport: 1,277,059 B vs per-pair best dictionary control 1,436,280 B (11.09% reduction). 225 source roundtrips, 15,338 query cases and 71,715 position entries checked. Semantic min-match 4: 1,270,661 B, 11.53% reduction. The semantic family comprises 675 arms, 42,848 query cases and 215,145 position entries. Four-token threshold wins 200/225 against per-pair dictionary control; raw wins 183/225. Formatting-only still loses in aggregate. Do not treat selection on these same data as held-out validation.

### Counting theorem
Let B be concatenated nonempty copied intervals and literal intervals. For a phrase q of m tokens, a copy of A[a:a+l] contributes rank_O(a+l-m+1)-rank_O(a) if l>=m, where rank_O(t) counts occurrences in A with start strictly below t. Each occurrence belongs either to exactly one copied interval or to the complementary primary class. At most (F-1)(m-1) distinct starts cross F-1 interval boundaries. This is elementary and related to established primary/secondary LZ-indexing and versioned fragment-indexing; not a new theorem claim. 6,114 enumerated cases, 183,420 checks passed. Count-only transport with boundary scans is slower than resident exact postings (median family speedup 0.263x to 0.422x, depending batch and query class).

### Boundary index
H_L is union of all literal positions and the L-1 tokens on each side of every cut, clipped to document. Its cardinality <= min(n, literal_tokens + 2(L-1)(F-1)). Every primary match with m<=L is represented entirely in H_L. Exact shifted positional intersections in H_L are filtered to exclude matches wholly inside a copied interval. Add copied interval counts. Longer phrases need an exact fallback; no unsupported query treated as exact.

| L | pair bytes | control B | wins | query cases |
|---|---:|---:|---:|---:|
|4|1289293|1436280|200/225|7686|
|8|1304179|1436280|200/225|11003|
|16|1325317|1436280|185/225|14314|

35,284 exhaustive small configurations, 635,112 checks; 33,003 experimental query cases; zero observed mismatches. All 225 pairs for each L. Exhaustive checks supplement proof, not independent formal verification.

Resident L=8 kernel, five paired alternating timing repetitions per family and batch; same query plan across arms, queries include reference samples and child-boundary samples. Batch-16 median speedup by family: code 0.8923x, legal 1.0626x, timezone 2.3622x, parser 1.7252x, technical prose 1.2555x. Median across families 1.2555x, ratio of summed median times 1.4511x. Batch-4 family median 1.1823x. Baseline and transport have prebuilt resident indexes. No I/O/decode/build time. This is not evidence of simultaneous end-to-end storage and latency dominance.

## Next scientific gate (R260+)
First import companion raw local evidence, rerun from clean process, reproduce R255 on raw-byte acquisition; correct R249 codec mismatch and R242 negative controls. Inspect actual R251–R254 state if it becomes available. Freeze independent histories and query plans before evaluation. Integrate only the promising exact halo mechanism, using production tokenizer, rank oracles, source/proof contracts. Compare complete archive against dedup snapshots, dictionary exact postings, strongest CDG, R165/R169 signed windows, He–Suel fragment index and available dynamic compressed self-indexes. Measure archive bytes, all dependencies, decompressor output, p50/p95/p99 latency, update cost, RSS, cold/warm conditions with paired repeats. Prove exact ranking including repeated terms, prefix/cut queries, multiplicities and ties. Require fail-closed serialized decoding. Do not promote to main or claim world-class until a matched Pareto improvement survives independent reproduction. Prior art: He and Suel SIGIR 2012, DOI 10.1145/2348283.2348319; Universal indexes for highly repetitive document collections; dynamic RR-index (ESA 2026, DOI 10.4230/LIPIcs.ESA.2026.6); standard LZ primary/secondary occurrences. The potential contribution is the joint exact bounded temporal evidence system, not these primitives alone.
