# R215 — The measured storage/latency frontier

Frontiers are computed from stored measurements, never asserted. A configuration is on a
frontier only when no measured configuration stores fewer bytes at no higher latency.
`complete` = source archive + index file, both measured with `os.stat`. Latency is the
first pass over 75 frozen instances per corpus, on a warm OS cache.

## AP NewsEdits subset (source 1,122,304 bytes; full positional 19,927,040)

| Configuration | complete bytes | vs source | median | P95 | decoded/query |
|---|---:|---:|---:|---:|---:|
| source only (A) | 1,122,304 | — | 41,828 µs | 81,364 µs | 913 KB |
| rare-term presence, +5% budget | 1,400,832 | +24.8% | 40,773 µs | 46,453 µs | 913 KB |
| rare-term presence, +10% | 1,544,192 | +37.6% | 38,132 µs | 55,645 µs | 913 KB |
| anchor-relative membership | 1,662,976 | +48.2% | 2,367 µs | 45,042 µs | 49 KB |
| Bloom, 8 bits/term | 1,744,896 | +55.5% | 8,404 µs | 46,291 µs | 155 KB |
| rare-term presence, +40% | 1,937,408 | +72.6% | 36,161 µs | 40,848 µs | 913 KB |
| revision presence postings | 2,031,616 | +81.0% | 2,134 µs | 43,701 µs | 49 KB |
| hybrid TF k=200 | 2,060,288 | +83.6% | 1,123 µs | 40,932 µs | 3 KB |
| hybrid TF k=800 | 2,068,480 | +84.3% | 1,121 µs | 41,062 µs | 3 KB |
| **compact TF postings** | 2,084,864 | +85.8% | **611 µs** | 43,476 µs | 0 |
| compact positions | 2,682,880 | +139.1% | 4,100 µs | **17,462 µs** | 0 |
| fragment presence | 3,096,576 | +175.9% | 7,932 µs | 60,685 µs | 49 KB |
| anchor + positions | 3,223,552 | +187.2% | 5,742 µs | 56,390 µs | 0 |
| TF + positions | 3,645,440 | +224.8% | 602 µs | 27,310 µs | 0 |
| row-store TF (R213 D) | 4,055,040 | +261.3% | 437 µs | 46,677 µs | 0 |
| full positional (R213 E) | 19,927,040 | +1675.6% | 3,303 µs | 13,090 µs | 0 |

Median frontier: A → rare-05 → rare-10 → anchor_delta → hybrid-k0 → hybrid-k200 →
hybrid-k800 → tf_compact → tf+pos → row-store TF.
P95 frontier: A → rare-05 → anchor_delta → rare-40 → compact positions → full positional.

## Flask docs (source 323,584 bytes; full positional 7,319,552)

| Configuration | complete bytes | vs source | median | P95 |
|---|---:|---:|---:|---:|
| source only | 323,584 | — | 16,046 µs | 29,805 µs |
| rare-term presence, +5% | 417,792 | +29.1% | 12,858 µs | 14,479 µs |
| anchor-relative membership | 487,424 | +50.6% | 4,423 µs | 14,195 µs |
| hybrid TF k=800 | 614,400 | +89.9% | 536 µs | 13,226 µs |
| compact TF | 622,592 | +92.4% | 466 µs | 14,818 µs |
| compact positions | 819,200 | +153.2% | 1,901 µs | 4,497 µs |
| **TF + positions** | 1,118,208 | +245.6% | 536 µs | **4,740 µs** |
| row-store TF | 1,220,608 | +277.2% | 232 µs | 13,287 µs |
| full positional | 7,319,552 | +2162.0% | 1,228 µs | 5,509 µs |

On Flask, `TF + positions` (1.12 MB) **dominates the full positional archive**: 6.5× smaller,
2.3× faster at the median and 1.16× faster at P95. On AP it is 5.5× smaller and 5.5× faster
at the median, but its P95 (27.3 ms) is worse than full positional (13.1 ms).

## Targets, assessed honestly

1. **"2× lower P95 than the optimized source-only scan at a modest storage premium."**
   Not met at a small premium. The +5% rare-term index achieves 81.4 → 46.5 ms (1.75×) at
   +24.8%. A 2× P95 win appears at +139% (compact positions: 17.5 ms) or +1676% (full
   positional: 13.1 ms). The target is met only at a premium that is not modest.
2. **"10% smaller complete archive than a feature-matched positional baseline at a
   defensible latency cost."** Met against the row-store TF baseline: compact TF is 48.6%
   smaller (2.08 MB vs 4.06 MB) at 1.4× the median latency and the same P95. Against the
   full positional baseline it is 89.5% smaller and *faster at the median*, but its P95 is
   3.3× worse, so that comparison is a trade-off, not dominance.
3. **"Better measured trade-offs than the strongest R179 and R193 alternatives."** Not
   established. Those rounds' archives use different corpora, query plans and scoring
   contracts; no matched re-run was performed, so no comparison is claimed.

## What the frontier says

* The minimal sufficient index for this contract is **not** a full positional index. Compact
  TF postings, at 86–92% premium, dominate the source scan by 40–70× at the median and are
  half the size of an equivalent row store.
* The P95 tail is set by *phrase verification*, not by unigram lookup. Only position
  structures (or exact adjacency structures) remove it, and they cost 139–153% premium.
* The 5–40% budget region cannot hold an exact term-frequency index. It holds a rare-term
  filter that improves the tail but not the median.
* Nothing in the joint/independent/selective representation family appears on either
  frontier: all three are dominated by the plain source archive plus one cheap index.

## Limitations

* 75 instances per corpus (23 queries × 3 cutoffs + repeats); quantiles are descriptive.
* Warm OS cache; no physical cold-I/O claim.
* No page-cache dropping, no concurrent load, single process per corpus.
* Query families are frozen from the corpus, not sampled from a real workload.
