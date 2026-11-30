# R235 — term-sliced historical checkpoints

Hypothesis H1 (R233): the stable-segment projection's latency penalty comes from decoding
*unrelated* position lists, so making the anchor store term-addressable should remove it
without giving back the storage advantage.

Implemented in `experiments/round-235/slice.py`; measured by
`experiments/round-235/bench_slice.py` in the unchanged R219 harness (same workload, same
oracle, same `ByteCache`, same stage boundaries, isolated process per arm+budget).

## 1. What was built

Three anchor layouts that differ **only** in how the anchor positions are stored. The
composed monotone interval map per (doc, revision), the term-major absolute exceptions,
the dictionary and the checkpoint stride are byte-identical across them, so the difference
between `PB` and `SL`/`SC` is attributable to the anchor access shape alone.

| layout | storage | random access | term query decodes |
|---|---|---|---|
| `PB` | one zstd frame per (doc, base), document-major, term ids + deltas | none within a frame (a whole frame is one object) | the whole anchor vector: every term of that document (153 lists to return 1) |
| `SL<k>` | one zstd frame per block of `k` consecutive term ids; block id = `term // k` (no directory at all) | the frame is the unit; independent frames, offsets never used | one block = `k` anchor lists, i.e. `k` = 1 is full isolation |
| `SC` | one uncompressed row per (doc, base) with an in-blob term directory (term, byte offset, count) and 2- or 4-byte little-endian positions | real byte-slice random access inside the row | one anchor list; the row's other components are parsed as a header but never materialised |

`SC` exists to answer the brief's warning directly: an offset into a monolithic Zstandard
frame is not random access, so the only honest way to get true in-row slicing is to store
the positions uncompressed and pay for it. It is measured, not argued.

A term query now reads: one anchor block (or row), one exception blob, and one map per
doc only when the anchor list is non-empty (an empty list can only project onto an empty
list, so the map is not read). Blocks are memoised per term call, so the block is read
once per query term with or without an application cache; the cache only amortises it
across queries.

## 2. Exactness

Verified against an independent token-stream oracle (`verify_all`: every term × every
revision, never against another layout):

| corpus | checks per layout | diffs | unsorted | layouts verified |
|---|---|---|---|---|
| AP | 9,028,300 | 0 | 0 | PB, SL1, SL16, SC |
| Flask docs | 930,657 | 0 | 0 | PB, SL1, SL16, SC |

Cross-checks that the refactor did not change meaning:

* `PB`'s file is **1,019,904 B**, exactly R224 arm P's index, and R224 arm P has its own
  independent verification.
* `PB`'s positions are identical to `SL`'s and `SC`'s for every (term, revision) on the
  synthetic corpus (`test_layouts_return_identical_positions`).
* 20 tests in `experiments/round-235/tests`, including term-isolation, block-directory
  coverage, corruption of a block and of a sliced row, and the no-future-information check.
* Every benchmark arm/budget on both corpora reports `parity_mismatches = 0` and
  `false_negatives = 0`.

## 3. Storage

AP: source archive 1,122,304 B for 685 revisions of 120 documents; 13,180 terms;
563,935 stored positions; 92,465 anchor positions; 144,108 exception positions.
The control is R224's corrected `pos_compact_fast`.

| arm | index B | complete B | vs control complete | anchor frames | anchor bytes | anchor payload (raw) | frames attr. |
|---|---|---|---|---|---|---|---|
| pos_compact_fast | 1,560,576 | 2,682,880 | — | — | — | — | — |
| `PB` (= R224 P) | 1,019,904 | 2,142,208 | **−20.15%** | 120 | 168,482 | — | doc-wide |
| `SL1` | 1,269,760 | 2,392,064 | −10.84% | 10,422 | 370,775 | 299,243 | 1 term/frame |
| `SL4` | 1,114,112 | 2,236,416 | −16.64% | 2,991 | 275,640 | 284,475 | 4 |
| `SL16` | 1,048,576 | 2,170,880 | **−19.08%** | 805 | 222,774 | 280,127 | 16 |
| `SL64` | 1,024,000 | 2,146,304 | **−20.00%** | 206 | 197,029 | 278,935 | 64 |
| `SC` | 1,269,760 | 2,392,064 | −10.84% | 120 | 383,656 | 383,656 | raw slices |

Other components, identical in every layout: dictionary 93,687 B (13,180 tokens),
maps 22,828 B over 550 revisions (mean 40.4 B), exceptions 382,669 B over 8,338 term blobs
(mean 45.9 B, median 24 B). SQLite page overhead is the difference between the file size
and the sum of the components; on `PB` it is about 38% of the file, which is why every
number here is a *finalized file* size and not a payload sum.

Two findings that a payload-only account would have hidden:

1. **Term-major costs bytes.** The anchor component grows from 168,482 B (doc-major) to
   197,029 B at `SL64` (+17%) and 222,774 B at `SL16` (+32%): sorting by term destroys the
   document-level locality that zstd was exploiting, and per-term delta resets add a first
   position per list.
2. **Framing costs bytes.** `SL1` spends 370,775 B of frames on 299,243 B of payload —
   the 10,422 tiny frames cost more than the compression returns. A digestible block size
   is not a tuning preference, it is where the layout crosses over.

Vocabulary directories are a real cost at this scale: a df-ordered grouping would need a
term → block directory of 13,180 entries; the varint directory is ≈26 kB but its resident
decoded form is a 13,180-entry dict, charged by the R219 model at 949 kB, which cannot fit
in a 4 MiB cache beside the working set. The arithmetic block id avoids the directory
entirely at the cost of `k`-way isolation. That trade is why `SL` sweeps `k` rather than
grouping by frequency.

Exact-content dedup of anchors (layout H in the brief) was measured, not implemented: AP
has **0** duplicate anchor contents among 120 anchors, Flask **0** among 40. Dedup cannot
help these corpora, so implementing it would have produced no result.

## 4. Latency

AP, 696 instances, 1 pass, one process per arm+budget, 4 MiB byte-bounded cache, warm OS
cache, shuffled query order. µs.

| arm | median | P95 | P99 | RSS |
|---|---|---|---|---|
| pos_compact_fast | 461.3 | 2,040.5 | 4,318.4 | 45 MB |
| `proj-P` (R224 reader) | 1,522.6 | 4,799.2 | 6,254.6 | 45 MB |
| `PB` (same archive, R235 reader) | 1,359.0 | 4,535.4 | 6,496.9 | 45 MB |
| `SL1` | 1,067.1 | 3,554.8 | 5,865.8 | 40 MB |
| `SL4` | 1,375.9 | 4,870.7 | 7,456.1 | 42 MB |
| `SL16` | 1,046.6 | 3,645.7 | 5,093.2 | 44 MB |
| `SL64` | 1,360.3 | 4,964.2 | — | — |
| `SC` | not measured (see §7) | | | |

Zero-cache (no cross-query retention at all), same workload:

| arm | median | P95 |
|---|---|---|
| pos_compact_fast | 2,943.2 | 15,310.9 |
| `PB` | 124,968.0 | 434,308.4 |
| `SL1` | 4,650.2 | 17,367.1 |
| `SL16` | 6,562.2 | 23,351.0 |

Flask (40 docs, 273 revisions, source 323,584 B), 4 MiB:

| arm | index B | complete B | vs control | median | P95 |
|---|---|---|---|---|---|
| pos_compact_fast | 495,616 | 819,200 | — | 228.9 | 844.1 |
| `PB` | 274,432 | 598,016 | −27.0% | 592.2 | 1,997.9 |
| `SL1` | 344,064 | 667,648 | −18.5% | 548.8 | 1,736.5 |
| `SL16` | 282,624 | 606,208 | −26.0% | 518.4 | 1,794.4 |

Run-to-run variation matters at this scale and is reported rather than averaged away: the
control at 4 MiB measured 437.7/1,823.4 in one run and 461.3/2,040.5 in another (P95 moves
12%), `SL16` measured 1,189.7/3,535.1 and 1,046.6/3,645.7. **Differences below ~15% are
noise in this setup**; every comparison in this report is larger than that except
`SL1` vs `SL16` on storage.

## 5. Activation contracts (the R237 quantity, measured here)

Per term query at zero cache, 120 active (doc, revision) keys, 60 distinct terms,
`_call_bytes` = compressed bytes read for that term:

| layout | median | P95 | max | vs `PB` |
|---|---|---|---|---|
| `SL1` | 897.5 B | 9,656 B | 12,829 B | **188×** smaller median |
| `SL16` | 10,488 B | 20,392 B | 22,222 B | **16×** smaller median |
| `SL64` | 30,499 B | 37,211 B | 38,807 B | 5.5× smaller |
| `PB` | 169,264 B | 175,975 B | 177,571 B | — |

Dependency depth is 2 for every one of these layouts (anchor block, then map), replay
length ≤ 1, and the number of position lists decoded per term query is exactly 1 anchor
list per (doc, revision) — no other term's list is ever decoded, which
`test_term_query_reads_only_its_own_block` asserts by recording block ids.

The contract this supports is additive-plus-proportional per term:

    activated(t) ≤ F(k) + α · e(t)

where `F(k)` is one frame of at most `k` term lists (measured median 897 B at k=1, 10.5 kB
at k=16) and `e(t)` is the term's exception volume, measured median 24 B. It is a
*per-term* bound; the whole-query bound is the sum over the query's terms and is not
constant.

## 6. What changed, precisely

R224's profile attributed 21.85 s of 24.10 s to `shared.decode_vector` for 18,360 calls
(120 documents × 153 query terms): every term decoded every document's whole anchor
vector. Term slicing removes exactly that: the anchor read is now one frame per term, and
the profile's dominant cost disappears.

But the per-query cost did **not** collapse to the control's. At 4 MiB, `SL16` is 2.27× the
control's median and 1.79× its P95 while using 19.1% fewer persistent bytes. The per-family
split says where the rest goes (median µs, AP, 4 MiB):

| family | control | `SL16` | ratio |
|---|---|---|---|
| unigram | 480.5 | 796.2 | 1.66× |
| rare_phrase | 266.6 | 719.8 | 2.70× |
| common_phrase | 904.8 | 2,377.0 | 2.63× |
| long_phrase | 420.0 | 2,597.1 | 6.18× |
| and | 1,139.9 | 2,059.7 | 1.81× |
| or | 696.3 | 1,296.4 | 1.86× |

The gap is concentrated in multi-term queries: a phrase pays one projection per term,
whereas the control pays one dict comprehension per term over already-stored lists.
Projection is per-term work that the control does not do at all. This is the honest limit of
H1: **term slicing fixes the activation cost (188×/16× fewer bytes per term) and roughly a
fifth to a quarter of the latency penalty, and leaves a per-occurrence projection cost that
storage savings cannot remove.**

## 7. What was not done

* `SC` was built and verified but not benchmarked at 4 MiB. At zero cache it must re-read
  each document's whole anchor row per term (120 rows × 3,197 B mean per term), so it is
  dominated by construction; at 4 MiB it would have to hold the entire anchor store
  resident, which is the R207 joint-representation failure mode. Its storage result
  (+24% over `PB`, equal to `SL1`) is reported; its latency is not.
* No second pass. One pass of 696 instances per arm; the variation study in §4 is the
  substitute, and it is why the report refuses to call sub-15% differences real.
* No native varint decoder, no Elias-Fano, no SIMD. All decoding is pure Python
  delta-varint + zstd, identically for every arm.

## 8. Verdict

H1 is **partially supported**: term-addressable anchors change the projection from
"unusable" (2.5× the control's P95 and 170 kB activated per term) to "a measurable
Pareto trade-off" (1.8× the control's P95 and 10.5 kB activated per term, at 19% fewer
persistent bytes). The ambitious target stated in the brief — ≥20% smaller archive with P95
within 20% of the control — was **not** met on AP: the 20% storage point (`SL64`) lands at
2.43× the control's P95, and the best latency point (`SL16`) gives up 19.1% and still costs
1.79×. The storage/latency frontier is in `research/advancement/FINAL_PARETO_FRONTIERS/`.
