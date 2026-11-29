# FINAL_BASELINE_MATRIX

| # | baseline | implementation | functionality match | resource contract | executed here | limitation |
|---|---|---|---|---|---|---|
| 1 | source-only scanning | `bench.SourceArm` (R219) | exact tf and phrases at cutoff | no cache | yes (R219) | 42.5 ms median; 4 MiB cache thrashes (52.8 ms) |
| 2 | source scanning, byte-bounded cache | `bench.SourceArm(cacheable)` | as 1 | 1 ByteCache | yes | cache charges tokens at 48 B/object; 4 MiB is too small for AP |
| 3 | native active-snapshot FTS5 | `round-219/fts5_active.py` | **partial**: unigram retrieval only, no historical snapshot, no phrase counts at a cutoff | FTS5 defaults | yes (R219) | cannot answer the task; top-10 agreement 1.0 on 33 instances/cutoff is not parity |
| 4 | R214 compact TF | `mechanisms.Index` via `bench.CompactArm(kind="tf")` | tf exact; phrases need source verification | charged | yes (R219) | 962,560 B, P95 47,480–51,325 µs |
| 5 | **R214 compact positions** | `bench.CompactArm(kind="pos")`, and `bench_proj.FastCompactArm` (this sprint) | **full**: exact positions, phrases, ranking | charged | yes | the strongest control; its original phrase loop was slow (R224 A3) |
| 6 | R218 temporal events | `temporal_arm.TemporalArm` | tf exact; phrases fall back to source | charged | yes (R219) | 405,504 B; 16.8 ms @4 MiB |
| 7 | R218 temporal checkpoints | same reader, `kind=checkpoints` | as 6 | charged | yes (R219) | replay depth vs storage; no positions |
| 8 | R219 shared transform (E) | `positions.PosIndex(arm="E")` | full | charged (correctly) | yes | 1,056,768 B; 131 ms @4 MiB |
| 9 | R219 term-major chains (J) | `positions.PosIndex(arm="J")` | full | **mis-charged** (A2) | yes | 1,773,568 B; 27.6 ms @4 MiB, effectively uncapped |
| 10 | R179 adjacency filter | `round-179` | rejection only | — | previously | does not transfer to unseen phrases |
| 11 | R193 membership filter | `round-193` | rejection only | — | previously | same |
| 12 | **final proposed architecture (projection P/P2)** | `round-224/proj.py` | full | charged | yes | 1.6 ms @4 MiB; 2.49× control P95 |
| 13 | external compressed index (PISA / FastPFor / Stream VByte) | not present | would match positions | — | **no** | not vendored, no offline build; no codec claim made |
| 14 | Git packfile (source side) | R134 comparison | source reconstruction only | — | previously | not a retrieval index |

## Why these are the right comparators

The task is exact historical phrase retrieval at a cutoff with BM25 ranking. Baselines 3, 10,
11 and 14 cannot answer it end to end; they appear because the brief names them and because
their partial results bound what any index can claim. The load-bearing comparison is 5
(compact positions) — a simple, strong, feature-matched control — with 8 and 9 as the
temporal/positional alternatives this programme built. No baseline was made artificially
slow; the one that was accidentally slow was fixed, which *raises* the bar for the result.
