# Strong baseline results

## 1. Which baselines are feature-matched, and which are not

The claim under test is: *exact historical BM25 ranking plus exact overlapping phrase
frequencies at an arbitrary cutoff, over an archive that stores every revision of every
document, within a bounded persistent-storage footprint and a bounded application cache.*

A baseline is feature-matched only if it also answers all of that. The table records what each
arm can actually do, because comparing a subsystem with a complete system is the error the
brief warns about.

| arm | stores all revisions | exact BM25 at cutoff | exact phrase frequency | positional | body available |
|---|---|---|---|---|---|
| `source_cold` / `source_lru` (R219) | yes (bounded causal source) | yes (scans source) | yes | n/a | yes |
| `pos_compact_fast` (R214 storage + R224 fix) | yes | yes | yes | yes | via source archive |
| `tf_compact` | yes | yes | **no** | no | via source |
| `temporal-*` (R218) | yes | yes | **no** | no | via source |
| `proj-P` / `PB` (R224/R235) | yes | yes | yes | projected | via source |
| `SL*`, `SC` (R235) | yes | yes | yes | projected | via source |
| FTS5 over active snapshots | **snapshots only** | per-snapshot | yes | yes | n/a |
| PISA / Lucene / xDelta / WikECD | not executable offline | — | — | — | — |

Only `pos_compact_fast` and the projection family are feature-matched to the claim, and they
share the *same source archive* (so the source bytes cancel in the complete-archive
comparison). That is the comparison this sprint reports.

## 2. Implementation identities

| arm | implementation | storage | index bytes | decoder |
|---|---|---|---|---|
| `pos_compact_fast` | `experiments/round-214` compact positions + R224 `FastCompactArm` fix | `experiments/round-214/out-ap/index-pos_compact.sqlite` | 1,560,576 | delta-varint + zstd, Python |
| `proj-P` | R224 `proj.py` arm P, R224 reader | `experiments/round-224/out-ap/k8/proj-P.sqlite` | 1,019,904 | same |
| `PB` | R235 `slice.py` layout PB (re-implementation of arm P) | `experiments/round-235/out-ap/slice-PB.sqlite` | 1,019,904 | same |
| `SL1/4/16/64` | R235 `slice.py`, arithmetic blocks | `experiments/round-235/out-ap/slice-SL*.sqlite` | 1,024,000–1,269,760 | same |
| `SC` | R235 `slice.py`, raw slices + in-row directory | `experiments/round-235/out-ap/slice-SC.sqlite` | 1,269,760 | same, no compression |
| `P2` | R224 `proj.py` arm P2 (depth-bounded) | `experiments/round-224/out-ap/k8/proj-P2.sqlite` | 917,504 | same |

The baseline is given its *best* implementation, as R224 required: `FastCompactArm` removes
the avoidable per-candidate `set()` rebuild, and the compact arm caches decoded posting lists
under the same byte-bounded LRU as the projection (charge 8 B per position).

**Fairness caveat that must travel with every number**: the projection arms precompute the
interval `starts` array when a map is decoded, and skip the map when the anchor list is empty.
Both are decoder-side optimisations that the control cannot use (it has no maps), and both
are applied identically to `PB`, `SL*` and `SC`. The R224 reader without them measured
1,522.6/4,799.2 µs; the R235 reader measures 1,359.0/4,535.4 µs on the same archive — i.e.
about 9% of the projection's improvement in this report is decoder work, not layout work. The
layout-only comparison is `PB` → `SL*` (both through the R235 reader).

## 3. Results (AP, 696 instances, 4 MiB cache, 1 pass, isolated processes)

| arm | index B | complete B | vs control | median µs | P95 µs | P99 µs | parity | FN |
|---|---|---|---|---|---|---|---|---|
| `pos_compact_fast` | 1,560,576 | 2,682,880 | — | 461.3 | 2,040.5 | 4,318.4 | 0 | 0 |
| `proj-P` (R224 reader) | 1,019,904 | 2,142,208 | −20.15% | 1,522.6 | 4,799.2 | 6,254.6 | 0 | 0 |
| `PB` (R235 reader) | 1,019,904 | 2,142,208 | −20.15% | 1,359.0 | 4,535.4 | 6,496.9 | 0 | 0 |
| `SL1` | 1,269,760 | 2,392,064 | −10.84% | 1,067.1 | 3,554.8 | 5,560.6 | 0 | 0 |
| `SL4` | 1,114,112 | 2,236,416 | −16.64% | 1,375.9 | 4,870.7 | 7,456.1 | 0 | 0 |
| `SL16` | 1,048,576 | 2,170,880 | −19.08% | 1,046.6 | 3,645.7 | 5,448.0 | 0 | 0 |
| `SL64` | 1,024,000 | 2,146,304 | −20.00% | 1,360.3 | 4,964.2 | — | 0 | 0 |
| `proj-P2` (R224) | 917,504 | 2,039,808 | −23.96% | — | 12,064 | — | 0 | 0 |

`parity` = instances whose ranked output differs from the frozen oracle;
`FN` = phrases where the arm missed a document the source-level ground truth contains.
Both are zero for every arm, so no arm is trading exactness for speed.

Zero-cache (no cross-query state), same workload:

| arm | median µs | P95 µs |
|---|---|---|
| `pos_compact_fast` | 2,943.2 | 15,310.9 |
| `PB` | 124,968.0 | 434,308.4 |
| `SL1` | 4,650.2 | 17,367.1 |
| `SL16` | 6,562.2 | 23,351.0 |

## 4. Per-query-family comparison (median µs, 4 MiB)

| family | samples | control | `SL16` | ratio |
|---|---|---|---|---|
| unigram | 192 | 480.5 | 796.2 | 1.66× |
| rare_phrase | 144 | 266.6 | 719.8 | 2.70× |
| common_phrase | 144 | 904.8 | 2,377.0 | 2.63× |
| long_phrase | 144 | 420.0 | 2,597.1 | 6.18× |
| and | 24 | 1,139.9 | 2,059.7 | 1.81× |
| or | 24 | 696.3 | 1,296.4 | 1.86× |
| absent | 24 | 967.4 | 1,030.2 | 1.07× |

## 5. External systems

None was executed. PISA, Lucene, xdelta3, WikECD, FastPFor, Stream VByte and CRoaring are
not vendored and cannot be built offline in this environment. Consequently:

* no claim of superiority over any external system;
* no byte comparison against a real compressed-index codec (the projection's numbers are a
  lower bound on what a codec-aware implementation would achieve — delta-varint + zstd is
  not competitive with EF/PFor at equal access granularity);
* no comparison against a native Git packfile for the source layer, which the ACMSE evidence
  already contains and which this sprint does not re-derive.

The only comparator here is the project's own compact positional control, which is internally
the strongest feature-matched baseline and is given the corrected implementation.

## 6. Run-to-run variation (why no claim rests on small differences)

Two independent runs of the same arm and budget differ by up to 12% on P95:

| arm@4MiB | run 1 median/P95 | run 2 median/P95 |
|---|---|---|
| `pos_compact_fast` | 437.7 / 1,823.4 | 461.3 / 2,040.5 |
| `SL16` | 1,189.7 / 3,535.1 | 1,046.6 / 3,645.7 |
| `PB` vs `proj-P` (same archive) | 1,359.0 / 4,535.4 | 1,522.6 / 4,799.2 |

Every headline in this report is a difference larger than 20%, or is a byte count (exact, not
noisy). The `SL1` vs `SL4` ordering is *not* stable and is not used as a claim.
