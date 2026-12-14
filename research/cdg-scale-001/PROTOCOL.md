# CDG-SCALE-001 — protocol, frozen before the run

Status: **frozen**. This file is committed before any measured number exists.
The commit that adds it is the freeze point. The run happens once per size,
after that commit, and no clause below changes afterwards.

Task: CDG-COLD-001 is merged at `e86bc90` (parents `000b276` and `69b4e21`).
This experiment asks one question only: **does the merged partial-read mechanism
hold on much larger, previously unseen corpora?** It is a measurement task. No
product code changes, no new feature, no production change, zero spend.

## 1. What is fixed

* The full read stays the default: every comparison runs
  `Engine(..., frame_read="full")` (the default value) against
  `Engine(..., frame_read="block", frame_block_records=32)`.
* The flag stays off by default. Nothing in the store build sets it.
* Nothing in `cdg/` changes. The scripts under `research/cdg-scale-001/` use the
  merged public and private interfaces only; they add no behaviour.
* The block size is 32 records, the merged default.
* The memory budget is 16,777,216 B (16 MiB), the merged default.
* If the mechanism fails at a size, the failure is recorded in
  `research/cdg-scale-001/REPORT.md`. It is not fixed in this task.
* Earlier negative results stay as they are. This task does not edit any other
  record.

## 2. Corpora

Three sizes, counted in **frames** (distinct content-addressed frame files):
**100, 1,000 and 10,000 frames**.

The corpora are **generated for this protocol** and are not the CDG-EXP-001
survey corpus, not a copy of it, and not a subset of it. `corpus.py` builds them
from a seeded PRNG and a fixed syllable table:

* a vocabulary of 2,000 synthetic words, drawn once from 30 syllables;
* each revision is a 600-word text (about 4,100 source bytes), words chosen with
  a Zipf-like rank weight (weight `1/rank`), so token frequency is skewed; the
  source size is about the merged record's 4,096-byte source frame, so the
  variable this experiment changes is the **number of frames**;
* 10 revisions per document, so N frames = N/10 documents; each revision
  replaces part of the previous text and every revision has its own frame;
* N documents are `doc0001` … and revisions `rev00` … `rev09`;
* 61 queries: 41 single words, 12 adjacent two-word spans and 8 adjacent
  three-word spans taken from the corpus itself, so every query has matches.

The generator checks that all N sources are distinct and the build checks that
the store holds exactly N frame files. If either check fails, the size is
**invalid** and the run stops; that is a protocol failure, not a mechanism
failure, and it is reported as such.

**Frame class, stated in advance.** A 2,000-word vocabulary repeats tokens, so a
600-word revision gives a frame of about 2.8 KB, not the 22.8 KB the merged
record measured for its 4,096-byte sources. The side-car share of frame bytes is
therefore larger here than in the merged record, and this corpus is a
small-frame, many-frame case. `REPORT.md` says so and does not generalise the
storage share to the survey corpus.

**Engineering smoke test, disclosed.** Before this file was committed the two
scripts were run at 20 frames, a size this protocol does not measure, to check
that they execute end to end. No number from that run is a result.

Store: `Engine(source_mode="cdc", source_frame_size=4096)`, one commit
generation, built with the flag off. Side-cars are added afterwards, once, by
`Engine.publish_sidecars(32)` on a writable engine, because a store built without
the flag publishes none.

## 3. Machine, and whether 10,000 frames fit

Measured on this workspace, recorded by the runner in every result file:

* Linux `264wwljp70`, kernel `7.0.0-38-generic`, x86_64;
* 2 vCPUs, 3 GiB RAM, 7.5 GiB free on `/workspace`, 9.8 GiB on `/tmp`;
* CPython 3.12.3, `zstandard==0.25.0`.

**Fit statement, written before the run.** 10,000 frames fit this machine and
the time budget, with these caps, checked by the runner:

| cap | value | what happens if it is hit |
|---|---:|---|
| store bytes on disk | 2.0 GiB | the run stops; that size is a **fit failure**, not a mechanism failure |
| process peak RSS (`VmHWM`) | 1.5 GiB | the same |
| wall clock for one size | 3,400 s | the same |

The largest size that can be finished inside those caps is the largest size this
protocol reports. If 10,000 frames cannot finish, the report says which cap
stopped it and reports the sizes that did finish. Sizes run in ascending order,
so a stop at 10,000 leaves 100 and 1,000 intact.

Why the caps are generous enough: the merged record measured 22,791 B per frame
for 4,096-byte sources, and these sources are about 4,100 bytes, so a
10,000-frame store is expected near 0.4 GiB of frames plus about 9% of side-cars,
well under the 2.0 GiB cap. The mechanism's own accounted memory is capped at
16 MiB by construction, and the build holds the corpus itself, which is about
41 MB of source text at 10,000 frames.

## 4. Commands

Every size runs exactly once, in ascending order, from the project root, with no
edit between runs:

```bash
python3 -m venv .venv-cold
.venv-cold/bin/pip install zstandard==0.25.0

.venv-cold/bin/python research/cdg-scale-001/run.py --frames 100    --out research/cdg-scale-001/results/scale-100.json
.venv-cold/bin/python research/cdg-scale-001/run.py --frames 1000   --out research/cdg-scale-001/results/scale-1000.json
.venv-cold/bin/python research/cdg-scale-001/run.py --frames 10000  --out research/cdg-scale-001/results/scale-10000.json
```

Each command writes one JSON file under `results/`, which is committed as the
authoritative output, and prints the same object to stdout. A size that exceeds a
wall-clock cap is detached (`nohup … &`) with its log in `/tmp/scale-<N>.log`;
the log is reported with the run.

## 5. Design

**Paired, interleaved.** For every sample, a seeded coin (seed `20261214`) picks
which path runs first; the two paths then read the **same query on the same
frame** one after the other. This removes the machine drift the merged record
measured (+6% to +33% between runs) from the comparison.

**Cold and warm.** Cold means both engines' in-memory caches are cleared before
the read (`_frame_cache`, `_frame_index_cache`, `_partial_cache`). The OS page
cache is not dropped: the merged record showed the read bytes cost 21.6 µs warm
and 336.1 µs dropped against a 16 ms parse, so the parse is the subject here.
Warm means the same read immediately repeated with the caches left populated.

**Samples per size:**

| measurement | pairs | how the sample is drawn |
|---|---:|---|
| cold frame read | 60 | seeded shuffle of (query, active frame) cells whose first token occurs in that frame |
| warm frame read | 60 | the same 60 cells, second read of each |
| cold count query | 5 | seeded draw of 5 of the 61 queries, run over the whole active scope (N/10 frames) |
| query equivalence | 488 cells | 61 queries × 8 active revisions drawn by seed |
| publication | 1 | one `publish_sidecars(32)` over the whole store |

**Bootstrap.** 4,000 resamples, percentile 95% interval for the median paired
ratio (survivor / default), seeded with `20261214`. The interval is a decision
input only where §7 says it is.

**Order.** Sizes ascend; within a size the coin decides pair order; no sample is
replaced, and no run is repeated to move a number.

## 6. Metrics

All times are per read, in microseconds; ratios are survivor / default, so a
ratio below 1.0 means the flag is faster.

1. **Cold frame latency** — one frame read for one query's token ids, default
   (`_frame`) against flag (`_partial_postings`), 60 pairs, median ratio with its
   95% interval, pair wins, and both means and p50s.
2. **Warm frame latency** — the second read of the same cell, caches left warm,
   60 pairs, same statistics.
3. **Cold query latency** — `count_phrase(query, Scope.active())` over the whole
   active scope, caches cleared, 5 pairs, median ratio, mean and p50 both sides.
4. **Durable storage overhead** — side-car bytes over frame bytes, side-car
   bytes over durable bytes, and the added bytes in total. Counted from the
   files and from the manifest entries, not estimated.
5. **Accounted memory peak** — the maximum of `partial_memory_used` sampled after
   every flag read in the workload, against the fixed 16,777,216 B budget, plus
   `partial_cache_evictions` and the process `VmHWM` as a check on the accounting
   (a check, not a second budget).
6. **Publication cost** — wall time of one `publish_sidecars(32)` over the whole
   store, in ms total and ms per frame, plus the bytes it wrote and the frames it
   covered.
7. **Query equivalence against the full read** — per (query, revision) cell, the
   count from the flag against the count from the default path, and the token-id
   sequence from `_phrase` on both. The 5 cold-query pairs also compare their
   full-scope results, which costs no extra read.

Also recorded, descriptive only: store build and commit time, frame count, frame
bytes, number of queries with a zero total, and the fallback counter
`partial_full_read_fallbacks`. Before publication the flag must fall back (the
side-cars do not exist yet); that check is recorded separately and the counter is
reset before the measured workload.

## 7. Decision rule, frozen

A size **survives** only if all five clauses hold at that size:

| clause | test |
|---|---|
| S1 equivalence | 488 / 488 cells equal and 61 / 61 token-id sequences equal |
| S2 no fallback | `partial_full_read_fallbacks` is 0 over the whole measured workload, with side-cars published |
| S3 cold frame | median paired ratio < 1.0 **and** its 95% interval upper bound < 1.0 **and** the flag is faster in at least 55 of 60 pairs |
| S4 memory | accounted peak ≤ 16,777,216 B |
| S5 cold query | median paired ratio < 1.0 (5 pairs; the interval is reported but is not a gate) |

**The scale limit** is the largest size that survives. **The survival count** is
the number of sizes that survive, out of three, and it is also reported per
clause (for example "S3 passed at 2 of 3 sizes"). A size that misses one clause
does not survive, even if every other clause passes.

No clause is added, removed or re-thresholded after the run. No subgroup that
this section does not name is analysed. If a size fails, that is the result.

## 8. What this protocol cannot establish

* One machine, one synthetic generator, one frame size class (about 4,100-byte
  sources, about 2.8 KB frames). Token structure is Zipf-like but it is not
  natural language, and the frames are smaller than the merged record's 22.8 KB,
  so the storage share measured here is a small-frame case.
* The flag is exercised on the count path only. `find_matches` and receipts still
  take the full read, as the merged record states.
* The OS page cache is warm in every timing; this is a parse-and-lookup
  measurement, not a storage-device measurement.
* The accounted memory number is the engine's own estimate, not RSS. The merged
  record measured that estimate 1.56× low on one workload and high on another.
  `VmHWM` is reported next to it for that reason.
* Nothing here is a merge review and nothing here is called accepted.
