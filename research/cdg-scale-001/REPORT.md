# CDG-SCALE-001 — the merged partial-read mechanism at 100, 1,000 and 10,000 frames

Status: **measured, not accepted.** Branch `research/cdg-scale-001`, base
`e86bc90` (the merge of CDG-COLD-001), draft PR open. The protocol in
`PROTOCOL.md` was frozen at `74500da` before the first measured run. This report
changes no product code and keeps every earlier negative result untouched.

Markers: **LOCAL** means measured on the machine named in §2 during this task.
**PUBLISHED** means committed and pushed on this branch. No claim here is marked
**REVIEWED** or **ACCEPTED**.

This is revision 4, text only. Revision 2 answered the independent review
rv174-scale; revision 3 answered its follow-up (R1–R5); revision 4 corrects the
R2 line reference and two labels. No number, run, threshold, product file or
frozen protocol clause changed. §10 lists every change against the review's item
numbers.

## 1. Result in one paragraph

The mechanism held at all three sizes. On three nested generated corpora of 100,
1,000 and 10,000 frames that it had never seen, every equivalence cell matched
the full read (488 / 488 at each size), the two readers produced identical
token-id sequences (61 / 61, an input-identity check), no published side-car fell
back to the full read, and the flag stayed faster on the cold path at every
size: paired median cold-frame ratio **0.1484 / 0.1803 / 0.1549** with the 95%
interval below 0.19 at each size, and paired median cold-query ratio
**0.1784 / 0.1781 / 0.1671**. The survival count is **3 of 3 sizes** and **5 of
5 clauses at every size**. Durable overhead stayed at **20.2% of frame bytes** in
this small-frame corpus (2.7 KB frames, §3), accounted memory peaked at
**982,976 B of the 16 MiB budget** at 10,000 frames, and publication cost
**3.58–3.92 ms per frame** at every size. The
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
  to hold exactly N frame files. The three sizes are **nested prefixes of one
  generated corpus**: the same generator, the same vocabulary and the same 61
  queries at every size, with the documents extended. Frame count is the only
  changed variable, and the sizes are therefore one corpus family, not three
  independent corpora. The 61 queries are 41 single words drawn from the
  vocabulary, plus 12 two-word and 8 three-word spans taken from revision `rev00`
  of document 1; only `rev09` is active, so **not every query has a match over
  the active scope**:
  `queries_with_zero_total` is 8 / 5 / 5 at 100 / 1,000 / 10,000 frames. The seed
  `20261214` is also CDG-COLD-001's timing seed, and both records use 61 queries;
  the data, the query mix and the corpora differ, so this is not shared
  provenance.
* Store: `Engine(source_mode="cdc", source_frame_size=4096)`, one commit
  generation, built with the flag off; side-cars added once afterwards by
  `Engine.publish_sidecars(32)`; reads by two read-only engines on the same
  store, one default (`frame_read="full"`) and one flagged
  (`frame_read="block"`, `frame_block_records=32`,
  `frame_read_memory_bytes=16 MiB`).
* Design: paired and interleaved (seeded coin, seed `20261214`), caches cleared
  before each cold read, 60 cold-frame pairs, 60 warm-frame pairs, 5 cold-query
  pairs, 488 equivalence cells, 4,000 bootstrap resamples. The frame pairs are
  **cells**, and `run.py` draws them from a pool of at most 16 active frames
  (`POOL_CELLS = 16`) in which the whole phrase occurs — not only its first token,
  as the frozen protocol's one-line description says. The pool held 262 / 375 /
  394 qualifying cells and 60 were drawn from it, so the 61 queries repeat across
  a few frames; §4 says what that does to the intervals. Everything else is the
  frozen protocol.
* One run per size, ascending, no re-run. Commands in §8.

## 3. Corpus, cost and storage, per size

| frames | documents | active frames | frame bytes | side-car bytes | side-car / frame bytes | durable bytes | store with side-cars | build: add + commit | publication (whole store) | per frame |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 10 | 10 | 274,387 | 55,464 | **20.21%** | 522,941 | 578,405 | 888 ms + 6.1 ms | 392 ms | 3.92 ms |
| 1,000 | 100 | 100 | 2,731,014 | 552,572 | **20.23%** | 5,087,809 | 5,640,381 | 8,810 ms + 12.1 ms | 3,589 ms | 3.59 ms |
| 10,000 | 1,000 | 1,000 | 27,312,509 | 5,519,164 | **20.21%** | 50,778,170 | 56,297,334 | 112,253 ms + 93.0 ms | 35,808 ms | 3.58 ms |

The overhead share changes by 0.03 percentage points (0.026 pp) across a 100×
growth in frame count. Publication is **one call per size, with no interval**:
392 ms for 100 frames, 3,589 ms for 1,000 and 35,808 ms for 10,000, a constant
3.58–3.92 ms per frame across three single points. The 10,000-frame store is
56 MB, not a large store; the cost per frame is the number to read here.

The side-car byte counts in the table are summed from the manifest entries
(`entry["bytes"]` in `_frame_indexes`), not from `stat` of the `.pbi` files. They
equal `publication.bytes` at every size because both are the same manifest sum
(`cdg/engine.py:1587`), so that equality is definitional and not a check of the
`.pbi` file sizes on disk.

The **20.2%** share is higher than the 9.4% the merged record measured, because
these frames are 2.7 KB while the record's were 22.8 KB. The side-car has a
fixed per-frame part (a 112-byte header and one 44-byte entry per block) that a
small frame cannot amortise. It does not follow that the survey corpus would pay
20%: the record measured 9.4% at 22.8 KB. See §6.

**The size premise in the frozen protocol is wrong, and this is the correction.**
`PROTOCOL.md` §2 and §3 describe a 600-word revision as "about 4,100 source
bytes" and "about the merged record's 4,096-byte source frame", and from that
predict a 0.4 GiB store with "about 9% of side-cars". Both statements misread
`source_frame_size=4096`, which is a store parameter, not a source length. The
merged record's four active sources are **19,657–67,033 B (mean 37,436 B)** with
22,791 B frames; these sources are **3,650–3,653 B** with 2.73–2.74 KB frames.
The build was therefore 48.8 MB, not 0.4 GiB, and the share is 20.2%, not 9%.
This experiment changes the frame **size class** by about 8× as well as the frame
count, and it cannot separate the two effects. `PROTOCOL.md` is frozen and was
not rewritten; this paragraph is the record-side correction.

## 4. Latency, per size (paired, per read, µs)

| frames | pairs | default cold frame mean / p50 | flag cold frame mean / p50 | median ratio | 95% CI | flag faster |
|---:|---:|---:|---:|---:|---|---:|
| 100 | 60 | 2,244.4 / 2,284.0 | 361.4 / 350.8 | **0.1484** | [0.1334, 0.1745] | 60 / 60 |
| 1,000 | 60 | 1,763.2 / 1,757.5 | 280.5 / 318.2 | **0.1803** | [0.1265, 0.1866] | 60 / 60 |
| 10,000 | 60 | 2,217.6 / 1,785.9 | 522.0 / 323.8 | **0.1549** | [0.1263, 0.1830] | 59 / 60 |

One pair at 10,000 went the other way; the default arm also has a slow tail there
(mean 2,217.6 against p50 1,785.9 µs). The median ratio and its interval do not
depend on that one pair.

The 95% interval is a **pair-level bootstrap over repeated frames and queries**.
The 60 cells come from at most 16 active frames and the 61 queries repeat across
them, so the cells are not independent samples, and the interval is narrower than
a frame-level interval would be. A frame-level interval, which resamples frames,
could be wider than the one printed. The decision does not change: the upper
bound is 0.183 against a threshold of 1.0, and the flag was faster in 59 of 60
cells at that size.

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

Both arms grow with the active scope. The per-active-frame figures are derived
by dividing each mean by the active-frame count: the default path costs 1,806 →
1,994 → 2,168 µs per active frame, and the flag 304 → 341 → 358 µs, so total time
is slightly superlinear. The ratio is what stays stable, not the time. Five pairs
make the interval on this row descriptive; the protocol says so and does not use
it as a gate. The five full-scope results also agreed exactly at every size
(5 / 5).

## 5. Equivalence, fallback, memory, survival

Equivalence against the full read, per size:

| frames | cells compared | cells equal | of which with a hit | token sequences equal | fallbacks during workload | pre-publication fallback | answer equal |
|---:|---:|---:|---:|---:|---:|---:|---|
| 100 | 488 | **488** | 211 | **61 / 61** | **0** | 10 of 10 active frames | yes |
| 1,000 | 488 | **488** | 183 | **61 / 61** | **0** | 100 of 100 | yes |
| 10,000 | 488 | **488** | 191 | **61 / 61** | **0** | 1,000 of 1,000 | yes |

The 8 sampled revisions are 8 of 10 / 100 / 1,000 active frames — **80% / 8% /
0.8%** of the active scope. Of the 488 cells, 211 / 183 / 191 have a hit (**43% /
38% / 39%**), so 57–62% of the cells compare 0 with 0. The 61 / 61 token-sequence
column is an **input-identity check**: both engines tokenize the same store with
the same tokenizer and vocabulary, so it shows the input is the same, not that the
two readers agree. The count comparison is what tests the readers.

Before the side-cars were published, the flagged reader took the full read once
per active frame and answered the same number as the default path. The fallback
contract still works at 10,000 frames. After publication no query fell back.

Memory, against the fixed 16,777,216 B budget:

| frames | accounted peak | share of budget | evictions | parsed indexes cached | posting lists cached | process `VmHWM` |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 105,516 B | 0.63% | 0 | 10 | 10 | 32.4 MB |
| 1,000 | 125,852 B | 0.75% | 180 | 64 | 100 | 57.0 MB |
| 10,000 | **982,976 B** | **5.86%** | 4,680 | 64 | 1,000 | 255.4 MB |

Accounted memory grew 9.3× while the active scope grew 100×, and it stayed far
below the budget. **What bound the cache was the 64-entry parsed-index cap, and nothing
else.** At 10,000 frames the index cache held its full 64 entries, the
posting-list cache held 1,000 of its 4,096 entries, and the peak was 5.86% of the
16 MiB byte budget. So the 4,096 posting cap was not reached and the byte budget
was not reached: all 4,680 evictions at that size come from the parsed-index
cache. The same holds at 1,000 frames: index cache 64 of 64, posting lists 100 of
4,096, 180 evictions. `VmHWM` is process-wide and includes the corpus, the
manifest and allocator slack; it is a check on the accounting, not a second
budget.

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

**What this supports beyond one frame count.**

The three sizes are nested prefixes of one generated corpus: the same generator,
the same vocabulary, the same 61 queries and the same documents, extended. Frame
count is the only changed variable, which is the point of the test. It also means
these are three nested points, not three independent corpora.

* The cold-frame win was present at each of the three sizes: median ratios
  0.148, 0.180 and 0.155 at 100, 1,000 and 10,000 frames, every interval below
  0.19. The flag was 5.5× to 6.7× faster per cold frame at each size. Three
  nested points cannot establish a trend, so this is not a rate of change.
* Query equivalence held at every size, on 488 cells and 61 token sequences per
  size, with zero mismatches and zero fallbacks once the side-cars were
  published.
* The durable overhead is a constant fraction of frame bytes in this corpus
  class: 20.21%, 20.23%, 20.21%.
* Publication cost the same per frame at each size: 3.92, 3.59 and 3.58 ms (one
  call per size, no interval), and 35.8 s for 10,000 frames in one call.
* Accounted memory grew with the active scope, 10 → 100 → 1,000 frames, which
  grew with the store by construction (one active revision per document, N/10
  documents). It stayed bounded and small at all three sizes, and the byte budget
  was never the limit. This design cannot separate store size from scope size:
  the two grew together by 100×, so do not read this as "memory is independent of
  the store".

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
   10,000 frames, and the 64-entry parsed-index cap evicted first. A workload with
   large posting lists is the case where the byte budget binds, and that is the
   merged record's §11, not this task.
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
* The equivalence sample is 8 active revisions per size — 80% / 8% / 0.8% of the
  active frames — as the protocol names. It is not every revision, and 57–62% of
  its cells compare 0 with 0.
* The result JSON has no run record: no UTC timestamp, run id, command line or
  commit sha. The freeze commit precedes the result commit, and the reviewer
  reproduced the deterministic fields of two sizes exactly; the timing values
  were not reproduced. "One run per size" cannot be checked from the artefacts.
  The schema for future records should carry `generated_at`, the command line and
  the commit sha. The three measured files here are left byte-identical.
* S2's fallback counter is reset on a freshly opened engine, where it is already
  0. The reset is redundant, and an assertion would be stronger; `run.py` is not
  changed in this text-only revision.
* The publication figures are one call per size, with no interval.
* The scripts were smoke-tested at 20 frames before the protocol was committed;
  that size is not reported and is not one of the three.

## 10. Record of this revision

The independent review `research/cdg-scale-001/REVIEW-rv174-scale.md` on branch
`review/rv174-scale` recommended **ACCEPT WITH CHANGES** on `91a4c5e`. It is
cited here at its current head `15b7bb12c8a0483e725c7b3c5b0b7b3bb7a70181` (blob
`3c3374d7fc5dbb4cbaaa71e4eb4a5c4eacd58611`); its first version was `7ccfe2b`
(blob `71430a3c…`). The follow-up review at
`9c4ecf31ba00b7a2f1c0e85a36772f266ecd0a20` (blob
`6666d43738ed67913a126f4468a9042e8ccef766`, 28,209 bytes, sha256
`6fd20c77d819511e9259772def2610a024f5fab62ea6418420db1733a037eadb`) closed B1–B5
and required the R3 line. This revision changes `REPORT.md` only. No number, run,
threshold, product file, result file or frozen clause changed.

**Revision 2: the blockers and notes of the first review.**

| review item | change in revision 2 |
|---|---|
| B1 eviction attribution | §5: the 64-entry parsed-index cap bound; the 4,096 posting cap and the 16 MiB budget were not reached |
| B2 memory against store size | §6: memory grew with the active scope, which grew with the store by construction; the two cannot be separated |
| B3 nested corpora | §1 and §6: "beyond one frame count"; the sizes share one generator, vocabulary and query set; no trend claim |
| B4 sample structure | §2 and §4: pool of at most 16 frames, 262 / 375 / 394 cells, pair-level bootstrap over repeated frames and queries, a frame-level interval could be wider |
| B5 size premise | §3: the protocol read `source_frame_size=4096` as a source length; the merged sources were 19,657–67,033 B and these are 3,650–3,653 B, so the frame size class changed by about 8× as well as the count |
| N1 zero-total queries | §2: `queries_with_zero_total` 8 / 5 / 5; "every query has matches" does not hold over the active scope |
| N2 coverage fractions | §5 and §9 |
| N3 61/61 is an input-identity check | §1 and §5 |
| N4 side-car byte method | §3: summed from manifest entries, not `stat` |
| N5 redundant S2 reset | §9: recorded, code unchanged |
| N6 run record | §9: for future records only; the three files stay byte-identical |
| N7 0.026 pp | §3: "0.03 percentage points (0.026 pp)" |
| N8 derived per-frame cost | §4 |
| N9 timing cell rule | §2: the rule `run.py` used, whole phrase and at most 16 frames |
| N10 seed reuse | §2: one sentence, no shared provenance |
| N11 bare 20.2% | §1: "in this small-frame corpus" |
| N12 one publication call | §3 and §9 |

Not changed: every printed number, the three result JSON files, `PROTOCOL.md`,
`corpus.py`, `run.py`, and every earlier record. `PROTOCOL.md` remains frozen and
was not rewritten.

### Follow-up review of `a00c213` (changes in `ab29f02`)

**Revision 3: follow-up items R1–R5.**

| item | change in revision 3 |
|---|---|
| R3 (required) | §9: "the reviewer reproduced the deterministic fields of two sizes exactly; the timing values were not reproduced" |
| R1 | §5: "Accounted memory grew 9.3× while the active scope grew 100×" — the store-size comparison B2 removed is gone |
| R2 | §3: the equality with `publication.bytes` is the same manifest sum (`cdg/engine.py:1587`), definitional, not a check of the `.pbi` file sizes |
| R4 | this section: the review is cited at its current head `15b7bb1` / blob `3c3374d7…`, and the follow-up at `9c4ecf3` / blob `6666d437…` with its size and sha256 |
| R5 | header: "No claim here is marked REVIEWED or ACCEPTED" |

**Revision 4: final check.** The final check of `ab29f02` is §13 of the same
review file at commit `e7e9bfeb3be5c069d90d8d28e6c51aaf872f12d4` (blob
`56d705380059e4405e4253ce6e6d5b14e1992444`, 32,093 bytes, sha256
`2290c7195c96f24cfd54aa4b81e1542f7c8a246d91597c6eed9e1bbb752605ce`). It closed R3,
R1, R4 and R5 and required the R2 line reference. This revision makes that one
correction and fixes its two labels: R6, which renames the subsection above, and
the captions of the two §10 tables.
