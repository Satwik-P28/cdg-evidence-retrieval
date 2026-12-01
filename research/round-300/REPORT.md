# R300–R301 baseline strengthening

Parent: 909a4ce78929bf8f30118c9251691149db579675 (R292). Publication and main unchanged.

## Audited source and raw artifacts

* baseline292.py counts() uses highlight(), which merges overlapping instances. Native contentless FTS5 with detail=full supports exact single-phrase counts using xInstCount. Committed phrasecount.c tested locally: five consecutive a tokens contain four overlapping instances of a a. The contentless-only-presence restriction in R292 is not inherent to FTS5.
* common292.TokenIds.encode_doc returns a space-separated string; FtsControl joins its input again, inserting spaces between characters. Local encoded-token reproduction confirmed the failure and a corrected token sequence gives exact counts. R292 historical token-ID arm not rerun.
* NativePositions is an unindexed SQLite table joined on token positions. Its 391.4 ms median does not establish the performance of a tuned positional index. Committed cursor_control.py implements the same gap body format (before qcodec wrapping), decoded shortest-list/bisect intersection and optional dense bitsets; randomized local regression suite: 73600 exact frequency-entry comparisons, zero mismatches. Verify byte equality to NativePositions.gap_postings() on a small fixture in the repo before historical evaluation.
* archive292.build compresses the concatenated already-compressed source frames; baseline292.measure_history sums individual frames. Europe source cost 2995442 vs 4008636 B. Equal-source sensitivity: 2995442 + 1129817 = 4125259 B, candidate 3414112 B, 17.24% reduction before matching catalog and framing. Not a newly measured archive. Use identical source/catalog bytes for every arm.
* query292.domains uses all V revisions for both single_cutoff and complete_corpus. This is not an as-of active-document temporal snapshot. One file's revisions do not establish corpus-level historical ranking.
* Archive.sources() eagerly decompresses the outer source section and all inner frames. Do not claim bounded selective access. Internal section hashes are not authentication without an external trusted commitment.

## Local development (R301)

Six local source files plus periodic stress, first 2048 tokens, 16 generated children, independent/cumulative, 1/10% edits, seed 301. 28 groups, 448 child revisions, 4244 queries, 67904 query-version entries per arm. Independent exact ngram-count oracle; five shuffled query-batch timing repeats. All five kernels exact. Both positional payloads actually serialized and decoded with lexicon and version lengths charged, same zlib6/raw choice. Native FTS5 actual file size after optimize. No source archive, chronology, ranking or physical I/O claim. No final holdout.

|scope|gap B|shape B|FTS5 B|cursor ms|adaptive ms|signature ms|adaptive signature ms|FTS5 ms|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|all|407777|472277|2363392|1483.822|337.070|1524.339|361.040|323.143|
|nonperiodic|402291|466256|2117632|330.585|308.559|346.683|329.702|185.669|
|periodic|5486|6021|245760|1153.237|28.511|1177.656|31.338|137.474|

Timings are sums of group median batch times; not historical R292 latency. Native FTS5 faster than basic cursor in all 28 groups. Dense bitsets outperform FTS5 on periodic stress. Bitset cache is derived from parsed positions, extra resident memory; approximate dict + value size across groups 478044 B, excluding keys and all other Python overhead. Do not treat this sum as peak RSS.

Mathematical identity: for token t in version v, P(v,t)=b(v,t)+R(v,t) with b the first position and R normalized offsets. Exact phrase count is cardinality of intersection over j of P(v,t_j)-j. Equal tuples (R(v,t_j), b(v,t_j)-j-b(v,t_0)) imply equal counts, by common translation. Group exact identities, not hashes alone. 169577 posting lists and 34587 normalized shape entries across separate indexes; eligible query-version calculations 63199 vs 53602 distinct signatures. Despite this, normalized dictionary was 15.82% larger and lost in every group; grouping time overhead defeats reuse. Retire this representation; no novelty claim.

Full local pilot source and raw JSON are in CDG_R300_R301_baseline_research.zip, not yet copied to Git. Committed reusable cursor and native extension remove dependency on importing the missing packages for the immediate baseline fix.

## Next gate

Fetch this exact branch explicitly. Re-run R292's 61 frozen Europe queries, then Africa and CPython if budget permits. Native contentless exact FTS5, qcodec-decoded positional cursor (and density-aware bitset arm), R292 G and D where practical. Identical query normalization, version domains, source and catalog section bytes, rank and fallback contracts. Actual serialized index, cold open, resident timings and RSS separately; five paired shuffled repetitions. Compare exact vector to independent oracle, including overlap and child-only. Fix token-ID join and historical ranking domain. Optimize common bounded source storage separately, using R242/R254 evidence, since sources dominate current archive. Do not prioritize speculative R293–R299 integration before a matched comparison. Preserve raw evidence and publication. No new complete archive frontier point established here.
