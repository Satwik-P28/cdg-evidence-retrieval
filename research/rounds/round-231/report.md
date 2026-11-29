# R231 — real-data validation and systems evaluation

Status: **two corpora measured end to end; no genuinely unused corpus was available.**

## Data tiers actually used

| tier | corpus | identity | how used here |
|---|---|---|---|
| 1 | synthetic adversarial corpus (`synth.py`) | generated | correctness only (19 tests) |
| 2 | AP NewsEdits subset, 120 docs / 685 revisions | `experiments/round-207/corpora/ap.sqlite`, sha 698dffee… | development + measurement (every R217–R223 AP number, and this round) |
| 2 | Flask docs, 40 docs / 273 revisions | `flaskdocs.sqlite`, sha 92a3e589… | **cross-corpus replication**, not untouched validation |
| 3 | AP holdout docs 100–119 | 121 revisions, content-disjoint from dev | excluded from claims: it was inside every measured active snapshot (R224) |
| 4 | none | — | no network dataset access in this environment; CPython/BIPs/Git/Kubernetes/Django/Wikipedia revision histories were not present locally and could not be fetched, so no tier-4 claim is made |

## Long histories

R222 built 10/25/50/100/250-revision cohorts synthetically (`out-longhist/longhist.json`,
labelled synthetic). No real corpus in the workspace exceeds 39 revisions. The projection's
depth-bounded behaviour is therefore demonstrated for K=8 on real data and for 250 revisions
only on synthetic documents, which supports a replay-bound statement and not a
retrieval-quality statement.

## Systems battery actually run

For `pos_compact_fast`, `proj-P`, `proj-P2` on AP and `pos_compact_fast`, `proj-P` on Flask:

* complete finalized bytes (`os.stat` after VACUUM), per-table payload ledger;
* isolated-process peak RSS, byte-bounded cache peak and hit rate;
* median / P95 / P99, ten-stage split, per-family medians;
* parity mismatches and false negatives vs source truth (0 on every cell);
* compressed bytes activated and decoded per term query (R227);
* max dependency depth and replay steps.

Not run: 1/16/64 MiB budgets for the new arms (only 0 and 4 MiB); process-accounted I/O vs
warm OS cache separation; compaction and append costs for the projection format (R219's
append experiment covers the source/chain formats only, and the projection's append cost is
unmeasured — recorded as a limitation, not as a number).

## Replication result

| corpus | storage gain vs control | P95 ratio at 4 MiB |
|---|---:|---:|
| AP | −20.1% (P), −23.9% (P2) | 2.49× |
| Flask | −27.0% (P), −30.0% (P2) | 2.18× |

Both directions replicate. The storage gain is larger on the smaller, more revision-dense
corpus; the latency penalty is smaller there. Neither corpus is untouched validation.
