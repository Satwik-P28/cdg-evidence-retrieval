# CDG-COST-002 — the cold/warm crossover for partial reads, as a measured cost model

Status: **measured, not accepted.** Branch `freebuff/aa61864f43990c0c8cbeb7e6`,
draft PR only. The protocol in `PROTOCOL.md` was frozen at commit `a596b8d`
(sha256 `34c2a60f95903b5b6f6b2eb07e50308386256bf478f216866bd015aa98081e8a`)
before any measured run. `PROTOCOL-AMENDMENT-1.md` was committed at `85136c5`,
also before any measured run, after the frozen control set failed on its own
wrong expected value.

Markers: **LOCAL** = measured on the machine named in §6.1 during this task.
**FITTED** = ordinary least squares over measured cells. **PUBLISHED** = committed
on this branch. Nothing here is marked **REVIEWED** or **ACCEPTED**.

This work changes no product code, no default, no manuscript text. It edits no
earlier record and merges nothing.

## 1. Result in one paragraph

On a graded synthetic family of five frame sizes (1.2 KB to 231 KB, 15 frames,
B = 32), 324 paired cells and 3 rounds, a partial read was faster than a full
read in every sparse cell and slower only where two conditions meet: a small
frame and a query that names many token ids. The crossover is **two-dimensional**,
not a single ratio. At class S1 a 16-token query and a 144-token query read the
same 5 blocks and the same 53.4–53.7% of the frame bytes, yet the first wins
(ratio 0.720 warm) and the second loses (1.126): 128 extra token ids cost 266 µs
of side-car binary search with no extra byte fetched. In byte selectivity terms
the measured crossing is θ = **0.536** at 1.2 KB frames and **0.511** at 4.3 KB
frames, and there is **no crossing at all** at 16.0 KB and above (the partial read
won at every measured level, including θ = 0.50 where it still saved 2–3% and
θ = 0.45 where it saved 48%). Paired ratios run from **0.0034 to 1.222** — a 292×
win to an 18% loss — depending on the cell, so a single ratio describes no frame
size. The per-frame
preprocessing cost is the term that decides whether any of it is worth doing:
measured **25.6 to 167.8 ms per frame** (median of 15 samples per class), it needs
**1.6 reuses** at 231 KB to repay itself and **85 reuses** at 1.2 KB. With
in-process caches resident the partial path is slower in every class: median
ratio **1.13–1.52**, with a wide per-cell spread at a few microseconds.

## 2. Stage A — what is already measured, and what the model still lumps together

### 2.1 The record the work order names is not the record that exists

The work order points at `research/cdg-exp-001-*`. **That path does not exist in
this repository, in any branch, in any commit.** `git log --all --diff-filter=A`
finds no file named for it, and `git log -S "CDG-EXP-001"` shows the string only
inside later records that cite it. What survives of CDG-EXP-001 is second-hand:

* its two headline numbers, a warm count query at **23.740 µs** and a cold frame
  at **14.273914 ms** (mean of 480 cold fetches; read 55.1 µs, decode 14.27 ms),
  and that **57.08%** of durable bytes are never read by a count query — all
  quoted in `research/cdg-cold-001-partial-read.md` §1, merged at `e86bc90`;
* a re-measurement of those figures in the same merged record, which reproduced
  the byte shares exactly and the timings only to within +6% to +33%.

So Stage A cannot read a CDG-EXP-001 record. It reads the record that replaced
it. I did not re-measure any of it.

### 2.2 What CDG-COLD-001 measured, and its limits

The merged decomposition (`research/cdg-cold-001-partial-read.md` §2, output
`research/cdg-cold-001/results/split.json`) is the cost decomposition this task
builds on. Per cold frame read of one 22.8 KB frame on the 4,096-byte-source
survey corpus, over 240 reads:

| phase | warm page cache | page cache dropped |
|---|---:|---:|
| locate (index lookup, no I/O) | 3.3 µs | 3.6 µs |
| open + seek | 36.1 µs | 32.1 µs |
| read all 22.8 KB | 21.6 µs | 336.1 µs |
| verify (two SHA-256) | 51.7 µs | 62.6 µs |
| parse header | 8.0 µs | 12.6 µs |
| parse postings | 7,519.6 µs | 8,181.3 µs |
| parse spans | 8,319.5 µs | 8,838.2 µs |
| frame build and validation | 366.8 µs | 478.2 µs |
| **cold read total** | **16,287.3 µs** | **17,909.0 µs** |
| query's own lookups (off-path) | 12.1 µs | 21.2 µs |
| floor (open + seek + header only) | 17.95 µs | 19.36 µs |

Its limits, stated in that record and repeated here because they are inherited:
one machine, one corpus of four active frames, one frame size, warm OS page cache
for the primary table, and a **single frame class**. The record also measured a
mechanism-level side-car at 9.4% of frame bytes, publication at 16.3 ms mean per
frame, and that the flag loses on warm workloads. None of those is re-measured
here; where this report needs a number the earlier record already has, it cites
it.

### 2.3 CDG-SCALE-001, cited and not repeated

The merged scale record (`research/cdg-scale-001/REPORT.md`, merge `c02eef1`)
measured paired cold-frame median ratios **0.1484 / 0.1803 / 0.1549** at
100 / 1,000 / 10,000 frames, 488 / 488 equivalence at each size, side-car share
**20.2%** on 2.7 KB frames, warm frame reads 2.0–2.5× slower, on one machine and
one generator. Its own limits: one frame-size class, one block size, warm page
cache, nested corpora (not three independent ones), five cold-query pairs,
`VmHWM` as a check and not a budget. Those numbers are quoted here as **that
study's** numbers for **that** corpus class. They are not a general ratio and this
report does not reproduce or extend them; it explains why a single ratio cannot
be the right object.

### 2.4 What the model still lumps together, and what this task splits

Both earlier records measure **one aggregate per read**: "cold frame read" or
"cold query", plus a phase split taken by instrumenting one workload in
isolation. Neither can answer the work order's question, because the aggregate
mixes:

1. a **per-frame** cost paid once (side-car build and its durable write) with a
   **per-query** cost paid every time;
2. a **per-byte** cost (read and decode) with a **per-token** cost (the side-car
   does one binary search per token id, independent of how many bytes those ids
   land in);
3. a **byte selectivity** with a **term count** — and the pilot showed these are
   not proportional, because the first blocks hold the most positions;
4. a **cold** measurement with a **resident-cache** one, and a warm page cache
   with a dropped one.

This task separates 1–4, measures each term, and reports the crossover in the
space those terms define.

## 3. Stage B — the cost equation

One query naming `k` distinct token ids on one frame of `F` bytes. All times in
microseconds.

```
C_full    = o_f + F·(c_r + c_df)                                    (1)
C_partial = o_p + κ·k + S·c_r + v_S + F_h·c_r + e·(R̄·c_r + v_R + d_R) + q + A/ρ   (2)
```

| term | unit | kind | how obtained | S1 | S2 | S3 | S4 | S5 |
|---|---|---|---|---|---|---|---|---|
| `F` frame bytes | B | **per frame** | `stat` | 1,161 | 4,291 | 15,969 | 59,794 | 230,897 |
| `S` side-car bytes | B | **per frame** | manifest entry | 376 | 640 | 1,432 | 2,488 | 2,884 |
| `A` preprocessing | µs | **per frame** | measured build + durable write, median of 15 | 36,771 | 25,610 | 33,080 | 75,845 | 167,809 |
| `A_build` / `A_write` | µs | per frame | the same, split | 600 / 36,200 | 2,400 / 23,200 | 8,000 / 25,100 | 34,600 / 41,200 | 117,900 / 49,900 |
| `ρ` reuse | queries per frame | **per reuse** | parameter | — | — | — | — | — |
| `o_f` default-path median | µs | **per query** | measured | 575 | 2,048 | 7,500 | 27,788 | 105,126 |
| `o_p` partial intercept | µs | **per query** | FITTED | 113 | 90 | 125 | 63 | −338 |
| `κ` per-token search | µs/token | **per query** | FITTED | 1.99 | 2.57 | 4.10 | 5.50 | 3.02 |
| `q` intersection | µs | **per query** | measured | 1.1 | 0.9 | 0.9 | 0.9 | 1.1 |
| `c_r` read | µs/B | per byte | measured read-only call | 0.00660 | 0.00171 | 0.00051 | 0.00020 | 0.00012 |
| `c_df` full decode | µs/B | per byte | measured decode-only call | 0.609 | 0.512 | 0.476 | 0.473 | 0.480 |
| `d_R` region decode | µs/B | per byte | measured per-region call | 0.463 | 0.443 | 0.418 | 0.407 | 0.389 |
| `R̄` mean region | B | per block | counted | 109 | 183 | 264 | 515 | 1,634 |
| `v_S` side-car read+digest+parse | µs | **per query** | measured index call | 44 | 43 | 45 | 46 | 51 |
| `v_R` region digest | µs | per block | measured per-region call | 1.22 | 1.25 | 1.12 | 1.66 | 2.34 |
| `e` blocks fetched | blocks | **per query** | counted read set | ≤ 6 | ≤ 12 | ≤ 30 | ≤ 54 | ≤ 63 |

Values are the `warm` profile and the `warm`/resident rows of the per-class terms
in `results/cost-model.json`; `dropped` differs in `c_r` (0.0228 / 0.0098 /
0.0021 / 0.0008 / 0.0005 µs/B) and in `o_f` by less than 2%. `o_p` is negative at
S5, which means the intercept is not identified there: at that frame size the
`κ·k` and `χ·b` terms carry the fit and the intercept has no physical reading.
That is reported as a fitting failure, not a cost.

**Derived crossover.** `C_full` does not depend on `k` or `e`, so

```
e*(ρ, k) = (o_f + F·(c_r + c_df) − o_p − κ·k − S·c_r − v_S − F_h·c_r − q − A/ρ)
           / (R̄·c_r + v_R + d_R)                                       (3)
θ*(ρ, k) = e*·R̄ / F                                                    (4)
```

and a partial read can only win where `e* ≥ 1`, i.e. where

```
F > F_min(ρ, k) = (o_p + κ·k + S·c_r + v_S + A/ρ + β) / (c_r + c_df),
      β = R̄·c_r + v_R + d_R                                            (5)
```

The marginal per fetched byte, `χ = d_R + v_R/R̄ + c_r`, is measured **0.485,
0.483, 0.444, 0.468, 0.485 µs/B** at S1…S5 (FITTED 0.448, 0.483, 0.444, 0.468,
0.485); its own measured composition predicts 0.480, 0.452, 0.423, 0.410, 0.391.
The gap at S5 is real and is the pilot's unequal-block effect: a 25 KB block of
the most frequent tokens decodes at a different per-byte rate than a 1.6 KB mean
block. **Decode is the marginal cost.** Measured per byte, the full decode costs
**22× (S1, dropped) to 4,008× (S5, warm)** the read of the same byte, and the
region digest costs **0.3–2.4%** of the region decode. The read term is never
more than 4.8% of a region's decode.

**Per-frame, per-query, per-reuse, stated once.** `A` and `S` are per frame:
they are paid when the side-car is built and never again. `A/ρ` is the per-reuse
amortization of that per-frame cost, and it is the term that decides whether the
whole mechanism is worth having. `o_f`, `o_p`, `κ·k`, `v_S`, `q` and the
`e`-dependent body are per query. `c_r`, `c_df`, `d_R`, `v_R`, `R̄` are per byte
or per block and are properties of the machine, the profile and the format.

## 4. Stage C — prior-art screen

`research/cdg-cost-002/PRIOR-ART.md` lists 18 verified references across the five
areas the work order names: columnar positional access (Parquet page index, ORC
row groups, Iceberg manifests), compressed positional indexes (PEF, block-max,
Akritidis–Bozanis positional blocks, Lemire SIMD block decoding, MonetDB/X100),
page-level caching and mmap (Crotty–Leis–Pavlo, Leis et al., Tan et al.),
object-store range reads (Durner–Leis–Neumann's AnyBlob latency model,
Duwe et al.'s break-even, Kadekodi et al., the S3 `Range` primitive), and
storage-latency cost models (Lomet's `k1/P + k2 + k3·P`, Kester et al.'s sloped
crossover, Liu–Salem device tiers, SPA's index economics).

**The crossover this work order asks for is not already characterised in the
literature.** What is characterised is its components and its shape: a fixed
per-access plus per-byte cost (Lomet 1998), request count rather than bytes as the
driver on object stores (Durner et al. 2023), published cache-versus-re-read
break-evens in requests per second (Duwe et al. 2025), and the sloped-crossover
methodology (Kester et al. 2017). No screened work states a per-query
partial-versus-whole rule with cold and warm states for a local
content-addressed store.

The claim therefore narrows to what is new here: **a term-by-term measured
crossover for this mechanism, on this synthetic family, on one machine and two
profiles, with the reuse term made explicit.** The equation's shape is borrowed,
not claimed. The block and per-token terms are the contribution, because the
prior art's cheapest unit is the block and this format's cheapest unit is also the
token id.

## 5. Stages D and E — the instrument, and proof that it can resolve the difference

### 5.1 What the instrument is

No product code is touched. The harness times the merged engine's own calls:
`_count_positional` on both paths for the decision pairs, and separately
`_frame_index` (open side-car, read it, hash it against the manifest entry, parse
the header), `_partial_postings` with the parsed index resident, `Path.read_bytes`
alone, `decode_frame` alone, `_decode_region` and `region_digest` per region at
the frame's own region sizes, and `_occurrences_from_lists` alone. Bytes are
counted from `/proc/self/io` `rchar` around each call and from the mechanism's
own read set. Nothing is inferred from a published figure.

### 5.2 The controls, and two failures they caught

The frozen control set (§5 of `PROTOCOL.md`) failed. It expected a half and an
eighth of the decode time from a half and an eighth of the blocks.

| attempt | arm | expected | measured 95% interval | frozen band | verdict |
|---|---|---|---|---|---|
| 1 | null (all blocks vs all blocks) | 1.0 | [0.9978, 1.0019] | [0.90, 1.10] | pass |
| 1 | half (all vs first half) | 0.5 | [0.8062, 0.8078] | [0.40, 0.62] | **fail** |
| 1 | eighth (all vs first eighth) | 0.125 | [0.4795, 0.4814] | [0.08, 0.18] | **fail** |
| 2 | unit2 (payload twice vs once) | 0.5 | [1.9971, 2.0091] | [0.40, 0.62] | **fail** |
| 2 | unit8 (payload eight times vs once) | 0.125 | [7.9604, 8.0455] | [0.08, 0.18] | **fail** |

Attempt 1 failed because the first blocks hold the most positions — a half of the
blocks is 80% of the posting bytes. Attempt 2 failed because I put the arms the
wrong way round, so the measured ratio was the reciprocal. Both attempts are kept
(`results/controls-attempt-1.json`, `results/controls-attempt-2.json`).
`PROTOCOL-AMENDMENT-1.md` replaced the arms with ones whose ratio is known by
identity of the work, before any measured run.

The amended set, which every measured number below depends on:

| arm | expected | measured 95% interval | accept band | verdict |
|---|---|---|---|---|
| null: all blocks vs all blocks | 1.0 | [0.9950, 1.0015] | [0.90, 1.10] | pass |
| unit2: same payload twice vs once | 0.5 | [0.4959, 0.5044] | [0.40, 0.62] | pass |
| unit8: same payload eight times vs once | 0.125 | [0.1247, 0.1267] | [0.08, 0.18] | pass |
| blocks_half: all blocks vs first half, expected = own byte ratio 0.8017 | 0.8017 | [0.8009, 0.8066] | ±25% | pass |

**Resolution floor: 0.0032** (half-width of the null arm's 95% interval). The
instrument resolves a 0.3% difference in a ratio and reports a 2× and an 8×
difference at their known values. Every claim below is far above that floor, and
the resident-cache case in §6.4 is stated only where the compared medians are
above about 10 µs, which is above the timing noise of these calls.

### 5.3 What the controls do not prove

They prove the timing path resolves a known work difference on real payloads.
They do not prove that `/proc/self/io` accounting is correct under every
filesystem, and they do not calibrate a different machine. The byte counts are
also checked a second way, against the mechanism's own recorded read ranges.

## 6. Stage F — measurements

### 6.1 Machine, corpus, store

Linux `lqjlb0zijj`, kernel `7.0.0-38-generic`, x86_64, 2 vCPUs, 3 GiB RAM,
CPython 3.12.3, `zstandard==0.25.0`. **One machine. No second machine was
reached.** The second profile is a page-cache profile on the same machine, not a
second machine.

Generated family, seed `20261215`, 2,000-word vocabulary, Zipf-like weights,
3 documents × 2 revisions per class, active = `rev01`, so **3 active frames per
class, 15 frames**. Store `Engine(source_mode="cdc", source_frame_size=4096)`,
built with the flag off, then `publish_sidecars(32)`.

| class | words/rev | frame bytes (median) | distinct tokens | blocks | side-car B | share | `A` median | `A` range |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| S1 | 250 | 1,161 | 167 | 6 | 376 | **32.4%** | 36.8 ms | 20.6–113.5 ms |
| S2 | 1,000 | 4,291 | 382 | 12 | 640 | 14.9% | 25.6 ms | 21.5–74.7 ms |
| S3 | 4,000 | 15,969 | 953 | 30 | 1,432 | 9.0% | 33.1 ms | 26.5–94.6 ms |
| S4 | 16,000 | 59,794 | 1,719 | 54 | 2,488 | 4.2% | 75.8 ms | 45.5–99.9 ms |
| S5 | 64,000 | 230,897 | 1,997 | 63 | 2,884 | 1.2% | 167.8 ms | 130.3–217.1 ms |

The share is a property of frame size, not a constant: 32.4% at 1.2 KB against
1.2% at 231 KB. `A` is dominated by the durable write on small frames (36.2 of
36.8 ms at S1) and by index construction on large frames (117.9 of 167.8 ms at
S5). Both parts are reported because they belong to different budgets.

### 6.2 Paired ratios, by class, level and profile

Median paired ratio (partial / full) over 9 cells (3 documents × 3 rounds). Below
1.0 the partial read is faster. `θ` is measured byte selectivity. Page cache warm:

| level | θ S1 | S1 | θ S2 | S2 | θ S3 | S3 | θ S4 | S4 | θ S5 | S5 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rand1 | 0.134 | 0.267 | 0.033 | 0.077 | 0.016 | 0.027 | 0.004 | 0.008 | 0.003 | 0.004 |
| hot1 | 0.180 | 0.308 | 0.124 | 0.169 | 0.118 | 0.133 | 0.108 | 0.115 | 0.114 | 0.120 |
| hot4 | 0.192 | 0.341 | 0.124 | 0.176 | 0.143 | 0.160 | 0.144 | 0.151 | 0.114 | 0.123 |
| rand4 | 0.431 | 0.579 | 0.107 | 0.152 | 0.057 | 0.069 | 0.034 | 0.035 | 0.017 | 0.016 |
| rand16 | 0.534 | 0.720 | 0.289 | 0.337 | 0.184 | 0.190 | 0.107 | 0.103 | 0.072 | 0.062 |
| all | 0.537 | **1.126** | 0.527 | **1.047** | 0.497 | 0.970 | 0.464 | 0.796 | 0.445 | 0.524 |

Page cache dropped (`POSIX_FADV_DONTNEED` on the frame and its side-car before
every read):

| level | S1 | S2 | S3 | S4 | S5 |
|---|---:|---:|---:|---:|---:|
| rand1 | 0.339 | 0.102 | 0.033 | 0.014 | 0.005 |
| hot1 | 0.378 | 0.192 | 0.136 | 0.117 | 0.120 |
| hot4 | 0.406 | 0.199 | 0.171 | 0.153 | 0.125 |
| rand4 | 0.635 | 0.177 | 0.075 | 0.040 | 0.018 |
| rand16 | 0.773 | 0.357 | 0.197 | 0.106 | 0.063 |
| all | **1.158** | **1.066** | 0.980 | 0.802 | 0.524 |

Ranges over the 9 cells are in `results/cost-model.json` (`rows[].ratio_min`,
`ratio_max`). The widest spread is S4/`rand1`, where one cell measured 0.007 and
another 0.122: the same level, the same class, and a 17× difference in ratio,
because the token drawn decides which block is read. That spread is itself a
result: **a level named by term count does not fix the work.**

The dropped profile makes the partial path relatively *worse* in every cell
(rmax +0.02 on S1, +0.03 elsewhere): page-cache misses cost the partial read
more than the full read per byte saved, because the partial read pays three or
four separate small misses (side-car, frame header, entries, region) while the
full read pays one large sequential one. That is the object-store effect the
prior art predicts, reproduced at local-device scale.

### 6.3 Where partial reads lose

| region | class | θ | ratio (warm) | ratio (dropped) | why |
|---|---|---:|---:|---:|---|
| small frame, near-full selectivity | S1 | 0.537 | 1.126 [1.093, 1.197] | 1.158 [1.139, 1.222] | 144 tokens × 1.88 µs of side-car search (241 of a 612 µs body, 39%) plus a fixed open/header cost, against a 606 µs full decode |
| small frame, near-full selectivity | S2 | 0.527 | 1.047 [1.002, 1.070] | 1.066 [1.023, 1.076] | 394 tokens × 2.6 µs against a 2,102 µs full decode |
| 16 KB frame at θ→1 | S3 | 0.497 | 0.970 [0.959, 0.974] | 0.980 [0.967, 0.983] | a win, but only 2–3%: the token term eats the decode saving |
| resident caches, any class | S1–S4 | all | 1.01–1.90 | 1.00–1.90 | both arms become dictionary hits and the partial path's extra bookkeeping costs more than it saves |

**The small-frame loss is not a byte effect.** At S1 the `rand16` and `all` levels
read the same 5 blocks and the same 53.4–53.7% of the frame; the ratio moves from
0.720 to 1.126. The difference is 128 token ids: +266 µs warm, +244 µs dropped,
i.e. **2.08 and 1.91 µs per extra token id**, with no extra byte fetched. A cost
model with only a byte term would predict the same time for both and be wrong by
57%.

### 6.4 The cache-residency term

Resident repeat, caches left populated after a priming read on each engine
(median over all cells; the compared medians are given so a reader can discount
the sub-microsecond entries):

| class | ratio, warm | full median | partial median | ratio, dropped | full median | partial median |
|---|---:|---:|---:|---:|---:|---:|
| S1 | 1.42 | 3.72 µs | 4.99 µs | 1.51 | 3.57 µs | 4.83 µs |
| S2 | 1.52 | 4.87 µs | 7.63 µs | 1.47 | 4.31 µs | 6.59 µs |
| S3 | 1.43 | 4.91 µs | 6.94 µs | 1.35 | 4.54 µs | 6.83 µs |
| S4 | 1.22 | 5.63 µs | 7.46 µs | 1.27 | 5.53 µs | 7.10 µs |
| S5 | 1.13 | 9.58 µs | 10.05 µs | 1.18 | 10.53 µs | 10.35 µs |

The median resident ratio is 1.13–1.52 in favour of the full read. The per-cell
spread is wide — 0.46 to 4.01 — because the whole comparison happens at 3.6–10.5
µs, where this instrument's *relative* resolution is far coarser than the 0.0032
it achieves on a 30 ms payload. The table is therefore a direction with a band,
not a multiplier, and no cell inside it is claimed to be different from 1.0. The
merged record's 2.0–2.5× is the same effect on a workload with a much smaller
full-arm cost; it is neither reproduced nor contradicted here.

### 6.5 Equivalence — the gate

**324 of 324 cells had identical output on both paths**: the count and the full
occurrence-start list, on every pair, in every class, level, profile and round.
No cell was discarded. Additionally, after the measured run, `public_equiv.py`
ran `count_phrase` — the public entry point — on both engines for one
single-token query on every active frame in every class, three rounds: **45 of 45
equal**, on both the total and the entry tuple. 6 of the 9 S1 checks and 9 of 9
elsewhere returned a non-zero count; the comparisons with a zero total agreed
exactly as well (`results/public-equivalence.json` records every total).

`public_equiv.py` was written and run **after** the measured run. It is a
deterministic correctness check, not a timing measurement, so it cannot move a
measured number; it is disclosed because `PROTOCOL.md` §6.2 placed it inside the
run and this implementation did not.

### 6.6 Resources

| stage | wall | user+sys CPU | peak RSS | bytes read |
|---|---:|---:|---:|---:|
| pilot (exploratory) | 24.2 s | 5.1 s | 64.8 MB | 10.2 MB |
| controls, 3 attempts | 17.6 s | 9.3 s | 33.8 MB | 4.3 MB each |
| **measured run (6 files, 324 cells)** | **259.8 s** | **235.3 s** | **58.8 MB** | **501.0 MB** |
| setup (15 samples/class) | 28.0 s | 6.3 s | 50.5 MB | 9.5 MB |
| public equivalence | 6.4 s | 6.6 s | 87.5 MB | 17.9 MB |

Total CPU for the whole task: about **263 s (4.4 min)**, against the protocol's
25-minute cap. The pilot used 5.1 s of its 30-minute cap. The measured run was
itself 4.3 minutes; the per-round wall times grew (62 s, 141 s, 218 s for the
three warm rounds) because the shared machine slowed, which is why the design
pairs the two arms and reports ratios.

## 7. The crossover

### 7.1 Measured crossing

The θ at which the measured median ratio reaches 1.0, interpolated between the
levels of a class:

| class | warm | dropped | bracket |
|---|---:|---:|---|
| S1 | **0.536** | **0.536** | between `rand16` (0.534, ratio 0.720) and `all` (0.537, ratio 1.126) |
| S2 | 0.511 | 0.505 | between `rand16` (0.289, 0.337) and `all` (0.527, 1.047) |
| S3 | none | none | partial won at every measured level (worst 0.970) |
| S4 | none | none | worst 0.796 |
| S5 | none | none | worst 0.524 |

So in this family the loss region is the **two smallest sizes at a query that
names a large share of the distinct vocabulary**, and it extends to at most θ ≈
0.51–0.54. Above 16 KB the partial read wins everywhere measured, including where
it reads half the frame, because the full read also pays the span parse and the
whole-frame digest — a saving no byte-selectivity model of the *frame* captures.

### 7.2 Reuse break-even — the per-frame term made explicit

Measured median number of queries per frame needed to repay the per-frame
preprocessing cost `A` at each level's measured saving:

| level | S1 | S2 | S3 | S4 | S5 |
|---|---:|---:|---:|---:|---:|
| rand1 | 85 | 14 | 4.5 | 2.8 | 1.6 |
| hot1 | 92 | 15 | 5.1 | 3.1 | 1.8 |
| rand16 | 231 | 19 | 5.5 | 3.0 | 1.7 |
| all | never | never | 133 | 13.2 | 3.3 |

A frame read fewer times than this **loses**, even though its per-query ratio is
well below 1.0. At S1 a single-use frame is 36.8 ms of publication against a
415 µs per-query saving: 91 uses. At S5 it is 167.8 ms against 103.8 ms: 2 uses.
This is the term that a "partial reads are 6× faster" statement silently omits.

### 7.3 Model crossover, per reuse rate

`θ*(ρ, k)` from equation (4) with the FITTED coefficients, at `k = 1`, dropped
profile:

| class | ρ = 1 | ρ = 10 | ρ = 100 |
|---|---:|---:|---:|
| S1 | no win | no win | 0.024 |
| S2 | no win | no win | 0.825 |
| S3 | no win | 0.554 | 0.971 |
| S4 | no win | 0.718 | 0.968 |
| S5 | no win | 0.778 | 0.911 |

and `F_min(ρ, k=1)` from equation (5), in frame bytes, dropped profile:

| class | ρ = 1 | ρ = 10 | ρ = 100 |
|---|---:|---:|---:|
| S1 | 70.9 KB | 7.5 KB | 1.1 KB |
| S2 | 52.5 KB | 5.7 KB | 1.0 KB |
| S3 | 68.1 KB | 7.3 KB | 1.2 KB |
| S4 | 162.3 KB | 16.7 KB | 2.2 KB |
| S5 | 358.1 KB | 35.7 KB | 3.5 KB |

Read these as "the size at which **this class's own measured coefficients** would
break even", not as a universal threshold: `F_min` rises with the class because
`o_p`, `v_S` and `A` rise with it. The one line that is stable across classes is
that at a high reuse rate the frame-size floor is **0.8–3.5 KB**, and at one use
per frame it is tens to hundreds of kilobytes — larger than the 231 KB frame
itself at S5.

**Fit quality, stated so the model is not over-read.** `R²` is 0.997 / 0.995 /
0.999 / 1.000 / 0.999 for S1–S5 in the warm profile, with residual SD 9.6 / 50.4
/ 49.4 / 145.5 / 635.9 µs and largest single residual 25 / 331 / 114 / 357 /
1,510 µs. At S1 the warm fit is much weaker (`R²` 0.836, max residual 439 µs),
so the model's S1 `θ*` is not used for the boundary; the measured crossing in
§7.1 is. The equation explains the shape and the terms; the measured crossing
decides the boundary.

## 8. Stage G — the bound this record defends

### 8.1 Proved (algebra on the measured model, not a measurement)

Any mechanism that answers a query without reading the whole frame must pay, per
query, at least one access to its positional metadata — `S·c_r + v_S` if cold, or
the equivalent resident-cache lookup cost — plus the frame header read and, in
this format, one search per token id. Call that floor `φ = o_p + κ·k + S·c_r + v_S`.
The full path pays `F·(c_r + c_df)`. Therefore:

1. a crossover **must** exist whenever `F·(c_r + c_df) > φ + A/ρ + β` — equation
   (5) — because the left side grows linearly in `F` and the right side does not
   grow with `F` at all;
2. below that frame size no partial method of this class can win, whatever its
   index layout, because the floor is a lower bound and not an artefact of the
   block size;
3. the crossover in θ is **not monotone in θ alone**: `θ*` falls as `k` rises
   (equation 4), so two queries with the same byte selectivity can sit on
   opposite sides. §6.3 measures this at S1: same blocks, same bytes, 0.720
   against 1.126.

### 8.2 Finite verification

* 324 / 324 paired cells exactly equivalent (count and occurrence starts).
* 45 / 45 public-API `count_phrase` checks exactly equivalent.
* 4 / 4 control arms met their pre-declared bands; null at 1.000, unit2 at 0.500,
  unit8 at 0.125, blocks_half at its own byte ratio 0.802.
* Every store was built twice during the task (pilot, then measured run) from the
  same generator and the same seed; the frames are content-addressed and the
  active frames' byte sizes agree to within the generator's determinism.

### 8.3 Measured (LOCAL, this machine, this family)

The coefficient values of §3, the ratios of §6.2, the crossing of §7.1, the
reuse break-evens of §7.2, the model crossings of §7.3, and the discrepancy
between the fitted `χ` and its predicted composition at S5 (0.485 against 0.391
µs/B).

### 8.4 The bound, in one sentence

**Any partial-read mechanism must pay a per-query fixed cost and a per-frame
preprocessing cost; the crossover therefore exists in a region set by frame size
and reuse rate, and in this format it is set in bytes by decode and in tokens by
the side-car's per-token search.** The measured region is: partial reads win for
frames above about 16 KB at any measured selectivity and reuse rate above about 5,
and for frames down to about 1 KB only when the query is sparse and the frame is
read many times; they lose on the two smallest sizes at high token counts and
lose on every size once the in-process caches are resident.

## 9. What this record cannot say

1. **Nothing about authentic corpora.** The family is synthetic: one vocabulary
  size, Zipf-like rank weights, one tokenizer, one store layout. The rank
  distribution drives both block sizes and per-token costs, so a natural-language
  corpus with a different rank curve will move `κ`, `χ` and the crossing.
2. **Nothing about a second machine.** Both profiles ran on one 2-vCPU VM that
  slowed measurably during the run. The ratios are paired to survive that; the
  absolute times are not portable.
3. **Nothing about a real storage tier.** `dropped` shows the kernel fetching from
  the local block device, not an SSD, HDD, network volume or object store. The
  prior art's object-store numbers (about 30 ms base plus 20 ms/MiB) are three to
  four orders of magnitude above this profile's read costs, so where the crossover
  sits on an object store is **not** answered here.
4. **Nothing about another block size.** B = 32 only, the merged default.
5. **Nothing about a stable preprocessing cost.** `A` varied 20.6–113.5 ms at S1
  across 15 samples, dominated by `fsync` latency on this filesystem. The reuse
  break-even table inherits that instability; a filesystem with cheaper durability
  moves every entry in §7.2 toward 1.
6. **Nothing about concurrency, eviction pressure, or the 16 MiB budget** being
  binding: accounted memory stayed far below it, as the merged record already
  found.
7. **No claim of novelty for the model shape.** See §4.
8. **`o_p` is not identified at S5** and the fitted `χ` exceeds its measured
  composition there by 24%. Both are reported rather than smoothed.

## 10. Artifacts and commands

| file | role | sha256 |
|---|---|---|
| `PROTOCOL.md` | frozen before the run, commit `a596b8d` | `34c2a60f95903b5b6f6b2eb07e50308386256bf478f216866bd015aa98081e8a` |
| `PROTOCOL-AMENDMENT-1.md` | controls amended before the run, commit `85136c5` | `f15ca35da02644afe7b876a5cdca1b65cfb13e722e685eb058ea4686c497db5b` |
| `PILOT.md` | exploratory calibration, 5.1 s CPU | — |
| `corpus.py`, `harness.py`, `pilot.py`, `measure.py`, `controls.py`, `setup_measure.py`, `cost_model.py`, `public_equiv.py` | instrument | — |
| `results/pilot.json` | pilot output | `8a6caab7dc86d930a5fa29d5ee7fcefade46fd13bf658e1686ed2851292d9c3d` |
| `results/controls-attempt-1.json` | failed control set, kept | `c50127077802b2903d6ddf578a62a786ea9391940b616daaa8639b53e01665ad` |
| `results/controls-attempt-2.json` | failed control set, kept | `14cd7822f34481310b814d030958c0b8255ec6b9869eed216006986b24a93fe1` |
| `results/controls.json` | amended control set, 4/4 pass | `6b2403fc3cdd45a7852446fe2b4ea2de27890ecfd1c1641ebdbad4dec12ae937` |
| `results/cost-r1-warm.json` | round 1, warm | `cb66442ba16a3eb91c15758dfc35459bfd0c7e4b83a7d1a05524d574fd2c6e3b` |
| `results/cost-r1-dropped.json` | round 1, dropped | `505f5fbb01c73df223acafdbecd6c212281cfe9449b43fa2dd6395aef992e51b` |
| `results/cost-r2-warm.json` | round 2, warm | `3ed245a217e71d994a83607735216f566e9d811b50271c6da05cf2c4f515886a` |
| `results/cost-r2-dropped.json` | round 2, dropped | `ee9f78a26a865f66e409c8f1c9a0f60d5d5cc17f2a92beebe819524d6a394360` |
| `results/cost-r3-warm.json` | round 3, warm | `e7730325862c27d1bad94aeffae524959357e42e2d37373773022e02950bff47` |
| `results/cost-r3-dropped.json` | round 3, dropped | `29584303c75d531d18ebf0e90afb4f2c3c2200e95ec4783c2cb45a3af8bcbde1` |
| `results/setup.json` | per-frame preprocessing, 15 samples/class | `55a06479faa92815144d9c917e0c2ff9840b2ecf4db7c9121c2735f28f79ae26` |
| `results/cost-model.json` | fitted terms, crossings, break-evens | `9dfe725f536c4eb90cd19cbf70ec93f1392fc9971be032c2a8dc040197977902` |
| `results/public-equivalence.json` | 45/45 public-API check | `9569309e41d1781dd7274e8e95a3ae5a9ec3eb9280ac7b12adfd44b1039083c1` |
| `results/build-facts.json` | store build facts per class | `86c12b7304bb994fe6393b900ec5efce0bb60b74b1b2e74e3e5127f7fa820d51` |
| `results/run.log` | the measured run's log | `5fe0a33bf60f369c2ac5b253bb33bc4f62858a8f414ce9b2668a68ad922dea75` |
| `PRIOR-ART.md` | Stage C screen | — |

```bash
python3 -m venv .venv-cost && .venv-cost/bin/pip install zstandard==0.25.0
.venv-cost/bin/python research/cdg-cost-002/pilot.py            # exploratory
.venv-cost/bin/python research/cdg-cost-002/controls.py        # amended controls
.venv-cost/bin/python research/cdg-cost-002/measure.py         # 3 rounds x 2 profiles
.venv-cost/bin/python research/cdg-cost-002/setup_measure.py   # per-frame cost
.venv-cost/bin/python research/cdg-cost-002/cost_model.py      # fit and crossover
.venv-cost/bin/python research/cdg-cost-002/public_equiv.py    # public-API check
```

Each measured run executed once. No run was repeated to move a number. The stores
are rebuilt deterministically by `measure.py` from the seed.

## 11. Decision

**REVISE.**

The measurement stands: controls passed after a disclosed amendment, 324 / 324
cells and 45 / 45 public checks are exactly equivalent, and the crossover is
resolved well above the 0.0032 resolution floor in two classes and both profiles.
What must change is the claim and two terms, not the data:

1. **The claim must be stated as (frame size, byte selectivity, token count,
   reuse count, cache state), not as a selectivity threshold.** §6.3 is the
   evidence: same bytes, same blocks, opposite sign.
2. **`A` is not stable enough for the reuse bound.** 20.6–113.5 ms of range on a
   `fsync`-dominated cost means §7.2's numbers are a property of this filesystem.
   A second filesystem and a second machine are needed before that table is
   defensible.
3. **The fitted model needs the S5 block-size effect.** `χ` measured 0.485
   against a predicted 0.391 µs/B because block bytes and block decode rate are
   not independent in a rank-ordered layout; a per-block term, not a per-byte
   one, is the honest form at that scale.

Reaching **READY_FOR_INDEPENDENT_REVIEW** needs: one more machine and one more
filesystem for `A` and `c_r`; block size B ≠ 32; and a natural-language corpus
with a measured rank curve, to test whether `κ` and the crossing survive a
different token distribution.

**Head sha, frozen protocol, controls, and what could not be measured** are in
§10 and in the receipt below.

---

### Receipt

* measurement head sha: `ff6111698be7f8418987dca9d9241586e730737e` (the commit
  that added this report and every measured file). The receipt commit is the one
  that carries this line; `git log -1` names it.
* frozen protocol: `PROTOCOL.md`, sha256
  `34c2a60f95903b5b6f6b2eb07e50308386256bf478f216866bd015aa98081e8a`, commit
  `a596b8d`, which predates every measured file.
* amendment: `PROTOCOL-AMENDMENT-1.md`, commit `85136c5`, which also predates
  every measured file.
* controls: 4 / 4 pass; null [0.9950, 1.0015], unit2 [0.4959, 0.5044], unit8
  [0.1247, 0.1267], blocks_half [0.8009, 0.8066] against its own byte ratio
  0.8017; resolution floor 0.0032.
* per-region numbers with their machine: §6.1–§7.3, machine `lqjlb0zijj`,
  kernel 7.0.0-38-generic, 2 vCPUs, CPython 3.12.3.
* resources: 263 s total CPU, 259.8 s for the measured run, 58.8 MB peak RSS.
* artifact hashes: §10.
* could not measure: a second machine, a second filesystem, a real storage tier,
  an object store, another block size, an authentic corpus, and a stable
  publication cost.
