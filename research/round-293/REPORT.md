# R293–R295: alignment-free bounded context spectra

Development checkpoint; R292 integrated baseline repair remains pending. No new complete-archive frontier point. Local executable experiments and raw measurements are packaged in CDG_R293_R295_context_spectra.zip (not yet imported into Git).

## R293–294
Six real local source files (Python standard-library code, timezone rules and GPL-3 text), plus repetitive stress input; generated, not chronological, revisions. First 1200 tokens, 24 child versions per group, seed 293, cumulative/independent x 1%/10% edits, 28 groups, 672 child versions, 3940 queries, 94560 exact count entries per arm, no mismatches against independent ngram oracle and native FTS5. Custom representations serialized and parsed, zlib6, lexicon charged, five shuffled timing repeats. Tested phrase lengths 1,2,3,4,8; contexts support all nonempty lengths <=8.

| Arm | Index bytes | Summed median query-batch ms |
|---|---:|---:|
| Absolute context histograms (R293) |437222|17.532|
| Reference-relative context differences (R293) |406672|14.547|
| Temporal context differences (R293) |386688|10.820|
| Materialized ngrams (R293) |914052|8.260|
| Temporal context blocks 32 (R293) |409370|9.960|
| Temporal context blocks 128 (R293) |397286|10.289|
| FTS5 (R293) |2293760|160.384|
| Reference-relative ngram differences (R294) |812305|8.943|
| Temporal ngram differences (R294) |764808|7.574|
| Temporal context differences (R294) |386688|10.756|

Fixed temporal contexts smaller than either signed ngram control in 28/28 groups, 49.44% smaller than aggregate temporal ngram control, 1.42x query time. Not dominance. FTS5 has richer functionality and file overhead. No raw-byte archive, positional output, ranking, independent holdout or physical I/O result. R294 repeats same development data. Block aggregates have modest latency benefit and extra bytes.

## R295
For truncated length-L context histogram H, all nonempty phrase counts of length <= L are exact prefix sums. Replacing r tokens by k tokens changes at most r+k+2(L-1) histogram L1 mass. Moving X U Y Z to X Y U Z changes at most 6(L-1), because only last L-1 starts in X,U,Y can change. Known edit boundaries required. 253350 exhaustive replacement cases, 18456 exhaustive move cases, 25 large moves; no violations. Distinct sequences may share identical histogram: 3186 nonidentity move collisions in finite cases. Histogram is not a source commitment and cannot recover positions or arbitrary phrases. Implementation constructs full new sequence; no sublinear end-to-end update claim.

## Literature
Established q-gram profiles (Ukkonen 1992), dynamic compressed self-indexes (doi:10.1016/j.ic.2020.104518), document retrieval on repetitive collections (doi:10.1007/s10791-017-9297-7), universal indexes for repetitive document collections, sparse computation-friendly matrix compression (arXiv:2610.35362). No primitive-level novelty claim.

## Next gate
Import package; test on R290 frozen real chronological histories. Compare exact count-only spectrum against R290 sparse secondary + primary contexts with executable archive and dictionary charged; exact matched FTS5 and signed ngram controls. Keep position/source contracts separate. R292 baseline correction takes priority. Measure update costs from known edit script separately from edit discovery; stress long/dense phrases and source fallback. Do not replace coordinate transport or claim improved frontier until independently verified. Publication remains frozen.
