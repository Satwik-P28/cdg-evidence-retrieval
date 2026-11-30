# FINAL_CLAIM_LEDGER.md — R242

Every claim the manuscript can carry after this round, its evidence, and its
disposition. **SUPPORTED** means a committed raw file and executed code meet the stated
condition; **NARROWED** means the condition holds only with the stated qualifier;
**WITHDRAWN** means it must not appear.

| id | claim | evidence | disposition |
|---|---|---|---|
| C1 | On cpython/bips/flaskdocs, the bounded-anchor source policy retains 779,812 / 607,847 / 879,533 B (4.98 / 5.62 / 12.36% of 15.65 / 10.81 / 7.12 MB) | `raw/cdc-*.json`, `tables/cdc.csv` | **SUPPORTED** |
| C2 | Its worst single-request decode is 2.036 / 2.070 / 2.322×, and worst activation 1.158 / 1.208 / 1.467× | same | **SUPPORTED** |
| C3 | It is smaller than every individually addressable CDC arm in all three corpora | `CORRECTED_CDC_RESULTS.md` | **SUPPORTED** |
| C4 | It is smaller than the whole-store control on cpython, but not on flaskdocs (257,584 vs 879,533 B) | `tables/cdc.csv` | **NARROWED**: state the exception and the 68,042× decode cost |
| C5 | Corrected addressable CDC costs 1.92× / 2.73× / 5.89× the R240 payload figures, which are superseded | `raw/defect-audit.json` D1, `CORRECTED_CDC_RESULTS.md` | **SUPPORTED** |
| C6 | Native Git packs retain 613,697 / 488,992 / 258,163 B at 17.4 / 10.4 / 23.3× worst decode, depths 11 / 9 / 18 | `raw/git-*.json`, `tables/git.csv` | **SUPPORTED** |
| C7 | The causal segmented Git layout is larger than the source policy at every segment measured | same | **SUPPORTED** |
| C8 | The prefix commitment recomputes from the published rule on 954 ledger entries and 1,354 receipts, with 0 failures and 200/200 corruptions rejected by an implementation that shares no code | `raw/reference-histories.json` | **SUPPORTED** |
| C9 | The frozen rank verifier accepts NaN; the R242 strict verifier rejects it; no committed result carries a non-finite score | `raw/defect-audit.json` D3 | **SUPPORTED** |
| C10 | A hybrid of shared chunks and one-hop deltas is rejected in 9/9 cells because the source policy is smaller | `raw/hybrid-*.json` | **SUPPORTED as a negative result** |
| C11 | WikECD 0.1.1 selects no deltas on steady-size histories because its value is a length heuristic and its default budget is in revision-count units | `raw/wikecd-probe.json` | **SUPPORTED about version 0.1.1**; no claim about its authors |
| C12 | On eight new Wikipedia articles, the source policy retains 3.34% of 23.66 MB, against 4.57% for addressable CDC and 30.60% for literal snapshots; seven of eight articles favour it | `raw/generalization-wiki.json` | **NARROWED**: one article reverses; retrieval not re-run |
| C13 | TimIR's SQL/Lucene scoring path reproduces 288/288 exact rankings on two corpora | `raw/timir-capability.json`, `experiments/round-140/results-*.json` | **SUPPORTED at component level** |
| C14 | Nine operations are classified: 4 verified, 1 insufficiently tested, 4 unsupported, 0 incorrectly accepted | `raw/scope.json` | **SUPPORTED** |
| C15 | The artifact reproduces from a clean extraction with byte-identical extensions and reference output | `raw/portability.json` | **SUPPORTED on this host** |
| C16 | Timings are descriptive single-run numbers; no speedup is claimed | `raw/performance.json` | **SUPPORTED as a limitation statement only** |
| C17 | Content-defined chunking dominates the source policy at ratio 1.0 | R240 claim | **WITHDRAWN** |
| C18 | TimIR was reproduced as a running service | none | **WITHDRAWN** |
| C19 | The retrieval index is the binding constraint, universally | R240 abstract | **WITHDRAWN** as written; must be qualified per corpus or dropped (L20) |
| C20 | An unaffiliated human reproduced the artifact | none | **WITHDRAWN**; status PENDING |

## Open items carried forward

1. L10 timing experiment (paired, counterbalanced, ≥5 repetitions).
2. L18 human reproduction package executed by an unaffiliated person.
3. L19 a real CI run conclusion and a second compiler/architecture.
4. L20 index/source split under corrected accounting.
5. Segmented flaskdocs decode measurement.
6. D5/D6/D8 test-harness repairs (do not affect a manuscript number).
7. L12 systematic literature positioning.

None of the open items is a correctness defect in a number that appears above; each is a
scope or measurement limitation, and the affected claims are narrowed or withdrawn
rather than left standing.
