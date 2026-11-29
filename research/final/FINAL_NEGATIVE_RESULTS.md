# FINAL_NEGATIVE_RESULTS — falsified hypotheses with their causes

N-numbering continues `research/NEGATIVE_RESULTS.md` (N30–N42 from R219–R223; N43–N50 added
by this sprint).

| # | hypothesis | measured outcome | structural cause |
|---|---|---|---|
| N30 | shared document transform makes the positional archive queryable | 131 ms median at 4 MiB, 771 ms P95 | document-wide anchor + per-step blobs per term |
| N31 | temporal TF events can answer phrases without source verification | phrase queries fall back to the source | events store tf, not positions |
| N32 | term-major chains avoid the document-wide decode cheaply | 1.77 MB, dominated by 2.9 MB complete archive | signed position deltas store every shifted position |
| N33 | selective positional coverage transfers to new phrases | falls back to source; no latency gain | conjunctive coverage ≠ phrase containment |
| N34 | adaptive per-term representation switching reduces storage | 5.1 MB, worse than either ingredient | row count grows when terms switch representation |
| N35 | a TF header answers unigrams faster than positions | 22,274 µs vs 1,212 µs; +22.7% bytes | per-revision header blob is a document-wide decode |
| N36 | bigram acceleration removes phrase verification | 3.96 MB, exact but storage-heavy | bigrams must cover every query pair with a unigram fallback |
| N37 | a query-directed planner beats materialised positions | 7.5 MB, 583 µs median at 4 MiB but 30 ms P95 | planning cost and fallback variance |
| N38 | 5%-of-source positional budgets are feasible | floor 73,728 B; infeasible | directory + dictionary cost is irreducible |
| N39 | selective coverage saturates late | coverage saturates at 0.32 | phrase families do not overlap in useful terms |
| N40 | replay-step counts bound reconstruction work | depth bound of 7 still decodes 7 document vectors | replay counts revisions, not bytes |
| N41 | the R219 holdout is untouched validation | 696/696 instances include it | workload queries all documents |
| N42 | uncharged runtime structures are harmless | arms A/B/C/J are effectively uncapped at 4 MiB | flat 64/96 B charge for whole-term blobs |
| **N43** | **term-addressable projection of a shared alignment matches the compact control's latency** | **2.49× P95 on AP, 2.18× on Flask at 4 MiB** | **anchor positions live in a document-level checkpoint: 174 KB activated and 88% of zero-cache time per term query** |
| **N44** | **depth-1 projection makes the read independent of history depth** | byte activation still scales with the number of active documents (median 174,065 B at zero cache) | additive term is per document, not per revision |
| **N45** | **storing step maps term-major is a better trade than a composed map** | P2 stores 9% fewer bytes but costs 2.6× the P95 of P | replay depth multiplies blob reads |
| **N46** | **the compact positional control's 3,851 µs P95 was its best implementation** | 1,833 µs after removing an avoidable inner set rebuild | benchmark bug, not algorithm |
| **N47** | **phrase-halo correction is the next lever** | not run: profile shows phrase intersection is ~2% of query time | optimizing the non-dominant term |
| **N48** | **native kernels would move the projection** | not run: decoding is 88% of zero-cache time on *irrelevant* positions; SQLite 1.5% | algorithmic locality, not codegen |
| **N49** | **a second project corpus reproduces the result exactly** | storage gain larger on Flask (−27.0% vs −20.1%), latency penalty smaller (2.18× vs 2.49×) | density of edits differs; direction replicates, magnitude does not |
| **N50** | **an external codec control is available offline** | PISA/FastPFor/Stream VByte not vendored, no network build | environment limitation, recorded not estimated |

## Why these matter

Each negative localizes a mechanism to one cause instead of "it didn't work". N43/N44 are the
most useful: they convert "shared temporal positional compression is slow" into "a
document-level anchor costs one document decode per term per active document", which is a
format defect with a specific fix, not a dead end.
