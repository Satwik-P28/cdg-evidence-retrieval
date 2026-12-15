# CDG-COST-002 — exploratory pilot, and why the protocol looks like it does

Status: **exploratory. Not evidence.** This file is written before the protocol
is frozen and before any measured run. Everything here is either a resource
figure or a calibration fact that the protocol's design needed.

Command: `.venv-cost/bin/python research/cdg-cost-002/pilot.py`
Output: `research/cdg-cost-002/results/pilot.json`

## Resources used

| quantity | value |
|---|---:|
| wall clock | 24.2 s |
| user CPU | 4.92 s |
| system CPU | 0.13 s |
| peak RSS (`VmHWM`) | 64.8 MB |
| bytes read (`rchar`) | 10,238,837 |

The work order caps the exploratory pilot at 30 minutes of local CPU unless the
protocol justifies more. This pilot used 5.05 s of CPU, so the cap was not
approached and no justification is needed.

## What it calibrated

Words per revision → the frame size the class really produces, on the merged
`source_mode="cdc", source_frame_size=4096` store and the merged block size
B = 32. Every value below is one measured build, two documents sampled:

| class | words per revision | frame bytes | distinct tokens | blocks | side-car bytes | side-car share |
|---|---:|---:|---:|---:|---:|---:|
| S1 | 250 | 1,153 | — | — | — | — |
| S2 | 1,000 | 4,246 / 4,327 | 382 | 12 | 864 | 20.3% |
| S3 | 4,000 | 15,973 / 15,961 | 937 | 30 | 1,432 | 9.0% |
| S4 | 16,000 | 59,847 / 59,795 | 1,718 | 54 | 2,488 | 4.2% |
| S5 | 64,000 | 230,976 / 230,881 | 1,984 | 63 | 2,884 | 1.2% |

The ladder spans 1.2 KB to 231 KB of frame — two orders of magnitude — and the
side-car share falls from about 20% to about 1.2% across it, which is the same
small-frame effect CDG-SCALE-001 already recorded at 2.7 KB. The share is a
function of frame size in this family, and the protocol therefore keeps the
share as a measured per-class quantity rather than a constant.

## The calibration fact that changed the design

The first probe measured a one-token read at 12.3 ms on the 231 KB frame while
the mean block of that frame decodes in 0.64 ms. The cause is not overhead: token
ids are ordered by first appearance and weighted by a Zipf-like rank, so the
**lowest token ids hold the most positions and the biggest blocks**. A query that
names one frequent token reads a 25 KB block region (11% of the frame); a query
that names one rare token reads about 1 KB.

So "selectivity" cannot be graded by the number of query terms alone. The
protocol therefore grades two families of query and reports measured byte
selectivity θ for every cell:

* `rand*` — token ids drawn uniformly from the frame's distinct ids (a random
  query, mostly the long tail);
* `hot*` — the token ids with the most positions (the head of the distribution);
* `all` — every distinct id in the frame.

That is a design change made on pilot evidence, before the freeze, and it is
recorded here so the measured run cannot be accused of choosing its levels after
seeing its results.

## What the pilot also showed, and is not reported as a result

* The full-frame decode dominates everything: 2.0 ms at 4.2 KB, 106 ms at 231 KB,
  against a warm page-cache read of 10–32 µs for the same bytes. Any cost model
  for this mechanism is a decode model with a small read term.
* The side-car verification call (`_frame_index`, side-car read + digest + header
  parse) costs 50–80 µs and is paid on every read whose in-process index cache is
  cold.
* The merged side-car format reads the frame header and one 44-byte entry per
  binary-search step, and one region per block that holds a requested token. The
  per-block region decode is the mechanism's marginal cost.
