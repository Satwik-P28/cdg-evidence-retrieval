# R253: strong exact controls, index-only and complete archive

Parent `7a49801`. Protocol `PROTOCOL.md`. Code `experiments/round-251/controls251.py`.
Raw `research/round-251/raw/{phasec-controls.json, timing-ap.json}`.
Commands: `run.py phasec --per-class 16` (53.9 s) and `run.py timing --per-class 16
--reps 5` (62.4 s), 529 AP contents, 96 development queries.

## Controls

All arms answer the identical contract over all historical content ids and keep the
identical source archive (`qcodec.pack` of the original bytes per content id) and the
same head-revision df index, so the difference is the positional representation only.
Every arm is exactly correct on every query (6/6 arms).

| arm | complete archive B | index-only B | decompressor output B | median ms/query |
|---|---:|---:|---:|---:|
| coordinate transport (`windows`, k4) | 1,764,121 | **744,630** | see R252 | 3.1203 |
| `gap-comp` | 1,963,428 | 935,473 | 334,128 | 2.8387 |
| `gap-dict` | 2,004,380 | 976,425 | 311,975 | — |
| signed corrections (R165-style) | 2,102,151 | 1,074,196 | 297,840 | 3.8243 |
| native FTS5 (history) | 2,150,259 | 1,122,304 | 0 | **1.2313** |
| R173 blocked (`best`, zstd, b128) | 2,177,676 | 1,149,721 | 187,826 | **0.7670** |
| `gap-dedup` | 2,481,778 | 1,453,823 | 0 | — |

Timing: five paired counterbalanced repetitions, caches cleared before every
repetition, so each run pays reconstruction from serialized state.

## Findings

1. **Coordinate transport is the smallest exact positional representation for a
   temporal archive.** Index-only 744,630 B is 20% below `gap-comp` (935,473) and 35%
   below the R173 blocked index (1,149,721); complete-archive 1,764,121 B is 10% below
   `gap-comp`. The mechanism is the one R252 measured: unchanged regions cost a
   coordinate map of 47 B per revision instead of repeated posting lists.
2. **It does not win latency.** R173 (0.767 ms) and FTS5 (1.231 ms) are 1.7–4× faster.
   Transport is 10% slower than `gap-comp` while being 10% smaller, so it occupies a
   new Pareto point rather than dominating the existing one:
   * R173: 2.18 MB, 0.77 ms (smallest latency, largest storage of the three)
   * `gap-comp`: 1.96 MB, 2.84 ms
   * transport: 1.76 MB, 3.12 ms (smallest storage, slowest of the three).
3. **The R165-style signed representation is genuinely different, and worse.**
   Storing the token text of changed windows (578,741 B) instead of residual postings
   gives 1,074,196 B index-only: more than transport's map+residual (225,634 B) because
   window text is charged twice — once as source, once as correction — which is exactly
   the redundancy R254 tests.
4. **Content-addressing per-term records is a loss** (`gap-dedup` 1,453,823 index-only,
   the largest of all arms): 8-byte content keys plus references cost more than the
   duplicates they remove at this chain length. Recorded as a dominated configuration.
5. **Dictionary compression does not transfer from blobs to postings**
   (`gap-dict` 976,425 vs `gap-comp` 935,473), though it reads 7% fewer decompressor
   bytes.
6. **FTS5's file size is not its index size.** Charged at file size (2,150,259 B) it is
   larger than `gap-comp`, yet it is the second fastest arm; the comparison is a
   complete-archive one, as required.

## Limits

* `median ms/query` is warm in-process latency on one host with two cores. No cold
  device I/O, no page-fault claim, no concurrency.
* `gap-dict` and `gap-dedup` were not timed (dominated on storage, and each would need
  its own repetition budget); their latency is reported as not measured.
* The FTS5 arm indexes a *history* archive (all 529 contents) so it is not directly
  comparable to the single-revision FTS5 number in R250 (462,848 B).
