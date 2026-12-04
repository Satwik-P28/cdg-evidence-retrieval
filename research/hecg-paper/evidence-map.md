# Candidate empirical paper: evidence map
Status: internal draft research notes, 2026-12-04. Not a submitted manuscript, not a claim of new state-of-the-art. Do not overlap with the submitted ACM Southeast manuscript; compare its actual content and venue policies before external submission.

## Proposed question
When does lossless shared compression help or hurt retrieval-augmented evidence acquisition, and what changes when all reconstruction dependencies and evidence identity metadata are charged?

## Evidence ledger
| Finding | Scope and artifact | Limitation |
|---|---|---|
| Exact hierarchical BM25 pruning | Phase2 corrected run 47432643096: 384/384 ranking comparisons; median 1.549ms safe vs 4.283ms exhaustive Python; native FTS5 1.693ms, better tail | Established block-max ideas; development, no native superiority or independent replay |
| Dense vs sparse acquisition | Phase3 corrected run 47432643156: full 10-doc workload independent/shared 2828115/2141926 bytes; 48 feasible gold oracle requests 56735/69427 bytes | Logical framed transfer, not device I/O; oracle is selected subset; no answer accuracy |
| Selection tradeoffs | Phase4 framed run 47438171044: full 99/128 complete,123679 regex tokens,2141926 shared bytes; lexical1024 99/128,113467 tokens,1984289 bytes; DP-shared768 92/128,93355 tokens,1726629 bytes | Same exposed HotpotQA; selection slower; proxy tokens; no independent confirmation |
| Context-size effects | Phase5 run 47425503418: 24 exposed questions, Qwen2.5-0.5B, full 4/24 exact, lexical and DP 5/24; input 34483/28504/28489; generation 93.399/77.295/77.304s | Lexical matches DP, weak oracle, small sample |
| Versioned random access | Phase7 run 47427358285: 19 revisions, 88 constructed changed-span pairs; gear512 102515 store/134195 acquisition bytes vs whole 90405/779757 | Only 2.57% additional union savings vs separate acquisition; synthetic access traces on real history, not QA |
| External exact dedup | Phase8 runs 47428227602 and 47428730716: 21052 chunks,882 version files,4096 constructed pairs; chunk CAS 19673364 store/4494492 logical access vs independent 21488036/4648373, 84208 roundtrips per run | Same-source same-code replay, no external verifier; no natural QA in this phase; not novel CAS |
| Version-aware generative QA | Phase9 run 47437657952, aggregate job145413677591, artifact15896339974: 24 unique questions, 3 arms, pinned Qwen2.5-1.5B. F1 none .34138, flat .46545, version .46024; EM all zero. Flat/version input43903/43915; generation889.825/892.455s summed across paired shards | Lexical F1 diagnostic only; long references, no human/semantic judge; no answer-quality gain attributable to reranking. Timing not parallel wall time |
| Evaluation data audit | Same Phase9: 869 rows,626 unique normalized questions,243 duplicate rows,46 groups with differing reference answers | Normalized textual equality, not semantic duplication; differing answers not necessarily contradictory; independently inspect before making claims |
| Three-corpus shared dictionary result | PR128 head7c70f8ad reports 13.53–19.18% store+index savings relative independent Zstd | Preliminary committed evidence, not independently verified; acquisition accounting correction pending PR129. Not a general HECG superiority claim |
| Two-budget greedy counterexample | PR129 initial head87b7fce7, run47439131817, 17 tests + smoke; utility ratio 0.1 with cheap token-consuming trap vs ten orthogonal alternatives | Demonstrates invalidity of claimed single-knapsack bound for this heuristic, not novel general optimization theorem |

## Conservative paper structure
1. Define immutable evidence identity and logical union-of-dependencies cost, plus measured decoder and online latency separately.
2. State monotonicity and conditional submodularity of union cost with fixed nonnegative dependency weights; conjunctive utility need not be submodular; do not assert a general greedy guarantee.
3. Evaluate storage/online acquisition/evidence completeness tradeoffs, include negative findings and the simple lexical and shared dictionary controls.
4. Include answer metrics only as small exploratory diagnostics, not statistical proof or semantic answer accuracy.
5. Freeze source-disjoint confirmation before viewing data; use native FTS5 + strong Zstd shared dictionary, exact candidate-set controls and an established context compression baseline. Predefine a meaningful noninferiority margin, cluster-aware paired CIs, sample size and human-audited scoring. Measure actual device I/O or explicitly limit claims to logical bytes.
6. Provide machine-readable receipts, source locks, reproduction commands and independent reviewer replay. No claims of new theorem, semantic identity replacement, lower LLM FLOPs from file compression, or general algorithmic superiority.
