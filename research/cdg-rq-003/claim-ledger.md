# Claim ledger — CDG-RQ-003

Every claim below is tagged. **VERIFIED** means a test in this directory checks it and
passes. **MEASURED** means it is a number from `measurements.csv`/`results.json` on the
frozen matrix. **NOT CLAIMED** is a claim this campaign explicitly refuses to make.

## Algorithmic claims

| # | claim | status | evidence |
|---|---|---|---|
| C1 | For every verified alignment and every phrase with `1 <= |P| <= L`, SBC returns the exact `C_new(P) - C_old(P)`. | VERIFIED | `test_sbc.ExhaustiveSweep` (three sweeps, 5,851,250 comparisons, 0 mismatches); `correctness-proof.md` Theorem |
| C2 | Exactness holds for alignments that are not maximal (maximality is not required for soundness). | VERIFIED | `test_sbc.TargetedCases.test_non_maximal_alignment_is_sound` |
| C3 | Cancellation removes only contributions that are equal for *all* phrase lengths, and no pruning is done on aggregates, so exactness is independent of the query distribution. | VERIFIED + proved | `correctness-proof.md` Lemma 4 and the "no pruning" note; `sbc.SBC` never inspects query results |
| C4 | The correction representation uses at most `3A + 4(L-1)` symbols, where `A` is the number of affected starts, and `S` is at most `1.84` symbols per affected start on the frozen matrix. | VERIFIED + MEASURED | Lemma 5; `test_sbc.TargetedCases.test_size_bound`; pooled `materialized_tokens = 5,283,578` for `affected_starts = 2,865,338` |
| C5 | Construction touches Θ(A + pL) symbols instead of Θ(A·L) per-context symbols (10.82 per affected start for the per-context arms). | MEASURED | `results.json`: D/E/E2 materialize 30,995,992 tokens, F 5,283,578, on the same 2,865,338 affected starts |
| C6 | Composition `Delta(T1,T3) = Delta(T1,T2) + Delta(T2,T3)` holds for the block representation. | VERIFIED | `test_sbc.TargetedCases.test_composition_identity` (tested as a consistency property, **not** as a novelty) |
| C7 | Serialized corrections are 54.6% smaller than the conventional signed trie (arm E) and 83.0% smaller in materialized tokens. | MEASURED | `results.json` `f_vs_control` |
| C8 | SBC is **not** smaller than the path-compressed radix trie (arm E2): +16.8% bytes pooled, and it is larger at `L=4` (+124%) and `L=8` (+43%) while smaller at `L=16` (-22.6%). | MEASURED | `results.json` `breakdown_by_L` |
| C9 | SBC does **not** reach the pre-registered amortized speed gate: 0.635x pooled, 0.50x median per instance, and no `L` or density slice reaches 1.25x. | MEASURED | `results.json` `gates_measured_here.G6_speed`, `breakdown_by_L`, `breakdown_by_density` |
| C10 | On the committed reports family SBC is 1.196x faster than that family's strongest control (E2) and uses 51.0% fewer bytes. | MEASURED | `results.json` `families.reports` |
| C11 | The advantage could not be shown on the second committed-text family, because the preregistered Git paths have exactly one commit each in this checkout. | RECORDED | `input-manifest.json`, `decision.md` |

## Negative and cost claims

| # | claim | status | evidence |
|---|---|---|---|
| N1 | Cancellation is small on ordinary revision pairs: mean block-cancellation rate 4.35%, maximum 49.2%, non-zero on 338 of 480 synthetic instances. It is explanatory only and does not carry the result. | MEASURED | `measurements.csv` column `cancellation_rate` |
| N2 | Peak build memory is 26.6 MB for SBC versus 125.7 MB for the plain signed trie and 13.9 MB for the radix trie; SBC is not the most memory-efficient arm. | MEASURED | `results.json` `peak_build_mem_bytes` |
| N3 | Median per-query time is 0.348 us for SBC versus 0.187 us for the plain trie (the trie fails most walks on the first symbol; the automaton follows longer prefixes before failing). | MEASURED | per-instance medians in `measurements.csv` |
| N4 | The radix-trie control copies label text with C-level tuple slices while the suffix automaton advances one symbol per Python loop iteration. Part of the measured construction gap is an implementation constant of this harness, not an algorithmic advantage. | STATED | `decision.md` |

## Not claimed

The permitted claim wording was **not** used, because the gates did not all pass. In
addition this campaign does not claim, and must not be read as claiming:

- the first dynamic compressed text index, or any dynamic index;
- a new general compression algorithm or superior compression;
- superiority over compressed self-indexes (r-index, RLBWT, LZ77, SLP, relative suffix
  trees, universal indexes);
- improved RAG answer quality, retrieval quality, or ranking;
- exact historical ranking, byte-span verification, or occurrence coordinates;
- independent scientific replication of any prior work;
- that the alignment (maximal equal runs) is new;
- that weighted endpos aggregation or signed prefix aggregation is new (it is textbook);
- that the deep characteristics of the algorithm differ from a differential suffix
  structure in more than the restricted support and the signed, count-only contract.

## Wording that *is* supported by the evidence

> We specify and prove exact alignment-aware signed boundary cancellation for bounded-length
> phrase-count differences, which builds a signed correction only over the discrepancy
> support of two revisions and answers every phrase length 1..L from one weighted suffix
> structure. On a frozen 480-instance synthetic matrix it reduced materialized correction
> symbols by 83.0% and serialized correction size by 54.6% against a conventional signed
> prefix trie, with zero mismatches in 5,851,250 exhaustive comparisons, but it did not
> reduce amortized cost (0.635x pooled at 128 queries), so the mechanism is reported as a
> negative result for the amortized-cost question it was designed to answer.
