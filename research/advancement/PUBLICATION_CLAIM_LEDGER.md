# Publication claim ledger

Every claim this sprint supports, with its exact comparator, the raw artifact that carries it,
its scope and its limitation. A claim not in this table must not appear in any paper or
poster. `RAW` = `research/advancement/RAW_RESULTS/`.

| # | claim | exact comparator | evidence | scope | limitation |
|---|---|---|---|---|---|
| C1 | Storing anchor positions term-major in independently decodable blocks reduces the complete archive by 19.08% relative to the compact positional control on AP | `pos_compact_fast`: 2,682,880 B complete | `RAW/bench-slices-ap-parts/*.json`, `experiments/round-235/out-ap/slices-ap.json` | AP, 120 docs / 685 revs, `K = 8`, `k = 16`, SQLite file size | one corpus family; `k`'s optimum is corpus-dependent; `SL64` reaches 20.00% |
| C2 | The same layout reduces the complete archive by 26.0% on Flask docs | control 819,200 B complete | `RAW/bench-slices-flask.json` | Flask docs, 40 docs / 273 revs | same |
| C3 | Term-addressable anchors reduce compressed bytes activated per term query by 16× (`k=16`) to 188× (`k=1`) at zero cache | `PB`: median 169,264 B per term | `RAW/activation-per-term.json` | AP, 120 active keys, 60 terms, `_call_bytes` | measured on the first 60 terms of the vocabulary, not a workload-weighted sample |
| C4 | The projection returns exactly the oracle's positions on 9,028,300 (term, revision) cells on AP and 930,657 on Flask, for four layouts | independent token-stream oracle | `RAW/slices-ap.json`, `RAW/slices-flaskdocs.json` (`verify` blocks) | both corpora, all terms, all revisions | an oracle written by the same author, not an independent human reimplementation |
| C5 | The projection is independent of document length: 1000× more tokens with fixed occurrences changes reader time by 1.06× | synthetic length-controlled corpus | `RAW/lengthscale.json` | 4 documents, `a = 2`, `o = 3`, warm cache | synthetic construction; reader call only, not end-to-end |
| C6 | Projection time is `O(a log I + a + e + o)` conditional on monotone equal-block alignment | — | `FORMAL_GUARANTEES.md` Prop. 5 | the implemented algorithm | a counting argument, not a measurement; assumptions must be stated |
| C7 | Tightening the per-term activation bound from 169 kB to 10.5 kB costs 2.8% more index bytes; to 0.9 kB costs 24.5% | `PB` index 1,019,904 B | `RAW/activation-per-term.json` + `slices-ap.json` | AP, `k ∈ {1,16,64}` | four points, one corpus; the curve is not smooth between them |
| C8 | At equal 4 MiB cache the projection is 1.79× the control's P95 and 2.27× its median | control 461.3 / 2,040.5 µs | `RAW/bench-slices-ap-parts/*.json` | AP, 696 instances, 1 pass | run-to-run P95 variation 12%; no CIs |
| C9 | The residual cost is concentrated in multi-term phrases: 6.18× the control's median for `long_phrase` vs 1.66× for unigrams | control per-family medians | `RAW/bench-slices-ap-parts/slice-SL16@c4.json` (`by_family`) | AP, 144–192 samples per family | sample sizes too small for tails |
| C10 | No arm trades exactness for speed: 0 parity mismatches and 0 false negatives in every arm/budget/corpus cell | frozen ranked oracle + source-level truth | all `RAW/bench-*.json` | every arm reported here | the oracle was produced by this programme |
| C11 | Exact-content dedup of anchors is inapplicable to these corpora | 0 duplicate anchor contents | `slices-ap.json`, `slices-flaskdocs.json` (`duplicate_anchor_contents`) | AP, Flask | an inapplicability result, not a refutation |
| C12 | Per-frame framing is not free: 10,422 frames cost 370,775 B over 299,243 B of payload | `SL1` vs its own payload | `slices-ap.json` (`anchor_payload_bytes`) | AP | framing overhead per frame not separated from compression loss |

## Claims explicitly withdrawn / forbidden

| claim | why |
|---|---|
| "up to 10× faster decompression" (any form) | R235's speed-up is 34× at zero cache and 1.3× at 4 MiB **against R224's own arm**, not against an external system |
| "competitive with PISA/Lucene" | no external baseline was executed |
| "generalizes across domains" | two previously examined corpora only |
| "resource-certified access is a new capability" | not demonstrated (R237 §4) |
| "the projection is faster than compact positional indexing" | it is not: 1.79× P95 |
| "optimal `k`" | swept, not proven; the sweep is on the evaluation workload |
| any ACMSE number reproduced from this sprint | the ACMSE evidence is frozen at `54e9ac1` and independent |

## Cross-reference integrity

* Every latency number here comes from a JSON whose `workload_sha256` and `corpus` fields
  identify the frozen workload; the same workload file was used by R219 and R224.
* Every byte count is `os.path.getsize` of a finalized archive, or `LENGTH(data)` summed per
  table and labelled as a component.
* Component sums do not equal file sizes, and the reports never present them as if they did
  (SQLite page overhead is about 38% of `PB`).
