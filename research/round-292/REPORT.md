# R292: baseline audit and grouped primary contexts

Parent f380ef158fe36ed5c3aa105f50207558e1926e11. No production code or publication changes.

## Immediate correction

In experiments/round-290/fts5_control.py and run290.py stage_complete, the reference is inserted alongside child versions but the oracle enumerates children only. The reference has rowid V+1 in the contentless variant (mapped to V by rowid-1) and version -1 in the content variant. Both are included in returned sets. Query plans are drawn from the reference plus two absent-reference queries per length. The committed r291-fts5-control.json shows exactly 2 agreements per length for every history, including unigrams. This is consistent with reference-row contamination, not evidence of tokenizer disagreement. Explicitly assign row IDs and match identical requested version domains; test exact per-version phrase frequencies rather than only sets. Do not overwrite R290 raw evidence. Re-run on frozen histories to establish the actual discrepancy. R290's 34–57% byte comparison also omits primary dictionary and reference lookup structure (or rebuild costs), and primary queries are executed on construction objects, not decoded primary bytes. R290 stage_complete only serializes B and D; the E figure is a sum from separate measurements, not an executed archive. Compare like-for-like source retention, catalogs, indexes, executable decoders and supported queries. D is faster but larger than E, so cannot be called strictly Pareto dominated.

## Local probes (companion artifact, not yet imported)

CDG_R292_complete_research_handoff.zip contains the original six missing archives plus executed local code, input hashes and raw measurements. Its nested archive CRCs and per-entry SHA256 manifest were checked. Local container has no GitHub network; this report is committed through the connector, but the package bytes and standalone code are not yet in Git.

Native FTS5 auxiliary xInstCount for a single quoted phrase, contentless detail=full. Six local sources and adversarial text, 16 generated child revisions per group. 1,737 queries, lengths 1,2,3,4,8,16, 27,792 child frequency entries per arm. Direct pretokenized and collision-free token-ID controls both have 1,218 unfiltered set mismatches (all reference-positive queries), zero filtered set and exact count mismatches. Not a reproduction on the frozen historical Git corpora. No production/native historical ranking claim.

Grouped primary context experiment: independent simplified E-inspired front-coded occurrence records versus grouped sparse and grouped temporal-difference multiplicities. Includes lexicon in every payload; zlib6; actual decode before query. Token-level alignment only, generated revisions. 7 groups, 1,249 queries, 19,984 query-version cases, 359,712 repeated checks, zero incorrect primary counts. Total bytes 21,738 / 20,064 / 20,090; summed median resident kernel time 2.246345 / 0.776986 / 1.621774 ms. Excluding adversarial group, bytes 20,110 / 18,861 / 18,856, times 0.740242 / 0.652211 / 1.390069 ms. This modest real-source-derived improvement favors grouping, not additional differential complexity. Prior art: compressed document lists and grammar-compressed document arrays (Gagie et al. 2017 DOI 10.1007/s10791-017-9297-7; Cobas/Navarro arXiv:1902.07599). No novelty claim.

## Next gate

1. Import original archives using the handoff manifest; preserve provenance. Do not re-run all historical experiments.
2. Correct reference row identity; compare exact native phrase counts, using direct normalized ASCII tokens and ID encoding only if necessary. Verify on original six histories.
3. Self-contained primary representation and source/catalog/reference lookup accounting. Query only from persisted bytes; separate cold-open, resident and build costs.
4. Compare actual E and grouped sparse multiplicities, full materialized counts as fast/high-storage control. Freeze batch and phrase workload, include child-only and dense cases. Re-run matched exact gap/R173/FTS5 controls and full count/rank contract. Stop if integrated candidate is dominated.
5. Correct primary timing: stage_primary accepts reps but only times each query once; F uses a different evaluation subset. Compare same held-out query plans with paired alternating repetitions.
6. Do not add more major representations until exact archive comparison exists.

Publication branch remains frozen. No new historical Pareto point established.
