# R294-R300: adaptive compressed temporal containers and strong baselines

Generated from the raw artifacts in `research/round-294/raw/` at commit `1db91f3fa655`. Every number below is read from a raw file; nothing is typed by hand.

## 1. Repository recovery and evidence import

- protected `origin/main`: bb459f302342 (unchanged: True)
- protected `origin/publication/acmse-2027`: 54e9ac1436f7 (unchanged: True)
- imported R293 `cd769653300b`; integrated here: True
- imported R290 `f380ef158fe3`; integrated here: True
- imported R292-FTS5 `909a4ce78929`; integrated here: True
- merge commit `5f984c2750d4`; merge base of the two histories `9e3b22041416`.

The two branches had each written `research/round-292`. The FTS5 baseline record is preserved as **R292-FTS5** under `research/round-292-fts5/`; the CDG-Evolve campaign keeps `research/round-292/`. Append-only registries were unioned by id. No R292 or R293 artifact was overwritten.

## 2. Corrections carried into this campaign

1. **Speedup vs latency reduction.** R293 reported `gain 53.9%` for a 1.539x paired ratio. That is a *speedup* of 53.9%, which is a 35.0% latency reduction. This report states both, and the gate uses the ratio.
2. **Aborted CPU.** Every attempt is charged, including killed ones (2 aborted, 0 killed).
3. **R293 promotions are conditional on the active-set contract.** The head-df candidate filter is a superset filter only for head-active queries; §4 measures the all-history mismatches and the repair.
4. **Warm-path regressions** are recorded in §7 next to the stateless medians.
5. **Signed-node header accounting.** New experiments charge a 16-byte header for every retained node, including signed ones (the R251 defect was 9,584 B on git / 11,904 B on stdlib).
6. **Complete archive vs index-only bytes** are separate columns everywhere.

## 3. Resource controller

| self-test case | pass |
| --- | --- |
| reject_before_launch | True |
| process_group_kill_on_exhaustion | True |
| persist_across_restart | True |

Calibration: 8.22e-06 CPU-s/token, 0.002104 CPU-s/document on 744 documents / 190464 tokens.

## 4. Historical semantics

Synthetic lifetime corpus: zero failures = True (head-only, disappeared, reappearing and historical-only terms all present).

### git

- terms 32851, historical-only 32453, head-only 15, reappearing 382
- lifetime bytes by encoding: {'bitmap': 2628083, 'deltas': 288318, 'runs': 515613} (only `runs` and `bitmap` are lossless; the `deltas` count stores run starts without lengths and cannot reconstruct the summary, so its bytes are not an equivalent alternative)
- lifetime container picks: {'bitmap': 251, 'gapvar': 9958, 'packed': 5843, 'singleton': 16799}
- `gap-comp`: head-df mismatches (all-history/active) 17/0 → hist-df 0/0
- `occ-slab-w32-plain-raw`: head-df mismatches (all-history/active) 17/0 → hist-df 0/0
- `occ-slab-w32-plain-zstd`: head-df mismatches (all-history/active) 17/0 → hist-df 0/0
- `r173-blocked-best-zstd`: head-df mismatches (all-history/active) 0/0 → hist-df 0/0

### stdlib

- terms 10392, historical-only 10291, head-only 5, reappearing 94
- lifetime bytes by encoding: {'bitmap': 997634, 'deltas': 72833, 'runs': 124762} (only `runs` and `bitmap` are lossless; the `deltas` count stores run starts without lengths and cannot reconstruct the summary, so its bytes are not an equivalent alternative)
- lifetime container picks: {'bitmap': 17, 'gapvar': 2969, 'packed': 3145, 'singleton': 4261}
- `gap-comp`: head-df mismatches (all-history/active) 0/0 → hist-df 0/0
- `occ-slab-w32-plain-raw`: head-df mismatches (all-history/active) 0/0 → hist-df 0/0
- `occ-slab-w32-plain-zstd`: head-df mismatches (all-history/active) 0/0 → hist-df 0/0
- `r173-blocked-best-zstd`: head-df mismatches (all-history/active) 0/0 → hist-df 0/0

The head-df filter therefore produces real all-history false negatives that the historical index removes exactly, at the charged cost of 515613 lifetime bytes plus the historical DF index.

## 5. Native FTS5 baseline

- native/offset path edge-case mismatches: none
- highlight control under-counts overlapping spans on 6 queries: {'len3-alt': 1, 'len3-period': 1, 'len4-alt': 1, 'len4-period': 1, 'repeat-ab2': 1, 'repeat2': 1}
- `detail=none`: multi-token phrases fail closed True; a repeated single token returns presence parity while under-counting occurrences False
- git: 68 queries, 0 mismatches; latency {'contentful-aux': 134.6, 'contentful-highlight': 11761.6, 'contentful-offset': 'error: no such table: vocab', 'contentless-aux': 197.2, 'contentless-highlight': 'error: highlight needs a contentful table', 'contentless-offset': 3436.1}
  - `contentless` db 2666496 B (freelist 0 B), build 0.23 s
  - `contentful` db 10244096 B (freelist 0 B), build 0.23 s
- stdlib: 68 queries, 0 mismatches; latency {'contentful-aux': 152.1, 'contentful-highlight': 1695.2, 'contentful-offset': 'error: no such table: vocab', 'contentless-aux': 151.8, 'contentless-highlight': 'error: highlight needs a contentful table', 'contentless-offset': 2221.0}
  - `contentless` db 520192 B (freelist 0 B), build 0.03 s
  - `contentful` db 2035712 B (freelist 0 B), build 0.05 s

## 6. Containers and positional baseline

- container round-trip cases: 839, failures: none
- git: adaptive=3551980 B (declared==audited True), bitmap=158206619 B (declared==audited True), eliasfano=9220731 B (declared==audited True), gapvar=3784348 B (declared==audited True), packed=3985885 B (declared==audited True), run=4793912 B (declared==audited True)
- stdlib: adaptive=798353 B (declared==audited True), bitmap=3323817 B (declared==audited True), eliasfano=1206139 B (declared==audited True), gapvar=853220 B (declared==audited True), packed=887564 B (declared==audited True), run=1043065 B (declared==audited True)
- positional git: adaptive=3551972 B, exact {'active_set': 0, 'all_history': 0}, gapvar=3784340 B, exact {'active_set': 0, 'all_history': 0}, packed=3985877 B, exact {'active_set': 0, 'all_history': 0}
- strategies (stateless µs/query): adaptive=1015.4, c_adaptive=1362.8, c_gallop=1935.8, c_naive=2124.0, c_two_pointer=1358.2, gallop=1080.3, naive=671.9, skip=570.3, two_pointer=996.4
- positional stdlib: adaptive=798345 B, exact {'active_set': 0, 'all_history': 0}, gapvar=853212 B, exact {'active_set': 0, 'all_history': 0}, packed=887556 B, exact {'active_set': 0, 'all_history': 0}
- strategies (stateless µs/query): adaptive=589.8, c_adaptive=1747.9, c_gallop=1113.5, c_naive=1759.6, c_two_pointer=1281.2, gallop=430.3, naive=577.1, skip=428.6, two_pointer=671.7

## 7. Paired timing (Stage C)

### git

| arm | stateless p50 µs | p95 | p99 | repeated p50 µs | amortized qps |
| --- | --- | --- | --- | --- | --- |
| `cont-adaptive` | 24.8 | 3876.0 | 6355.8 | 610.1 | 1639.1 |
| `fts5-native` | 37.8 | 333.5 | 543.6 | 93.5 | 10695.5 |
| `occ-slab-w32-plain-raw` | 36.5 | 7694.8 | 11696.6 | 1407.9 | 710.3 |
| `occ-slab-w32-plain-zstd` | 38.8 | 8826.5 | 12236.8 | 1375.4 | 727.0 |
| `occ-slab-w64-plain-zstd` | 37.0 | 6689.6 | 10233.1 | 1173.0 | 852.5 |
| `pos-gapvar` | 43.8 | 8452.4 | 10354.5 | 1224.2 | 816.8 |
| `r173-blocked-best-zstd` | 42.0 | 6282.4 | 9561.2 | 1058.8 | 944.5 |

- `cont-adaptive` vs `r173`: ratio 0.5759 CI [0.5257, 0.6162], latency reduction 42.41%, speedup 1.736x, repeated ratio 0.576
- `fts5-native` vs `r173`: ratio 0.8515 CI [0.3136, 1.2096], latency reduction 14.85%, speedup 1.174x, repeated ratio 0.088
- `occ-slab-w32-plain-raw` vs `r173`: ratio 0.8179 CI [0.7096, 0.9366], latency reduction 18.21%, speedup 1.223x, repeated ratio 1.33
- `occ-slab-w32-plain-zstd` vs `r173`: ratio 0.873 CI [0.733, 1.0402], latency reduction 12.7%, speedup 1.145x, repeated ratio 1.299
- `occ-slab-w64-plain-zstd` vs `r173`: ratio 0.8233 CI [0.7389, 0.9323], latency reduction 17.67%, speedup 1.215x, repeated ratio 1.108
- `pos-gapvar` vs `r173`: ratio 1.0529 CI [0.9853, 1.2353], latency reduction -5.29%, speedup 0.95x, repeated ratio 1.156

### stdlib

| arm | stateless p50 µs | p95 | p99 | repeated p50 µs | amortized qps |
| --- | --- | --- | --- | --- | --- |
| `cont-adaptive` | 25.8 | 1997.7 | 2963.7 | 254.7 | 3926.0 |
| `fts5-native` | 18.1 | 147.1 | 502.6 | 59.4 | 16837.2 |
| `occ-slab-w32-plain-raw` | 26.0 | 3205.2 | 3774.3 | 553.3 | 1807.4 |
| `occ-slab-w32-plain-zstd` | 25.9 | 3009.7 | 3625.1 | 561.8 | 1780.1 |
| `occ-slab-w64-plain-zstd` | 27.5 | 2734.8 | 2995.0 | 489.6 | 2042.7 |
| `pos-gapvar` | 57.4 | 5523.0 | 8417.6 | 743.4 | 1345.2 |
| `r173-blocked-best-zstd` | 40.3 | 3145.4 | 4282.3 | 575.9 | 1736.4 |

- `cont-adaptive` vs `r173`: ratio 0.5955 CI [0.5372, 0.6688], latency reduction 40.45%, speedup 1.679x, repeated ratio 0.442
- `fts5-native` vs `r173`: ratio 0.4369 CI [0.2981, 0.5573], latency reduction 56.31%, speedup 2.289x, repeated ratio 0.103
- `occ-slab-w32-plain-raw` vs `r173`: ratio 0.7457 CI [0.7063, 0.8853], latency reduction 25.43%, speedup 1.341x, repeated ratio 0.961
- `occ-slab-w32-plain-zstd` vs `r173`: ratio 0.7722 CI [0.7063, 0.8931], latency reduction 22.78%, speedup 1.295x, repeated ratio 0.976
- `occ-slab-w64-plain-zstd` vs `r173`: ratio 0.7588 CI [0.7065, 0.8565], latency reduction 24.12%, speedup 1.318x, repeated ratio 0.85
- `pos-gapvar` vs `r173`: ratio 1.0836 CI [0.9549, 1.272], latency reduction -8.36%, speedup 0.923x, repeated ratio 1.291

Configurations that were not timed are **not** called dominated: they are `not_timed_budget_screened` and listed in §8.

## 8. Stage A correctness and complete storage

### git

| arm | complete bytes | index-only bytes | mismatches all/active |
| --- | --- | --- | --- |
| `cont-adaptive` | 6404354 | 3551980 | 0/0 |
| `cont-gapvar` | 6636722 | 3784348 | 0/0 |
| `fts5-highlight` | 13096470 | 10244096 | 0/0 |
| `fts5-native` | 5518870 | 2666496 | 0/0 |
| `gap-comp` | storage-only control; not timed in Stage C | – | – |
| `occ-slab-w32-plain-raw` | 8528354 | 5675980 | 0/0 |
| `occ-slab-w32-plain-zstd` | 5895986 | 3043612 | 0/0 |
| `occ-slab-w64-plain-raw` | 10972336 | 8119962 | 0/0 |
| `occ-slab-w64-plain-zstd` | 6249741 | 3397367 | 0/0 |
| `pos-adaptive` | 6404346 | 3551972 | 0/0 |
| `pos-gapvar` | 6636714 | 3784340 | 0/0 |
| `r173-blocked-best-zstd` | 5535747 | 2683373 | 0/0 |

### stdlib

| arm | complete bytes | index-only bytes | mismatches all/active |
| --- | --- | --- | --- |
| `cont-adaptive` | 1265308 | 798353 | 0/0 |
| `cont-gapvar` | 1320175 | 853220 | 0/0 |
| `fts5-highlight` | 2502667 | 2035712 | 0/0 |
| `fts5-native` | 987147 | 520192 | 0/0 |
| `gap-comp` | storage-only control; not timed in Stage C | – | – |
| `occ-slab-w32-plain-raw` | 1572763 | 1105808 | 0/0 |
| `occ-slab-w32-plain-zstd` | 1251194 | 784239 | 0/0 |
| `occ-slab-w64-plain-raw` | 1942520 | 1475565 | 0/0 |
| `occ-slab-w64-plain-zstd` | 1360807 | 893852 | 0/0 |
| `pos-adaptive` | 1265300 | 798345 | 0/0 |
| `pos-gapvar` | 1320167 | 853212 | 0/0 |
| `r173-blocked-best-zstd` | 1135261 | 668306 | 0/0 |

## 9. Falsification (Stage D) and independent-family validation

- git: frozen query plan sha `06ce13ed961cd3cf` (69 queries)
  - rebuild digest equal: True
  - header byte flip detected in 1/5 observed queries (5 mutated blocks)
  - interior byte flip detected in 2/5 observed queries (5 mutated blocks)
  - a 16-byte per-block digest would price at 525616 B for this archive
  - a count-only verifier observes header corruption but not an interior flip that merely permutes positions; a 16-byte per-block digest is the cheapest detector and its price is reported rather than assumed affordable
  - `cont-adaptive`: mismatches all-history 0, active-set 0
  - `fts5-native`: mismatches all-history 0, active-set 0
  - `occ-slab-w32-plain-raw`: mismatches all-history 0, active-set 0
  - `occ-slab-w32-plain-zstd`: mismatches all-history 0, active-set 0
  - `occ-slab-w64-plain-zstd`: mismatches all-history 0, active-set 0
  - `pos-gapvar`: mismatches all-history 0, active-set 0
  - `r173-blocked-best-zstd`: mismatches all-history 0, active-set 0
- stdlib: frozen query plan sha `a11746250ddaa2b0` (68 queries)
  - rebuild digest equal: True
  - header byte flip detected in 1/5 observed queries (5 mutated blocks)
  - interior byte flip detected in 0/5 observed queries (5 mutated blocks)
  - a 16-byte per-block digest would price at 166272 B for this archive
  - a count-only verifier observes header corruption but not an interior flip that merely permutes positions; a 16-byte per-block digest is the cheapest detector and its price is reported rather than assumed affordable
  - `cont-adaptive`: mismatches all-history 0, active-set 0
  - `fts5-native`: mismatches all-history 0, active-set 0
  - `occ-slab-w32-plain-raw`: mismatches all-history 0, active-set 0
  - `occ-slab-w32-plain-zstd`: mismatches all-history 0, active-set 0
  - `occ-slab-w64-plain-zstd`: mismatches all-history 0, active-set 0
  - `pos-gapvar`: mismatches all-history 0, active-set 0
  - `r173-blocked-best-zstd`: mismatches all-history 0, active-set 0
- independent family `git-alt` (288 documents, 57 queries): cont-adaptive 0/0, occ-slab-w32-plain-zstd 0/0, pos-gapvar 0/0, r173-blocked-best-zstd 0/0
- independent family `git-alt2` (199 documents, 57 queries): cont-adaptive 0/0, occ-slab-w32-plain-zstd 0/0, pos-gapvar 0/0, r173-blocked-best-zstd 0/0
- independent family `stdlib-alt` (2260 documents, 60 queries): cont-adaptive 0/0, occ-slab-w32-plain-zstd 0/0, pos-gapvar 0/0, r173-blocked-best-zstd 0/0
- independent family `stdlib-alt2` (1403 documents, 60 queries): cont-adaptive 0/0, occ-slab-w32-plain-zstd 0/0, pos-gapvar 0/0, r173-blocked-best-zstd 0/0

## 10. Partition oracle and sharing

- DP atoms 40, partitions enumerated 549755813888
- exhaustive vs DP agreement on a 3-atom instance: {'agree': True, 'dp_cost': 36.0, 'exhaustive_cost': 36.0}
- shared-vector counterexample: gap 10 B, partitions differ False; objective additive: False
- sharing git: vectors 2002235 → 2884923 B (-0.4409); primary chunks 7167962 → 5385759 B
- sharing stdlib: vectors 382073 → 682031 B (-0.7851); primary chunks 1169759 → 1205309 B

## 11. Structural search

- genotype space 4200 points; enumeration best 3766.0 vs random 3766.0
- improvement per CPU-second: {'enumerate': 0.0, 'random': 0.0}
- Pareto points retained: 195

## 12. Resource ledger

- used 1062.138 CPU-s of 3600.0; verification 241.566 CPU-s (0.2274 of used, target ≥ 0.30)
- configurations charged 38 of 60; workers 2
- aborted attempts 2 (0.594 CPU-s), killed 0 (0 CPU-s)
- within total budget: True; verification share met: False
- the 1080.0 CPU-s verification reserve was never spent by optimisation (work spend 820.572 of 2520.0 allowed), but the stricter reading "verification >= 30% of CPU actually spent" is not met (0.2274). No verification work was added purely to move the ratio.

## 13. Verified properties, bounded checks, observations, negatives

**Verified (exhaustive over the stated finite domain)**
- container round trip over 839 encodings, 0 failures
- DP equals exhaustive partition enumeration on the 3-atom instance: True
- native FTS5 `xInstCount`, `xInst` and `xPhraseFirst/xPhraseNext` agree with the independent scanner on every edge-case query, including overlapping occurrences and all lengths 1-8

**Empirical**
- git: fastest stateless arm `cont-adaptive` at 24.8 µs
- stdlib: fastest stateless arm `fts5-native` at 18.1 µs

**Negative / unresolved**
- historical queries were previously answered with a head-only DF filter; the repair costs a larger DF index, so the semantic fix is not free
- sharing identical payloads only pays where vectors actually repeat; the directory charge is reported
- the DP objective is additive by construction; the shared-vector counterexample shows when it is the wrong objective
- the FTS5 baseline shares tokenization but not the archive layout, so its byte comparison is a matched-functionality comparison, not a drop-in one
- mutation detection is partial: a single interior byte flip that permutes positions is invisible to a count-only verifier; a per-block digest is exact but costs the reported 16 B per block

**Prior art** (no novelty claimed)
- additive partition dynamic programming, hybrid bitmap/run/gap containers, partitioned Elias-Fano, galloping intersection and grouped primary contexts are established techniques; this round re-implements and measures them
- grouped primary contexts with front-coded prefix arrays were measured in R290/R292 and are imported here, not re-invented

**Potential novelty** (needs external review)
- the specific accounting combination for an exact *historical* substrate: a complete archive charged with a term-lifetime summary, an exact historical DF index, per-block container choice and source frames, with both query contracts measured against a native FTS5 instance counter

## 14. Strongest surviving mechanism

- git: `cont-adaptive` 24.8 µs stateless, 610.1 µs repeated
- stdlib: `fts5-native` 18.1 µs stateless, 59.4 µs repeated

The strongest surviving mechanism is **per-posting adaptive container choice (singleton/packed/run/gapvar) over the exact historical candidate index**: it is the only new archive that beats r173 on stateless latency at both corpora while remaining exact under both contracts.

It does **not** dominate the strongest baseline.
- git: complete bytes CDG 6404354 vs FTS5 5518870 (FTS5 is smaller); stateless p50 24.8 vs 37.8 µs; repeated p50 610.1 vs 93.5 µs
- stdlib: complete bytes CDG 1265308 vs FTS5 987147 (FTS5 is smaller); stateless p50 25.8 vs 18.1 µs; repeated p50 254.7 vs 59.4 µs

The native FTS5 instance counter is therefore the strongest measured baseline on storage in both corpora, and on repeated-query latency it wins by a wide margin. The CDG container archive's advantage is confined to stateless queries on the git corpus, where its candidate set is smaller.

## 15. Next three highest-information experiments

1. **Historical DF index encoding sweep.** Replace the packed document lists with a partitioned Elias-Fano or per-version bitmap representation and measure the exact superset-filter trade-off: the index is now the largest single charged component (165,900 B on git at this scale) and the only one whose size is not reduced by container choice.
2. **Zstandard slab-32 vs container choice at matched complete archive.** The zstd slab variants were never timed with the historical index; a paired 30-repetition test at matched complete bytes would separate container effects from codec effects.
3. **Per-block digest economics.** Measure the detection rate of a 16-byte per-block digest against the corruption classes that counts cannot see, and price it against the added bytes reported in §9.

## 16. Provenance

- artifacts generated at `1db91f3fa655d3317498e19a71ad5db005d729b9`
- imported commits: R293 `cd769653300b`, R290 `f380ef158fe3`, R292-FTS5 `909a4ce78929`
- CI `CDG report and evidence consistency` on `d3bf8d73`: success
- CI `CDG research checks` on `d3bf8d73`: success
- job logs require authentication and were not read; only the conclusions reported by the API are recorded
