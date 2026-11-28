# R204–R205 adaptive testing

R204 executed in the existing local harness with the unchanged R203 measured finite grids: five cohorts, three new seeds206–208, five policies, 12 trials each, 900 logical replay trials, no new archives. Same historical forest prior, four size anchors, initial four query trials and two exploration slots. Boundary exploration replaces the two random exploration slots by points close to the calibrated predicted storage cap (scaled by median absolute residual). Boundary-rank multiplies this by expected improvement plus .01. All selected outcomes are retrieved from the original measured table; no nonselected outcomes visible to acquisition. Post-hoc, reused development cohorts, no new independent labels.

| policy | feasible/180 | optimum/15 | total regret |
|---|---:|---:|---:|
| random |83|5|102|
| ratio |101|11|9|
| adaptive |122|11|9|
| boundary |136|15|0|
| boundary_rank |135|12|6|

R205 real QASPER adapter uses R196 actual materializer and evaluator, with eligibility guard generalized to arbitrary subsets. Four disjoint 24-paper train cohorts (36 configs each) fit a 64-tree RF for hit rate and physical size/cap; dictionary from remaining train papers. Three 24-paper dev cohorts are source-disjoint from training. Source-only descriptor and 8 size trials incl 4 anchors, zero dev relevance labels during selection. Compare random-retention, random-prior, transfer, boundary; three seeds, same budgets, all final configurations checked against actual cap. Strong compact independent prefix control separately fitted; posthoc complete 36-arm dev grid measures regret without further learning. Section-balanced and shortest-first admission added as source-only controls. Original train/dev hashes pinned. Same 4096/8192 byte budgets and 75% of full compact independent archive cap. This is not a new untouched dev benchmark. No dense or generated answers. Hosted implementation pending verification. Local R204 executable preserved separately; hosted R205 is a companion adapter in repository because it relies on R196 modules, not a byte-identical copy of local harness.
