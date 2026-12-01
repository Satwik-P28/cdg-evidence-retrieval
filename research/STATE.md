# Active CDG research state

Current consolidation branch: `research/consolidated-next`, based on R272 `9e3b220`.
Read [the consolidation audit](CONSOLIDATION.md) first for errata. Historical reports and raw measurements are preserved. Publication `54e9ac1` is frozen.

## Established and unresolved

| Direction | Status | Evidence |
|---|---|---|
| Bounded source decoding | supported on named histories | [R242](round-242/FINAL_CLAIM_LEDGER.md); CI mutation discrepancy unresolved |
| Modular residue certificates | rejected on tested workloads | [R250](round-250/REPORT.md), corrected controls in R251 |
| Exact coordinate transport | storage Pareto improvement, latency tradeoff | [R253](round-253/REPORT.md), [R254](round-254/REPORT.md); shared-persist latency not measured |
| Exact primary/secondary counting | mathematical identity, tested finite instances and AP | [R269 proofs](round-268/PROOFS.md) with errata; [R270](round-268/REPORT.md) |
| Dual copied counts | small-scale correctness, not complete retrieval | [R270](round-268/REPORT.md); implementation actually dense, primary path slow |
| Dispatch | no reliable winner yet | [R272](round-268/REPORT.md) |
| Cross-length vector sharing and true sparse execution | local experiments, not independently reproduced here | companion R260–R267 and R286–R289 packages |
| Shared primary-start contexts | local preliminary experiment | [R290 summary](CONSOLIDATION.md#r290-primary-start-context-pilot-local-not-imported-yet) |

The [measured frontier](PARETO_FRONTIER.json) distinguishes timed complete archives from storage-only or kernel-only results. The [claim ledger](CLAIMS.md) and [failure ledger](FAILURES.md) are historical R272 records; the consolidation errata take precedence on conflicts.

## Next decisive experiment

1. Import companion code, protocols and raw files R244–245, R256–267, R286–290 under immutable round directories; verify hashes and reproduce small cases. Do not rerun every historical experiment.
2. Freeze actual long chronological Git histories and dense/rare query plans before evaluation. Use existing AP cohort as development only; distinguish its normalization and global ingestion order.
3. Fix R270 dense-vs-sparse mismatch and compare exact copied-count kernels with identical data and work counters.
4. Test shared primary contexts, materialized counts and native exact controls; evaluate adaptive prefix materialization only if needed. Integrate primary and secondary paths before further exotic compression.
5. Remeasure matched complete archives and historical ranking with source retention and comparable cache conditions. Stop if the integrated candidate is dominated.
6. Reproduce R242 CI failures separately; bind the actual trusted commitment and distinguish inert frame mutations from source changes.

No new originality, world-class, formal-verification or production-readiness claim is made. Do not merge into main or publication until reviewed.
