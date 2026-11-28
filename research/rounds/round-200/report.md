# R200–R201: feasibility-aware acquisition and source-conditioned transfer

Executed the evolving local cdg_adaptive_test.py harness (R200/R201). New file-disjoint Python stdlib cohorts: asyncio/concurrent, email/xml, multiprocessing/unittest; each 12 development and 4 holdout files, 180 and 60 source-derived queries. Prior R197 and R198 development-only observations (81,67,62,63 distinct trials). Same 144 configurations and 75% of complete individual archive cap per split. Six strategies, 3 seeds (200–202), 12 trials per strategy/run, common four warm starts and scheduled exploration. 648 logical development trials, 168 unique builds, 480 cache reuses. 24-tree random forests; frozen reference is a reimplementation with fixed historical predictions and 24 trees, not exact R198 32-tree planner. Weighted transfer uses descriptor distance (mean passage size, zlib ratio, lexical diversity) plus prediction error on target development trials; no holdout labels in weighting. Empirical tree-sample feasibility is not a calibrated probability guarantee. Constrained acquisition maximizes weighted feasible expected improvement plus small feasibility and exploration bonuses. No new historical target labels added between the three cohorts.

| Strategy | feasible/108 | dev hits/1620 | repaired holdout hits/540 | optimal dev runs/9 | total dev regret |
|---|---:|---:|---:|---:|---:|
| Random |78|1384|381|6|11|
| Cold |63|1359|389|4|36|
| Frozen |53|1361|373|4|34|
| Weighted |59|1372|377|5|23|
| Feasibility-aware |82|1392|389|8|3|
| Weighted feasibility-aware |90|1389|387|7|6|

All 54 selected holdout configurations required size-only repair before evidence evaluation (holdout archives have a larger fixed metadata/page cost relative to data). Repair probes are extra, not charged to development trial budget. No unmodified holdout feasibility claim. Repaired hit rates are descriptive: 180 distinct holdout query instances, each repeated across seeds; not independent 540 examples. Feasibility-aware frozen prior wins/ties/loses vs random holdout 2/7/0; weighted feasible 3/5/1. Source conditioning alone is not a demonstrated improvement. No human labels, actual answer generation, or QASPER generalization. No direct RH theorem application.

R201 exhaustive development oracle: 3 x144 configurations, 264 new builds, 168 reused, 387078 source checks across the full unique development grid, all exact. Max feasible hits 157,153,155; feasible grid counts 84,88,86. Replayed all 432 measurements from ledger with 0 new builds, identical cohort outputs. 12/144 candidate trial budget excludes historical training and oracle costs. Next: size transfer calibration on new source-only metadata and real QASPER train/dev evaluations. Keep R196 strongest compact independent baseline.

## Artifact provenance
Exact executed source and raw output in conversation-supplied CDG-R200-R201-adaptive-harness.zip (not copied into this repository commit).
- cdg_adaptive_test.py SHA256 ce816709c08c89b76fdf50782316e60e75db24e2221665b3ab36939299f88187
- cdg_r200.json SHA256 811bd3a4451d46128103daa60f16e53be8795f49dfff66ec19f948ec27718e39
- cdg_r201_oracle.json SHA256 e2f0dc4998472f44cca4deaf118d2131362d8824fabf772d5a3f41d4495b522d
- cdg_r201_replay.json SHA256 127bcbe752c27002b1930e8eeae056dc91ecd4aaf336c3953de0229c914abd96
- cdg_trials.sqlite SHA256 0866170f8d323c13dc1e898e00a9d1159917583c9682ac9d840e16c3efa91b21
