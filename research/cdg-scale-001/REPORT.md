# CDG-SCALE-001 — the merged partial-read mechanism at 100, 1,000 and 10,000 frames

Status: **measured, not accepted.** Branch `research/cdg-scale-001`, base
`e86bc90` (the merge of CDG-COLD-001), draft PR open. The protocol in
`PROTOCOL.md` was frozen at `74500da` before the first measured run. This report
changes no product code and keeps every earlier negative result untouched.

Markers: **LOCAL** means measured on the machine named in §2 during this task.
**PUBLISHED** means committed and pushed on this branch. Nothing here is
**REVIEWED** or **ACCEPTED**.

## 1. Result in one paragraph

The mechanism held at all three sizes. On corpora of 100, 1,000 and 10,000
frames that it had never seen, every equivalence cell matched the full read
(488 / 488 at each size, 61 / 61 token sequences), no published side-car fell
back to the full read, and the flag stayed faster on the cold path in every
size: paired median cold-frame ratio **0.1484 / 0.1803 / 0.1549** with the 95%
interval below 0.19 at each size, and paired median cold-query ratio
**0.1784 / 0.1781 / 0.1671**. The survival count is **3 of 3 sizes** and **5 of
5 clauses at every size**. Durable overhead stayed flat at **20.2% of frame
bytes**, accounted memory peaked at **982,976 B of the 16 MiB budget** at 10,000
frames, and publication cost **3.58–3.92 ms per frame** at every size. The
mechanism did not fail anywhere, so this task has no failure to record. The
largest tested size is 10,000 frames; that is not a ceiling.

## 2. What was run, where, and how

* Machine: Linux `264wwljp70`, kernel `7.0.0-38-generic`, x86_64, 2 vCPUs,
  3 GiB RAM, CPython 3.12.3, `zstandard==0.25.0`.
* Corpora: **generated for this protocol** by `corpus.py` — a 2,000-word
  synthetic vocabulary, Zipf-like rank weights, 600-word revisions (about 3,650
  source bytes on average), 10 revisions per document, so N frames = N/10
  documents and N/10 active frames. This is not the survey corpus, not a copy of
  it and not a subset of it. Every source is distinct and every store was checked
  to hold exactly N frame files.
* Store: `Engine(source_mode="cdc", source_frame_size=4096)`, one commit
  generation, built with the flag off; side-cars added once afterwards by
  `Engine.publish_sidecars(32)`; reads by two read-only engines on the same
  store, one default (`frame_read="full"`) and one flagged
  (`frame_read="block"`, `frame_block_records=32`,
  `frame_read_memory_bytes=16 MiB`).
* Design: paired and interleaved (seeded coin, seed `20261214`), caches cleared
  before each cold read, 60 cold-frame pairs, 60 warm-frame pairs, 5 cold-query
  pairs, 488 equivalence cells, 4,000 bootstrap resamples. Exactly the protocol.
* One run per size, ascending, no re-run. Commands in §8.

## 3. Corpus, cost and storage, per size

| frames | documents | active frames | frame bytes | side-car bytes | side-car / frame bytes | durable bytes | store with side-cars | build: add + commit | publication (whole store) | per frame |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 10 | 10 | 274,387 | 55,464 | **20.21%** | 522,941 | 578,405 | 888 ms + 6.1 ms | 392 ms | 3.92 ms |
| 1,000 | 100 | 100 | 2,731,014 | 552,572 | **20.23%** | 5,087,809 | 5,640,381 | 8,810 ms + 12.1 ms | 3,589 ms | 3.59 ms |
| 10,000 | 1,000 | 1,000 | 27,312,509 | 5,519,164 | **20.21%** | 50,778,170 | 56,297,334 | 112,253 ms + 93.0 ms | 35,808 ms | 3.58 ms |

The overhead share is flat to within 0.02 percentage points across a 100×
growth in frame count, and publication time is linear in frames at a constant
3.58–3.92 ms per frame. The 10,000-frame store is 56 MB, not a large store; the
cost per frame is the number to read here.

The **20.2%** share is higher than the 9.4% the merged record measured, because
these frames are 2.7 KB while the record's were 22.8 KB. The side-car has a
fixed per-frame part (a 112-byte header and one 44-byte entry per block) that a
small frame cannot amortise. It does not follow that the survey corpus would pay
20%: the record measured 9.4% at 22.8 KB. See §6.

## 4. Latency, per size (paired, per read, µs)

| frames | pairs | default cold frame mean / p50 | flag cold frame mean / p50 | median ratio | 95% CI | flag faster |
|---:|---:|---:|---:|---:|---|---:|
| 100 | 60 | 2,244.4 / 2,284.0 | 361.4 / 350.8 | **0.1484** | [0.1334, 0.1745] | 60 / 60 |
| 1,000 | 60 | 1,763.2 / 1,757.5 | 280.5 / 318.2 | **0.1803** | [0.1265, 0.1866] | 60 / 60 |
| 10,000 | 60 | 2,217.6 / 1,785.9 | 522.0 / 323.8 | **0.1549** | [0.1263, 0.1830] | 59 / 60 |

One pair at 10,000 went the other way; the default arm also has a slow tail there
(mean 2,217.6 against p50 1,785.9 µs). The median ratio and its interval do not
depend on that one pair.

Warm frame read — the same cell read a second time with the caches warm:

| frames | default p50 | flag p50 | median ratio | 95% CI | flag faster |
|---:|---:|---:|---:|---|---:|
| 100 | 0.84 | 1.77 | 1.988 | [1.826, 2.471] | 1 / 60 |
| 1,000 | 0.61 | 1.49 | 2.483 | [2.230, 2.966] | 0 / 60 |
| 10,000 | 0.64 | 1.54 | 2.322 | [2.110, 2.509] | 0 / 60 |

The flag is about 2–2.5× slower on a warm frame read, as the merged record
already said. It is a cold-path mechanism at every size.

Cold count query over the whole active scope (N/10 frames), caches cleared:

| frames | active frames | pairs | default mean / p50 | flag mean / p50 | median ratio | 95% CI | flag faster |
|---:|---:|---:|---:|---:|---:|---|---:|
| 100 | 10 | 5 | 18,058 / 17,841 | 3,043 / 3,139 | **0.1784** | [0.0971, 0.2239] | 5 / 5 |
| 1,000 | 100 | 5 | 199,362 / 202,584 | 34,110 / 36,086 | **0.1781** | [0.0972, 0.2349] | 5 / 5 |
| 10,000 | 1,000 | 5 | 2,167,637 / 2,139,964 | 357,850 / 367,922 | **0.1671** | [0.1166, 0.2342] | 5 / 5 |

Both arms grow with the active scope: 2,168 µs per active frame for the default
path and 358 µs for the flag at 10,000 frames. The ratio is what stays stable,
not the time. Five pairs make the interval on this row descriptive; the protocol
says so and does not use it as a gate. The five full-scope results also agreed
exactly at every size (5 / 5).

## 5. Equivalence, fallback, memory, survival

Equivalence against the full read, per size:

| frames | cells compared | cells equal | of which with a hit | token sequences equal | fallbacks during workload | pre-publication fallback | answer equal |
|---:|---:|---:|---:|---:|---:|---:|---|
| 100 | 488 | **488** | 211 | **61 / 61** | **0** | 10 of 10 active frames | yes |
| 1,000 | 488 | **488** | 183 | **61 / 61** | **0** | 100 of 100 | yes |
| 10,000 | 488 | **488** | 191 | **61 / 61** | **0** | 1,000 of 1,000 | yes |

Before the side-cars were published, the flagged reader took the full read once
per active frame and answered the same number as the default path. The fallback
contract still works at 10,000 frames. After publication no query fell back.

Memory, against the fixed 16,777,216 B budget:

| frames | accounted peak | share of budget | evictions | parsed indexes cached | posting lists cached | process `VmHWM` |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 105,516 B | 0.63% | 0 | 10 | 10 | 32.4 MB |
| 1,000 | 125,852 B | 0.75% | 180 | 64 | 100 | 57.0 MB |
| 10,000 | **982,976 B** | **5.86%** | 4,680 | 64 | 1,000 | 255.4 MB |

Accounted memory grew 9.3× while the corpus grew 100×, and it stayed far below
the budget. **The 16 MiB byte budget was never the binding limit here.** What
bound the caches was their entry caps: 64 parsed indexes and 4,096 decoded
posting lists, so evictions rose to 4,680 at 10,000 frames while the byte cap was
not reached. `VmHWM` is process-wide and includes the corpus, the manifest and
allocator slack; it is a check on the accounting, not a second budget.

Survival counts, by the frozen rule (§7 of the protocol):

| clause | 100 frames | 1,000 frames | 10,000 frames | pass count |
|---|---|---|---|---:|
| S1 equivalence (488/488, 61/61) | pass | pass | pass | **3 / 3** |
| S2 no fallback | pass | pass | pass | **3 / 3** |
| S3 cold frame (ratio < 1, CI upper < 1, ≥ 55/60 wins) | pass | pass | pass | **3 / 3** |
| S4 memory (peak ≤ 16 MiB) | pass | pass | pass | **3 / 3** |
| S5 cold query (median ratio < 1) | pass | pass | pass | **3 / 3** |
| **size survives** | **yes** | **yes** | **yes** | **3 / 3** |

## 6. What generalises, and what does not

**What this supports beyond one corpus.**

* The cold-frame paired win does not decay with frame count: median ratios
  0.148, 0.180 and 0.155 at 100, 1,000 and 10,000 frames, every interval below
  0.19. The flag stayed 5.5× to 6.7× faster per cold frame at each size.
* Query equivalence held at every size, on 488 cells and 61 token sequences per
  size, with zero mismatches and zero fallbacks once the side-cars were
  published.
* The durable overhead is a constant fraction of frame bytes in this corpus
  class: 20.21%, 20.23%, 20.21%.
* Publication is linear and predictable: 3.92, 3.59 and 3.58 ms per frame, and
  35.8 s for 10,000 frames in one call.
* The memory stayed bounded and small while the corpus grew 100×. The flag's
  memory does not grow with the store; it grows to its entry caps.

**What this does not support.**

1. **The 20.2% storage share is a small-frame number.** These frames are 2.7 KB;
   the merged record's were 22.8 KB and paid 9.4%. Do not quote 20.2% as the
   survey corpus's cost.
2. **The cold-query time is not flat.** At 10,000 frames a cold query over the
   1,000 active frames took 2.17 s on the default path and 0.36 s on the flag.
   Both grow with the scope; the 6× ratio is the result, not the 0.36 s.
3. **The warm path still loses.** The flag was 2.0–2.5× slower on a warm frame
   read at every size. Nothing here changes the cold-path-only status.
4. **One machine, one generator, one block size.** B=32 only; a different block
   size was not measured; block selection is still not built.
5. **The page cache was warm.** Cold means in-memory caches cleared, not storage
   cold. A storage-device measurement would add read latency the parse hides.
6. **The byte budget was not exercised.** The peak was 5.86% of 16 MiB at
   10,000 frames; the entry caps evicted first. A workload with large posting
   lists is the case where the byte budget binds, and that is the merged
   record's §11, not this task.
7. **The 10,000-frame run is the largest size tested, not a limit.** No size
   failed, so this task records no failure and no ceiling. Its fit was well
   inside the caps: 56 MB of store, 255 MB `VmHWM`, 296 s wall, against caps of
   2.0 GiB, 1.5 GiB and 3,400 s.

## 7. Earlier results, untouched

This task edits no other record and no product code. The CDG-COLD-001 record,
its four accepted text fixes, its negative results (C2 and C3 do not survive
screening, warm workloads gain nothing, whole-frame verification is lost on the
partial path, the memory budget bounds an estimate and not RSS) stand exactly as
merged at `e86bc90`. `git diff e86bc90..HEAD --stat` touches only
`research/cdg-scale-001/`.

## 8. Commands and files

```bash
python3 -m venv .venv-cold
.venv-cold/bin/pip install zstandard==0.25.0

.venv-cold/bin/python research/cdg-scale-001/run.py --frames 100   --out research/cdg-scale-001/results/scale-100.json
.venv-cold/bin/python research/cdg-scale-001/run.py --frames 1000  --out research/cdg-scale-001/results/scale-1000.json
.venv-cold/bin/python research/cdg-scale-001/run.py --frames 10000 --out research/cdg-scale-001/results/scale-10000.json
```

Each ran once. The three JSON files under `results/` are the authoritative
outputs for every number above.

| file | role |
|---|---|
| `PROTOCOL.md` | the frozen protocol, committed at `74500da` before the runs |
| `corpus.py` | the deterministic generator for the three corpora |
| `run.py` | one size: build, publish, and every paired measurement |
| `results/scale-100.json`, `scale-1000.json`, `scale-10000.json` | measured output |

## 9. Limits of this report

* Nothing here is a merge review, and nothing is called accepted.
* One machine, one synthetic corpus family, one frame class, one block size.
* Five cold-query pairs per size make that row descriptive; the cold-frame rows
  (60 pairs) are the decision inputs.
* The equivalence sample is 8 active revisions per size, as the protocol names;
  it is not every revision.
* The scripts were smoke-tested at 20 frames before the protocol was committed;
  that size is not reported and is not one of the three.
