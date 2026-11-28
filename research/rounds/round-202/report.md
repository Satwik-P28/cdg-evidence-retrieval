# R202–R203: physical size prediction and feasibility-aware acquisition

Executed in the same evolving local cdg_adaptive_test.py harness. Python3.13.5, SQLite3.46.1. R202 trains on 864 previously measured development configurations across six cohorts (R199/R201 exhaustive grids). Five new file/hash-disjoint source cohorts: http/urllib 4 files, importlib/logging 6, tkinter/ctypes 8, test 12, encodings 8. All 38 files disjoint from earlier train/holdout files. 144 configurations per cohort. Source-only cost features reproduce admission and grouping, measure actual zlib payload, number of blocks, selected raw bytes/passages, regex token and unique term counts, file name bytes and file count. Standardized ridge regression alpha1. Median residual calibration uses exactly four declared target configurations (including full independent baseline for 75% cap); historical leave-one-cohort-out 90th percentile underprediction guard 1.23957 pages. No target queries or relevance labels. All nonanchor predictions frozen before exhaustive size-only evaluation. 720 builds, 127224 exact source checks, all pass. Evaluation excludes 20 anchor builds: 700 nonanchor configurations, 309 truly feasible. Same earlier SQLite schema/evaluator. 

| method | mean absolute page error | true feasible | false feasible | false infeasible |
|---|---:|---:|---:|---:|
| historical ratio |1.88957|309|106|0|
| source ridge |2.18545|202|3|107|
| median calibrated ridge |0.54911|296|11|13|
| guarded calibrated ridge |1.29721|239|1|70|

Calibration reduces MAE 70.94% relative to ratio; guard reduces false feasible decisions from106 to1 but sacrifices coverage. Guard not a calibrated guarantee. Ratio baseline uses only full baseline size; calibrated models use three additional target measurements. Actual source-feature extraction 2.247s across target grids versus source-only archive construction sum8.586s, descriptive single local run, excludes model fitting. Cannot treat prediction as free.

R203 uses same five source cohorts, new synthetic source-derived known-file queries (60,89,120,180,120 =569 distinct; three repeated seeds203/204/205), not final unseen relevance data. Frozen 864 historical development observations train 24-tree rank-utility prior; same current RF expected-improvement predictor and exploration schedule for all ML arms, differing feasibility score only. 12 query trials per run, five policies, 15 paired runs=900 logical trials. Four size-only calibration anchors per cohort shared, extra to trial budget. R202 nonanchor size truth used only for post-trial equality check, not selection. Adaptive calibration updates median raw-size residual with only anchors and observed trial measurements. Heuristic logistic fit score not calibrated probability. No actual archive promoted without measured cap check. Complete grid after search yields 720 unique query archive builds and 900 cache reuses across search+oracle; 350348 exact source checks passed. Source-only archive sizes match all query builds exactly. Oracle hits35,76,103,159,86 per cohort.

| policy | feasible trials /180 | optimum found /15 | total regret | aggregate best hits /1707 |
|---|---:|---:|---:|---:|
| random |113|5|112|1265|
| ratio |99|11|9|1368|
| calibrated |119|10|12|1365|
| guarded |131|6|32|1345|
| adaptive |122|10|12|1365|

Ratio vs random 8 wins/5 ties/2 losses; calibrated and adaptive same counts; guarded6/7/2. Better size prediction does not imply better search; guard reduces feasible-boundary exploration. No new relevance generalization, human labels, model-generated answers, or RH theorem application. Repeated queries across seeds not independent samples. Historical learning and exhaustive oracle cost excluded from 12-trial budget, report separately. Prior controls R196 compact individual remains strongest actual QASPER result. Next: test budget-boundary exploration with a predeclared selection policy and move to human-annotated source-disjoint train/dev, not more stdlib tuning.

## Artifact provenance
Exact executed single harness, persistent ledger, earlier and new outputs, logs and SHA256 manifest supplied in CDG-R202-R203-adaptive-harness.zip. This commit contains report only, not the local executable/raw files.
- cdg_adaptive_test.py SHA256 9a4d209faae5e789f0008f37eb908f0441d2257b9256d15d17553631f95a0855
- cdg_r202.json SHA256 db141b08cdc262c3db56e6a502f19a473d63585f0fd841c55a9ca1784a6d127c
- cdg_r203.json SHA256 68ce1eac2549892ed42140d31944a0bc448041b3fa7e8932d3f428f3875112d9
- cdg_trials.sqlite SHA256 a3f04cd3d503f0071179c0be862ad4236b6774576aaa5e5048d98a516eaad9e4
Reproduce from ZIP: python cdg_adaptive_test.py --r202; python cdg_adaptive_test.py --r203. Existing historical source hashes checked; R203 replay can reuse cached query trials, R202 rebuilds sizes.
