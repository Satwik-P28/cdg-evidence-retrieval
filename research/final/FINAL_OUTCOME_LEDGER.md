# FINAL_OUTCOME_LEDGER — by contribution, not by round

Legend: **SS** = independently supported inside this repository (artifact + oracle + test);
**P** = belongs in the ACMSE paper; **Po** = poster; **F** = future paper.

| contribution | exact claim | strongest measurement | strongest comparator | dataset | commit / artifact | reproduction | closest prior art | known limitation | SS | venue |
|---|---|---|---|---|---|---|---|---|---|---|
| Bounded causal source compression | complete archive 25–27% below independent per-revision storage with exact reconstruction | R148/R151 archive bytes | matched schema, Git packfile (R134) | AP, Flask, Git histories | publication branch; `research/PUBLICATION_EVIDENCE.md` | `research/REPRODUCE.md` §1–6 | He et al. version deltas | no 250-revision real corpus | yes | P |
| Exact historical lexical retrieval | exact tf/phrase counts at ordinal cutoff | 0 FN on every measured workload | FTS5 (partial), source scan | AP, Flask | R206/R160 | REPRODUCE §7 | TimIR | ranking parity with FTS5 not claimed | yes | P |
| Evidence receipts | byte-exact receipt of the reconstructed source | receipt verification failures = 0 | no-receipt baseline | AP | R144/R153 | REPRODUCE §9 | provenance logs | index-side receipts absent | yes | P |
| Compact positional baseline | compact positions are the strongest balanced arm | 1,560,576 B; 1,833 µs P95 @4 MiB | all R219 positional arms | AP | R214 + this sprint's `FastCompactArm` | FINAL_REPRODUCE §4 | — | phrase loop bug fixed here | yes | Po |
| Temporal TF events | −56.2% index vs independent postings | 405,504 B; 16.8 ms @4 MiB | R214 tf_compact | AP, Flask | R218 | R219 REPRODUCE | differential inverted lists (Navarro 2016) | no positions ⇒ phrase fallback | yes | Po |
| Shared positional transform | −18.8% complete archive but not queryable | 1,056,768 B; 131 ms @4 MiB | pos_compact | AP | R219 `positions.py` E | R219 §14 | He & Suel 2012 | dominated by projection | yes | Po (negative) |
| **Occurrence projection** | −20.1%/−23.9% complete archive with exact retrieval; 2.49× control P95 | see FINAL_RESULTS.json | pos_compact_fast, E8 | AP + Flask | this sprint, `research/rounds/round-226` | FINAL_REPRODUCE §3–5 | He & Suel 2012; RLZ | not dominating; no tier-4 corpus | yes | Po / F |
| Bounded index reconstruction | depth 2, activation 174 KB/term (0 cache), 0/P95 709 B (4 MiB) | contracts-P.json | depth-8 variant | AP | R227 | FINAL_REPRODUCE §5 | temporal partition (He & Suel 2011) | additive in active documents | yes | F |
| Equal-budget harness correction | charges change conclusions; control 3,851→1,833 µs | audit.json | R217 nominal caches | AP | R219A + R224 | FINAL_REPRODUCE §2 | standard IR practice | four arm rows remain mis-charged | yes | Po |
| Negative result: shared positional compression is storage-only | E8 dominated once its read path is fixed | 771,241 vs 4,561 µs P95 | projection | AP | R224/R226 | FINAL_REPRODUCE §4 | — | AP-only for the dominance claim | yes | Po / F |
| Compositional tokenization | ~99.3% token reuse; no runtime benefit | R216 | retokenization | synthetic fragmentation | R216 | R216 report | edit-sensitive parsing | entry-selected cohort | partial | none |
| Joint source/index representation | withdrawn | — | — | — | R211 | R211 | — | claims retracted | no | none |

## Historical claims corrected or withdrawn

* R207–R211 joint-representation benefit: withdrawn (R211).
* "Shared transformations make the temporal positional archive queryable": withdrawn (R219/R226).
* "Adaptive per-term switching reduces storage": withdrawn (R219-H, 5.1 MB).
* "Selective positional coverage transfers to new phrases": withdrawn (R223).
* "Compositional tokenization yields runtime benefit": never established (R216).
* R219's "1.13× at an equal 4 MiB budget": corrected to 26.4× at 4 MiB / 1.13× at unlimited (R224).
* R219 holdout as untouched validation: corrected to tier-2 content-disjoint split (R224).

## Independent support statement

Everything marked SS was verified by an oracle computed from token streams, a fresh-process
reader, and a committed JSON artifact in this repository. No claim in this table was
independently reproduced by a human author in this session, and none of the external systems
in the prior-art column was executed.
