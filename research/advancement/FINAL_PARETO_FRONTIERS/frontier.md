# Pareto frontiers

Data: `frontier.json` (generated from the committed per-arm result files; every row is one
isolated process). AP: 120 documents, 685 revisions, source archive 1,122,304 B, frozen
workload of 696 instances. Flask docs: 40 documents, 273 revisions, source 323,584 B.

## 1. Storage vs tail latency (AP, 4 MiB cache)

| arm | complete B | vs control | median µs | P95 µs | P95 / control |
|---|---|---|---|---|---|
| `pos_compact_fast` (control) | 2,682,880 | — | 461.3 | 2,040.5 | 1.00 |
| `SL1` | 2,392,064 | −10.84% | 1,067.1 | 3,554.8 | 1.74 |
| `SL4` | 2,236,416 | −16.64% | 1,375.9 | 4,870.7 | 2.39 |
| `SL16` | 2,170,880 | −19.08% | 1,046.6 | 3,645.7 | **1.79** |
| `SL64` | 2,146,304 | −20.00% | 1,360.3 | 4,964.2 | 2.43 |
| `PB` (= R224 arm P) | 2,142,208 | −20.15% | 1,359.0 | 4,535.4 | 2.22 |
| `proj-P` (R224 reader) | 2,142,208 | −20.15% | 1,522.6 | 4,799.2 | 2.35 |
| `P2` (R224, depth-bounded) | 2,039,808 | −23.96% | — | 12,064 | 5.91 |

Pareto-optimal points among these: the control (cheapest latency), `SL16` (best latency among
arms saving ≥19%), and `PB`/`proj-P` (cheapest bytes at the projection's shape). `SL64` is
dominated by `PB` on both axes (4,964 vs 4,535 µs at +4,096 B more). The frontier is
**convex-shaped but does not cross**: no projection point has a lower P95 than the control.

The `SL1` → `SL4` → `SL16` → `SL64` ordering in latency is **not monotone** (`SL4` and `SL64`
are worse than `SL16`), and the run-to-run variation is 12% on P95, so the interior points
should be read as "no better than `SL16`", not as a smooth curve. Storage is exact and
monotone in `k`.

## 2. Latency vs application memory (AP)

| arm | 0 cache median / P95 | 4 MiB median / P95 | speed-up from 4 MiB |
|---|---|---|---|
| `pos_compact_fast` | 2,943.2 / 15,310.9 | 461.3 / 2,040.5 | 6.4× / 7.5× |
| `PB` | 124,968.0 / 434,308.4 | 1,359.0 / 4,535.4 | 92× / 96× |
| `SL1` | 4,650.2 / 17,367.1 | 1,067.1 / 3,554.8 | 4.4× / 4.9× |
| `SL16` | 6,562.2 / 23,351.0 | 1,046.6 / 3,645.7 | 6.3× / 6.4× |

The projection is *more* memory-sensitive than the control (`PB` gains 92× from the cache,
the control 6.4×), and the term-sliced layouts bring that sensitivity back in line with the
control (4–6×). This is the clearest way to see what term slicing changed: it removed the
projection's dependence on a large decoded working set.

## 3. Activation vs storage (per term, AP, zero cache)

| layout | per-term activation median | P95 | max | index B |
|---|---|---|---|---|
| `SL1` | 897.5 | 9,656 | 12,829 | 1,269,760 |
| `SL16` | 10,488 | 20,392 | 22,222 | 1,048,576 |
| `SL64` | 30,499 | 37,211 | 38,807 | 1,024,000 |
| `PB` | 169,264 | 175,975 | 177,571 | 1,019,904 |

Pareto-optimal here: `PB` (cheapest bytes, worst activation), `SL16` (+2.8% bytes for 16×
less activation), `SL1` (+24.5% bytes for 188× less). `SL64` is dominated by `SL16` (+0.4%
bytes for 3× worse activation) and by `PB` on bytes — it is only interesting because it is the
one point that reaches exactly −20.00% complete-archive savings.

## 4. Reconstruction cost (source layer, inherited)

Unchanged from R184/R219 and not re-measured here: the source archive's chain is bounded in
depth and replay per the committed contract; this sprint adds a second dependency edge
(anchor → map → term list) of depth 2 and replay ≤ 1. `r224-contracts-P.json` in
`RAW_RESULTS/ap/` holds the R224 per-term activation and depth measurements for the
un-sliced arm.

## 5. Cross-corpus summary

| corpus | control complete B | best projection saving | at P95 / control | best P95 / control | at saving |
|---|---|---|---|---|---|
| AP | 2,682,880 | −20.15% (`PB`) | 2.22 | 1.74 (`SL1`) | −10.84% |
| Flask docs | 819,200 | −27.00% (`PB`) | 2.37 | 2.06 (`SL1`) | −18.50% |

Both corpora show the same shape: storage savings of 10–27% are available, and the cheapest
tail latency among those points is 1.7–2.1× the control. The brief's Target A (≥20% smaller)
is met at `SL64`/`PB` on AP and at `PB`/`SL16` on Flask; Target B (P95 within 20%) is met by
no point on either corpus.
