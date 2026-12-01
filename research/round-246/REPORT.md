# R246 indexed patch projection

Protocol ba2be9a, implementation 64c41db, results 3ce4602. Executed JS isolate with pinned R243 GitHub text inputs. 128 checks per layout per history, five layouts, two histories: 1,280 exact checks, zero mismatches.

| History | Layout | retained bytes | mean delta excerpt modeled bytes | p95 |
|---|---|---:|---:|---:|
| CPython | scan | 40836 | 2232.14 | 3351 |
| CPython | group 1 | 45988 | 1361.86 | 2545 |
| CPython | group 4 | 42156 | 776.26 | 1586 |
| CPython | group 16 | 41212 | 783.68 | 1658 |
| CPython | group 64 | 40956 | 1418.43 | 2336 |
| Flask | scan | 67816 | 992.98 | 2526 |
| Flask | group 1 | 69544 | 759.76 | 1802 |
| Flask | group 4 | 68288 | 570.31 | 1281 |
| Flask | group 16 | 67968 | 626.27 | 1406 |
| Flask | group 64 | 67904 | 778.11 | 1900 |

Group 4 passes the frozen >=20% lower mean and <=5% overhead gate on both histories: CPython 65.22% lower mean, 3.23% storage overhead; Flask 42.57% lower mean, 0.70% overhead. Group 16 also passes both; group 64 also passes both. Group 1 fails the CPython storage cap. Full reads increase by the directory cost. Scan control directly reads raw anchor bytes, not whole anchors. Every query charges the whole directory in the indexed arm, selected encoded instruction groups, each requested anchor copy byte and a modeled 13-byte delta header. Raw anchor requests charge 9-byte modeled header.

Limitations: patch instructions and directory are actual byte arrays; record headers are accounted fixed costs rather than materialized and parsed. Anchor is raw in memory. Directory scanning CPU is not measured, nor physical reads, codec, cryptographic proof, or retrieval ranking. Histories are reused development data. No new originality claim; instruction range indexing is conventional. Standalone Node reproduction not run here. Reproduce using R243 fetch_fixture.mjs with R243 raw results JSON, then node experiments/round-246/pilot.mjs fixture.json. Compare output to R246 raw/results.json.

Repository review: R173 already uses block-addressable postings; R174 workload-trained term materialization overfits training vocabulary; R175 already evaluates joint layout; R194 models shared block activation; R195 codec-cost partition DP; R196 shows that R195's apparent win disappears against compact R102 baseline. Do not relaunch these as novel research campaigns. R244/245 were not found on remote; integrate those artifacts before claiming lineage. Next combine indexed patches with actual compressed frames and strongest R242 source arms, charge directory and all proof bytes, use prospective histories and query shift. Do not admit on modeled work alone.
