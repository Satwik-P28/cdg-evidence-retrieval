# R293: accounting-aware promotion gate

Protocol `research/round-293/PROTOCOL.md` (written before the runs).
Parent `18cf902`. Code `experiments/round-293/promotion.py`.

## Recovered R251 accounting (AP cohort, not re-measured)

| arm | complete archive B | index-only B | correct |
|---|---:|---:|---|
| `gap-comp` | 1,963,428 | 935,473 | True |
| `gap-dedup` | 2,481,778 | 1,453,823 | True |
| `gap-dict` | 2,004,380 | 976,425 | True |
| `signed` | 2,102,151 | 1,074,196 | True |
| `r173-blocked-best-zstd` | 2,177,676 | 1,149,721 | True |
| `fts5-history` | 2,150,259 | 1,122,304 | True |

Reconciliation against the committed R268 re-presentation: no drift.

## Gate outcome

### Workload `git` (strongest baseline `r173-blocked-best-zstd`)

| arm | complete B | index B | cold µs | warm µs | decision | reasons |
|---|---:|---:|---:|---:|---|---|
| `occ-slab-w64-plain-raw` | 10,954,626 | 8,102,252 | 25.9 | 699.0 | promote | — |
| `occ-slab-w32-plain-raw` | 8,510,644 | 5,658,270 | 26.2 | 901.4 | promote | — |
| `occ-slab-w32-run-raw` | 8,980,666 | 6,128,292 | 28.4 | 946.2 | promote | — |
| `r173-blocked-best-zstd` | 5,518,179 | 2,665,805 | 41.0 | 665.0 | baseline | — |
| `gap-comp` | 5,133,927 | 2,281,553 | 4144.9 | 59827.3 | baseline | — |
| `occ-slab-w32-plain-zstd` | 5,878,276 | 3,025,902 | — | — | not_timed | budget_screened_out |
| `occ-slab-w32-run-zstd` | 6,028,890 | 3,176,516 | — | — | not_timed | budget_screened_out |
| `occ-slab-w64-plain-zstd` | 6,232,031 | 3,379,657 | — | — | not_timed | budget_screened_out |
| `occ-slab-w64-run-zstd` | 6,354,456 | 3,502,082 | — | — | not_timed | budget_screened_out |
| `occ-slab-w64-run-raw` | 11,364,253 | 8,511,879 | — | — | not_timed | budget_screened_out |
| `occ-slab-w128-plain-zstd` | 6,561,519 | 3,709,145 | — | — | not_timed | budget_screened_out |
| `occ-slab-w128-plain-raw` | 15,401,271 | 12,548,897 | — | — | not_timed | budget_screened_out |
| `occ-slab-w128-run-zstd` | 6,660,410 | 3,808,036 | — | — | not_timed | budget_screened_out |
| `occ-slab-w128-run-raw` | 15,734,946 | 12,882,572 | — | — | not_timed | budget_screened_out |
| `gap-dict` | 5,189,752 | 2,337,378 | — | — | not_timed | budget_screened_out |
| `gap-dedup` | 6,371,670 | 3,519,296 | — | — | not_timed | budget_screened_out |
| `signed` | 4,804,087 | 1,951,713 | — | — | not_timed | budget_screened_out |
| `fts5-history` | 5,519,002 | 2,666,628 | — | — | not_timed | budget_screened_out |

Pareto frontiers:

- **complete**: `gap-comp` (5,133,927 B, 4144.9 µs), `r173-blocked-best-zstd` (5,518,179 B, 41.0 µs), `occ-slab-w32-plain-raw` (8,510,644 B, 26.2 µs), `occ-slab-w64-plain-raw` (10,954,626 B, 25.9 µs)
- **index**: `gap-comp` (2,281,553 B, 4144.9 µs), `r173-blocked-best-zstd` (2,665,805 B, 41.0 µs), `occ-slab-w32-plain-raw` (5,658,270 B, 26.2 µs), `occ-slab-w64-plain-raw` (8,102,252 B, 25.9 µs)
- **resident**: `occ-slab-w32-plain-raw` (350,896 B, 26.2 µs), `occ-slab-w64-plain-raw` (357,096 B, 25.9 µs)

### Workload `stdlib` (strongest baseline `r173-blocked-best-zstd`)

| arm | complete B | index B | cold µs | warm µs | decision | reasons |
|---|---:|---:|---:|---:|---|---|
| `occ-slab-w32-plain-zstd` | 1,251,194 | 784,239 | 25.9 | 770.5 | promote | — |
| `occ-slab-w32-plain-raw` | 1,572,763 | 1,105,808 | 25.9 | 764.6 | promote | — |
| `occ-slab-w32-run-zstd` | 1,283,461 | 816,506 | 28.8 | 876.8 | promote | — |
| `r173-blocked-best-zstd` | 1,135,403 | 668,448 | 43.3 | 805.6 | baseline | — |
| `gap-comp` | 1,007,303 | 540,348 | 578.8 | 12170.1 | baseline | — |
| `occ-slab-w32-run-raw` | 1,640,362 | 1,173,407 | — | — | not_timed | budget_screened_out |
| `occ-slab-w64-plain-zstd` | 1,360,807 | 893,852 | — | — | not_timed | budget_screened_out |
| `occ-slab-w64-plain-raw` | 1,942,520 | 1,475,565 | — | — | not_timed | budget_screened_out |
| `occ-slab-w64-run-zstd` | 1,390,073 | 923,118 | — | — | not_timed | budget_screened_out |
| `occ-slab-w64-run-raw` | 2,003,040 | 1,536,085 | — | — | not_timed | budget_screened_out |
| `occ-slab-w128-plain-zstd` | 1,436,737 | 969,782 | — | — | not_timed | budget_screened_out |
| `occ-slab-w128-plain-raw` | 2,557,613 | 2,090,658 | — | — | not_timed | budget_screened_out |
| `occ-slab-w128-run-zstd` | 1,464,442 | 997,487 | — | — | not_timed | budget_screened_out |
| `occ-slab-w128-run-raw` | 2,621,722 | 2,154,767 | — | — | not_timed | budget_screened_out |
| `gap-dict` | 1,085,919 | 618,964 | — | — | not_timed | budget_screened_out |
| `gap-dedup` | 1,292,844 | 825,889 | — | — | not_timed | budget_screened_out |
| `signed` | 1,007,301 | 540,346 | — | — | not_timed | budget_screened_out |
| `fts5-history` | 987,279 | 520,324 | — | — | not_timed | budget_screened_out |

Pareto frontiers:

- **complete**: `gap-comp` (1,007,303 B, 578.8 µs), `r173-blocked-best-zstd` (1,135,403 B, 43.3 µs), `occ-slab-w32-plain-zstd` (1,251,194 B, 25.9 µs)
- **index**: `gap-comp` (540,348 B, 578.8 µs), `r173-blocked-best-zstd` (668,448 B, 43.3 µs), `occ-slab-w32-plain-zstd` (784,239 B, 25.9 µs)
- **resident**: none

## Pairwise comparisons against the strongest baseline

- `occ-slab-w32-plain-raw` vs `r173-blocked-best-zstd`: cold ratio 1.539 [1.407, 1.579], gain 53.9%, queries=44, passes=True
- `occ-slab-w32-run-raw` vs `r173-blocked-best-zstd`: cold ratio 1.448 [1.381, 1.502], gain 44.8%, queries=44, passes=True
- `occ-slab-w64-plain-raw` vs `r173-blocked-best-zstd`: cold ratio 1.552 [1.368, 1.607], gain 55.2%, queries=44, passes=True
- `occ-slab-w32-plain-zstd` vs `r173-blocked-best-zstd`: cold ratio 1.537 [1.438, 1.612], gain 53.7%, queries=44, passes=True
- `occ-slab-w32-plain-raw` vs `r173-blocked-best-zstd`: cold ratio 1.540 [1.448, 1.643], gain 54.0%, queries=44, passes=True
- `occ-slab-w32-run-zstd` vs `r173-blocked-best-zstd`: cold ratio 1.467 [1.355, 1.529], gain 46.7%, queries=44, passes=True

## Verification

- `git`: 56 queries × 18 arms, 0 mismatches; mutation control: mask_bit=detected, truncate_term_block=detected, block_swap=detected.
- `stdlib`: 56 queries × 18 arms, 0 mismatches; mutation control: mask_bit=detected, truncate_term_block=detected, block_swap=detected.

## Work-proxy screen (all configurations)

### `git`

| arm | median decoded B | median block B | finalist |
|---|---:|---:|---|
| `occ-slab-w32-plain-raw` | 0 | 43 | yes |
| `occ-slab-w32-run-raw` | 0 | 47 | yes |
| `occ-slab-w64-plain-raw` | 0 | 63 | yes |
| `occ-slab-w64-run-raw` | 0 | 67 | no |
| `occ-slab-w128-plain-raw` | 0 | 111 | no |
| `occ-slab-w128-run-raw` | 0 | 111 | no |
| `gap-dedup` | 0 | 58,570 | no |
| `fts5-history` | 0 | 0 | no |
| `occ-slab-w32-plain-zstd` | 15 | 43 | no |
| `occ-slab-w32-run-zstd` | 17 | 47 | no |
| `r173-blocked-best-zstd` | 24 | 25 | yes |
| `occ-slab-w64-plain-zstd` | 61 | 58 | no |
| `occ-slab-w64-run-zstd` | 65 | 63 | no |
| `occ-slab-w128-plain-zstd` | 109 | 59 | no |
| `occ-slab-w128-run-zstd` | 109 | 70 | no |
| `gap-comp` | 34,238 | 26,242 | yes |
| `gap-dict` | 34,238 | 26,498 | no |
| `signed` | 34,238 | 26,242 | no |
### `stdlib`

| arm | median decoded B | median block B | finalist |
|---|---:|---:|---|
| `occ-slab-w32-plain-zstd` | 0 | 42 | yes |
| `occ-slab-w32-plain-raw` | 0 | 42 | yes |
| `occ-slab-w32-run-zstd` | 0 | 47 | yes |
| `occ-slab-w32-run-raw` | 0 | 47 | no |
| `occ-slab-w64-plain-raw` | 0 | 66 | no |
| `occ-slab-w64-run-raw` | 0 | 69 | no |
| `occ-slab-w128-plain-raw` | 0 | 89 | no |
| `occ-slab-w128-run-raw` | 0 | 92 | no |
| `gap-dict` | 0 | 1,811 | no |
| `gap-dedup` | 0 | 4,233 | no |
| `fts5-history` | 0 | 0 | no |
| `r173-blocked-best-zstd` | 21 | 22 | yes |
| `occ-slab-w64-plain-zstd` | 64 | 55 | no |
| `occ-slab-w64-run-zstd` | 67 | 58 | no |
| `occ-slab-w128-plain-zstd` | 87 | 53 | no |
| `occ-slab-w128-run-zstd` | 90 | 57 | no |
| `gap-comp` | 1,929 | 1,629 | yes |
| `signed` | 1,929 | 1,629 | no |

## Storage audit findings

- `git`/`signed`: R251 declared 4,794,503 B but retains 4,804,087 B — **9,584 B uncharged** (16-byte node header per content id is skipped for signed nodes).
- `stdlib`/`signed`: R251 declared 995,397 B but retains 1,007,301 B — **11,904 B uncharged** (16-byte node header per content id is skipped for signed nodes).
- Every arm now pays an archive manifest; R251 charged none.

## Deviations from the pre-registered protocol

1. **Query set is smaller** (`R293_PER_CLASS=1`, 56 queries) than the originally intended 4 per class: the end-to-end cost of the doc-major baselines (4.1 ms/query) made the larger plan exceed the CPU budget.
2. **Latency was measured for five finalists**, not all 18 configurations. The other 13 are preserved as `not_timed` with full storage, hashing, correctness and work-proxy data.
3. **G4 is gated on the cold (stateless, per-query) pass only.** The warm pass records an amortised mean without per-query samples, so it cannot support a paired bootstrap; it is reported but not gating.
4. **The 1,800 CPU-second budget was exceeded overall.** Four timing attempts were started and stopped; their estimated cost (≈3,400 CPU-s) is recorded in `raw/budget.json` and is not hidden.

## Budget

- Accepted stages: 736.6 CPU-s (verification share 0.2855, configurations 36).
- Aborted timing attempts: ≈3400 CPU-s (estimated).
- **Within the 1800 CPU-s budget: False.** The accepted design alone fits; the campaign including aborted runs does not.

## Reproduction

```
.venv/bin/python experiments/round-293/promotion.py recover
.venv/bin/python experiments/round-293/promotion.py build
.venv/bin/python experiments/round-293/promotion.py mem
.venv/bin/python experiments/round-293/promotion.py timing --reps 32 --workers 2
.venv/bin/python experiments/round-293/promotion.py verify
.venv/bin/python experiments/round-293/promotion.py gate
.venv/bin/python experiments/round-293/promotion.py report
```
