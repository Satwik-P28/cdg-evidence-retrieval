# Claim ledger — CDG-RQ-003

Every claim is tagged. **PROVED** means a written argument in `correctness-proof.md`.
**TESTED** means a test in this directory checks it and passed. **MEASURED** means a number
from the frozen `measurements.csv`, recomputed where the frozen run got the arithmetic wrong.
**REFUSED** means this campaign will not make the claim.

Numbers marked *corrected* come from `corrected-analysis.json`, which recomputes the frozen
CSV's `w128_s` column from the recorded components. The frozen run multiplied a 128-query
batch by 128 again; see `CORRECTIONS.md` entry B1.

## Algorithmic claims

| # | claim | status | evidence |
|---|---|---|---|
| C1 | For every verified alignment and every phrase with `1 <= |P| <= L`, SBC returns the exact `C_new(P) - C_old(P)`. | PROVED + TESTED | `correctness-proof.md` Theorem; `test_sbc.ExhaustiveSweep` (1,950,750 distinct pair-phrase tests, 3 x 1,950,750 = 5,852,250 API comparison calls, 0 mismatches). The call total is arithmetic over the three author-reported test assertions; the reviewer did not re-execute the tests |
| C2 | Exactness holds for alignments that are not maximal. | PROVED + TESTED | Lemma 3 does not use maximality; `test_sbc.TargetedCases.test_non_maximal_alignment_is_sound` |
| C3 | Cancellation removes only contributions that are equal for *all* phrase lengths, and no pruning uses aggregates, so exactness does not depend on the query distribution. | PROVED | Lemma 4 and the "no pruning" note; `sbc.SBC` never inspects query results |
| C4 | The correction representation uses at most `3A + 4(L-1)` symbols, and measured 1.84 symbols per affected start on the frozen matrix. | PROVED (repaired) + MEASURED | repaired Lemma 5 in `correctness-proof.md` (mid intervals have length at least `L-1`); `test_sbc.TargetedCases.test_size_bound`; pooled `materialized_tokens = 5,283,578` for `affected_starts = 2,865,338` |
| C5 | The recorded symbol counter of the proposed representation is 83.0% lower than that of the signed-trie controls (5,283,578 against 30,995,992). | MEASURED, NARROWED | `corrected-analysis.json` `pooled_synthetic`. This is a counter comparison, not a total-work comparison: see N5 |
| C6 | Composition `Delta(T1,T3) = Delta(T1,T2) + Delta(T2,T3)` holds for the block representation. | TESTED | `test_sbc.TargetedCases.test_composition_identity`; tested as a consistency property, **not** as a novelty |
| C7 | Serialized corrections are 54.6% smaller than the conventional signed prefix trie (arm E). | MEASURED | `corrected-analysis.json`; this comparison is **not** against the selected control |
| C8 | SBC is **not** smaller than the path-compressed radix trie (arm E2): the serialized representation is 16.8% larger pooled, 151.1% larger at `L=4`, 42.8% larger at `L=8`, and 22.6% smaller at `L=16`. | MEASURED | `corrected-analysis.json` `f_vs_E2`, `breakdown_by_L` |
| C9 | SBC does **not** reach the pre-registered amortized speed gate: 0.511x pooled and 0.389x median per instance against the selected control E2, and no `L` or density slice reaches 1.25x. | MEASURED, corrected | `corrected-analysis.json` `gates.G6_speed`, `breakdown_by_L`, `breakdown_by_density` |
| C10 | On the committed reports family SBC is 1.074x faster than that family's selected control (E2) and uses 51.0% fewer bytes. | MEASURED, corrected | `corrected-analysis.json` `families.reports` |
| C11 | The advantage could not be shown on the second committed-text family, because the preregistered Git paths have exactly one commit each in this checkout. G8 evidence collection is INCOMPLETE. | RECORDED | `input-manifest.json`, `decision.md` |
| C12 | Arm A, which stores nothing and rescans both revisions, has the smallest corrected `W(128)` of all seven arms on both families (3.44 s synthetic, 0.177 s reports). SBC is 0.177x and 0.53x of arm A. | MEASURED, corrected | `corrected-analysis.json` `pooled_synthetic.A`, `families.reports.pooled.A` |

## Negative and cost claims

| # | claim | status | evidence |
|---|---|---|---|
| N1 | Cancellation is small on ordinary revision pairs: mean block-cancellation rate 4.35%, maximum 49.2%, non-zero on 338 of 480 synthetic instances. Explanatory only. | MEASURED | `measurements.csv` column `cancellation_rate` |
| N2 | Peak build memory is 26.6 MB for SBC versus 125.7 MB for the plain signed trie and 13.9 MB for the radix trie; SBC is not the most memory-efficient arm. | MEASURED | `results.json` `peak_build_mem_bytes` (not affected by the correction) |
| N3 | Derived median per-query time is 0.348 us for SBC versus 0.187 us for the plain trie, computed as the per-instance batch median divided by 128. | MEASURED | `measurements.csv`, `results.json` |
| N4 | The construction comparison is **not matched**. F re-runs alignment verification and serializes inside its timed constructor; arms C, D, E and E2 do neither. The synthetic and committed families are also charged different alignment work. | DISCLOSED | `sbc.py` comments at the constructor; `benchmark.py` note in `run_instance`; `decision.md` |
| N5 | The 83.0% token figure compares counters that measure different things. F counts surviving correction symbols and tails after cancellation, excluding verification, raw slice copies, hashing, sorting and automaton construction. E2 counts compared plus copied symbols during insertion. D and E count `A*L` per-context copies. | DISCLOSED, REFUSED AS TOTAL WORK | `protocol.json` metric definition; `corrected-analysis.json` `counter_notes` |
| N6 | The benchmark elapsed time is 2,004.3 seconds in the original author-reported execution record (the local `bench.log`, not committed). The committed `results.json` has no elapsed-time field. The only supported statement is that the reported elapsed time was below two hours; wall-clock time on a two-CPU host does not authenticate a CPU-hours budget, and the CPU budget is not claimed as independently verified. | DISCLOSED, corrected | `CORRECTIONS.md` B6 and C3 |
| N7 | The Stage 1 and Stage 2 raw logs are not committed: `.gitignore` line 17 excludes `*.log`. The numbers come from the test assertions and the CSV, and the reproduction commands regenerate the logs. | DISCLOSED | `README.md`, `CORRECTIONS.md` B6 |

## Refused claims

| # | refused claim |
|---|---|
| R1 | that the mechanism is algorithmically novel, or that the absence of an identical published contract proves novelty (G1 is PROVISIONAL) |
| R2 | any total-construction-work reduction figure derived from the recorded symbol counter |
| R3 | any claim that construction time is proven linear in the surviving correction size |
| R4 | any claim about what a compiled reimplementation would do to the negative result |
| R5 | any claim to have established a new general-purpose compression or retrieval algorithm |
| R6 | any claim that the preregistered gates passed except for implementation-level timing |
| R7 | any claim of independent experimental replication |
| R8 | that the alignment (maximal equal runs), weighted endpos aggregation, or signed prefix aggregation is new |
| R9 | superiority over compressed self-indexes (r-index, RLBWT, LZ77, SLP, relative suffix trees, universal indexes), or over compressed indexes generally |
| R10 | improved RAG answer quality, retrieval quality, or ranking; exact historical ranking, byte-span verification, or occurrence coordinates |
| R11 | that the serialized encoders are self-contained: none stores the pair's token vocabulary, so all of them need the same vocabulary map to interpret token ids |

## Wording that is supported

Only the single permitted negative-result paragraph in `decision.md`
("Permitted negative-result wording") may be used to describe this campaign. It is the only
wording that survives the corrected arithmetic. In particular it does not say that SBC beats
the strongest control on compression, does not quote the superseded speedup figure, does not present the
83.0% figure as total construction work, and does not present any gate as passed except where
`decision.md` records it as provisional, supported, or repaired.
