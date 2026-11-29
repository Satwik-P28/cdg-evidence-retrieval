# R217 — Benchmark audit, physical budgets and strong controls

## 1. What the audit found wrong

| # | R213–R216 weakness | Correction in R217 |
|---|---|---|
| 1 | The "+5%" budget was a payload estimate; the real archive grew 24.8% | `budget.py` bisects the admission parameter, builds, finalizes (`VACUUM`) and measures the file. A point over its cap is infeasible, never reported |
| 2 | No minimum-size floor: an "empty" index could be called a budget point | Every cap below the measured floor is reported as **infeasible** with the floor size |
| 3 | Separate index databases were assumed cheap | Integrated vs separate comparison; the difference is one database's fixed overhead |
| 4 | The baseline was the uncached source scan | A bounded cross-query decoded-revision cache is now the control (N27) |
| 5 | FTS5 used MATCH for candidates and reconstructed counts | A native `bm25()` ranking arm over an active snapshot, with setup charged separately |
| 6 | 75 query instances per corpus | 696 frozen instances per corpus, seven families, paired across cutoffs, shuffled, three repeats |
| 7 | R216 "unseen" data was assumed disjoint | Content-hash comparison (`overlap.py`); it is **not** disjoint |

## 2. Physical budget ledger

AP source archive: 1,122,304 bytes. Minimum non-empty index: **36,864 bytes** (44.3% of its
own file is page overhead).

| cap | cap bytes | largest admitted | premium | feasible |
|---|---:|---:|---:|---|
| 5% | 56,115 | 53,248 | 4.7% | yes |
| 10% | 112,230 | 106,496 | 9.5% | yes |
| 20% | 224,460 | 217,088 | 19.3% | yes |
| 40% | 448,921 | 446,464 | 39.8% | yes |
| 60% | 673,382 | 667,648 | 59.5% | yes |
| 100% | 1,122,304 | 909,312 | 81.0% | yes |

Flask source archive: 323,584 bytes. Minimum non-empty index: 36,864 bytes.

| cap | cap bytes | largest admitted | feasible |
|---|---:|---:|---|
| 5% | 16,179 | — | **no non-empty index fits** |
| 10% | 32,358 | — | **no non-empty index fits** |
| 20% | 64,716 | 61,440 | yes |
| 40% | 129,433 | 126,976 | yes |
| 60% | 194,150 | 192,512 | yes |
| 100% | 323,584 | 270,336 | yes |

**Integrated vs separate**, same index, same rows, AP: separate database 909,312 bytes;
source + separate = 2,031,616; one integrated database = 2,002,944. The saving is
**28,672 bytes** — one database's fixed overhead. The 5% floor is therefore architectural,
not a property of postings.

## 3. Frozen workload

`frozen/workload-{ap,flaskdocs}.json`: 116 queries × (3 cutoffs + 3 repeats) = **696
instances** per corpus, seven families (unigram, rare phrase, common phrase, long phrase,
AND, OR, absent), shuffled with seed 217, paired plans recorded per query, commit hash in
the file. `workload.check()` rejects a set that is short, unpaired, or has an empty family;
the AP and Flask sets pass with no problems.

## 4. Strong controls (696 instances, first pass, warm cache)

### AP NewsEdits subset (source 1,122,304)

| arm | complete bytes | premium | median | P95 | P99 | parity | FN |
|---|---:|---:|---:|---:|---:|---|---:|
| source, cold cache | 1,122,304 | 0% | 43,658 µs | 72,487 µs | 88,031 µs | ✓ | 0 |
| **source, bounded cross-query cache** | 1,122,304 | 0% | **3,274 µs** | **5,399 µs** | 9,176 µs | ✓ | 0 |
| selective 5% (physical) | 1,175,552 | 4.7% | 40,824 µs | 49,540 µs | 59,720 µs | ✓ | 0 |
| selective 10% | 1,228,800 | 9.5% | 39,575 µs | 42,456 µs | 44,558 µs | ✓ | 0 |
| temporal events | 1,527,808 | 36.1% | 603 µs | 40,935 µs | 43,702 µs | ✓ | 0 |
| temporal adaptive | 1,548,288 | 38.0% | 565 µs | 39,937 µs | 42,050 µs | ✓ | 0 |
| temporal checkpoints | 1,585,152 | 41.2% | 596 µs | 40,727 µs | 42,530 µs | ✓ | 0 |
| anchor membership | 1,662,976 | 48.2% | 11,870 µs | 52,626 µs | 74,081 µs | ✓ | 0 |
| temporal runs | 1,867,776 | 66.4% | 887 µs | 42,383 µs | 48,524 µs | ✓ | 0 |
| temporal independent | 2,048,000 | 82.5% | 515 µs | 40,884 µs | 48,817 µs | ✓ | 0 |
| compact TF | 2,084,864 | 85.8% | 996 µs | 53,107 µs | 67,793 µs | ✓ | 0 |
| compact positions | 2,682,880 | 139.1% | 2,188 µs | 12,463 µs | 16,901 µs | ✓ | 0 |
| TF + positions | 3,645,440 | 224.8% | 909 µs | 11,191 µs | 14,203 µs | ✓ | 0 |
| native FTS5 bm25 (unigrams) | 6,348,800 | 465.7% | 184 µs | 247 µs | 281 µs | — | — |

### Flask docs (source 323,584)

| arm | complete bytes | premium | median | P95 | parity |
|---|---:|---:|---:|---:|---|
| source, cold | 323,584 | 0% | 12,944 µs | 13,492 µs | ✓ |
| **source, cached** | 323,584 | 0% | **1,111 µs** | **2,261 µs** | ✓ |
| temporal events | 446,464 | 38.0% | 503 µs | 13,187 µs | ✓ |
| temporal adaptive | 466,944 | 44.3% | 507 µs | 13,209 µs | ✓ |
| temporal checkpoints | 475,136 | 46.8% | 485 µs | 12,877 µs | ✓ |
| temporal runs | 540,672 | 67.1% | 661 µs | 14,595 µs | ✓ |
| temporal independent | 614,400 | 89.9% | 515 µs | 14,575 µs | ✓ |
| compact TF | 622,592 | 92.4% | 748 µs | 13,779 µs | ✓ |
| compact positions | 819,200 | 153.2% | 916 µs | 4,393 µs | ✓ |
| TF + positions | 1,118,208 | 245.6% | 356 µs | 4,355 µs | ✓ |
| native FTS5 bm25 (unigrams) | 2,314,240 | 615.2% | 92 µs | 120 µs | — |

FTS5 native ranking agrees with the oracle top-10 on **100%** of unigram instances on both
corpora, so the token stream matches even though SQLite's idf differs; the arm is reported
as a performance control, not a parity arm.

## 5. What the corrected benchmark changes

1. **Caching, not indexing, is the strongest latency control at small scale.** A 4,096-entry
   cross-query decoded-revision cache takes AP from 43.7 ms to 3.3 ms median and 72.5 ms to
   5.4 ms P95 with zero index bytes. At 120 active documents the working set fits in memory,
   so any index that costs storage must justify itself against *this* arm.
2. **The phrase-verification tail is the whole problem.** Every TF-only structure has P95
   ≈ 40 ms (AP) / 13 ms (Flask); every positional structure has P95 ≈ 11 ms / 4.4 ms.
   R218's temporal encodings cut storage by half while leaving that tail untouched.
3. **A 5% budget is nearly useless at this scale.** At the physical 5% cap the median
   improves 6.5% on AP and cannot exist at all on Flask.
4. **R215's budget points were overstated.** Its +5% point was +24.8%; the honest +5% point
   is 53,248 bytes and performs far worse than R215 reported.

## 6. Target assessment (R217/R218 evidence only)

| target | result |
|---|---|
| A: 2× lower P95 than the optimized source scan at ≤50% premium | **not met.** The optimized scan's AP P95 is 5,399 µs; nothing at ≤50% premium comes within 2× (temporal arms sit at ~40 ms). Only positional arms at ≥139% premium get to 11–12 ms, still not 2× better |
| B: 15% smaller than the strongest feature-matched positional control | **not established.** The temporal arms carry no positions, so they are not feature-matched; a temporal positional arm is R219 |
| C: temporal sharing reduces posting size beyond ordinary compression | **met.** Events −56.2%, adaptive −54.0%, checkpoints −50.0%, runs −19.5% against independent postings (AP); −57.7% / −50.7% / −47.9% / −25.3% on Flask |
| D: improves on genuinely unseen histories | **not claimed.** The R216 corpus shares 2 documents and 14 revisions with development (Jaccard 0.0054), so it is not disjoint |

## 7. Limitations

* Warm OS cache; no page-cache drop; nothing is physical cold I/O.
* Single process, no concurrency; latency excludes the oracle verification work.
* The corpora expose three distinct cutoffs (revision ordinals, not timestamps).
* FTS5 is measured on unigram instances only, because phrase scoring is not comparable.
* The cross-query cache is byte-unbounded in entries (4,096 revisions) but does not measure
  its own memory as a storage cost; RSS is reported for the run (204 MB AP, 79 MB Flask).

## Checks

```
PYTHONPATH=experiments/round-217:experiments/round-214:experiments/round-213:experiments/round-212 \
  python -m pytest -q experiments/round-217/tests   # 7 passed, 1 skipped on the tiny fixture
```
