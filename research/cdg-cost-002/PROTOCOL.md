# CDG-COST-002 — protocol, frozen before any measured run

Status: **frozen.** This file is committed before any measured run exists. The
commit that adds it is the freeze point; its sha256 is recorded in `REPORT.md`
and in every result file. No clause below changes afterwards.

Work order: CDG-COST-002, owner the research lead. Zero spend, no paid API, no
paid data, local and synthetic archives only. No product default changes, no
manuscript text, no merge; a draft PR only.

## 0. What this task is not

It does not re-measure CDG-SCALE-001 and it does not present that record's
numbers as general. It cites them, with their limits, in
`research/cdg-scale-001/REPORT.md` §2 and §6. It does not continue the closed
interval-index or pruning lines.

The question is narrower than "is a partial read faster": **for which frame
sizes, query selectivities and cache states does a partial read beat a full read,
by how much, and which measured term dominates in each region.**

## 1. Hypotheses, and the null they must beat

* **H1 (existence).** A crossover exists in this synthetic family: for some
  (frame size, selectivity, cache state) the partial read is faster and for
  others it is slower.
* **H2 (shape).** The crossover is set by a per-frame preprocessing term, a
  per-query fixed term and a per-block marginal term. Frame size moves the
  per-query comparison; reuse ρ moves the preprocessing term; token rank moves
  the marginal term because block bytes are unequal.
* **H3 (region of loss).** Partial reads lose on the smallest frames, at high
  byte selectivity, and when the in-process caches are already resident.
* **H4 (dominance).** The dominant saving is decode, not bytes read; the dominant
  cost of the partial path is the region decode, not the index I/O.

**Null for every comparison:** the two paths cost the same on the same query and
the same frame. A paired ratio whose 95% interval contains 1.0 is not evidence of
a difference, and no region is claimed inside the instrument's resolution floor
(§5.3).

## 2. Fixed quantities

* Store: the merged engine, `Engine(source_mode="cdc", source_frame_size=4096)`,
  one commit generation, built with the flag off, side-cars added afterwards once
  by `Engine.publish_sidecars(32)`.
* Read paths: `frame_read="full"` (the default, unchanged) against
  `frame_read="block"`, `frame_block_records=32`, 16 MiB budget — the merged
  defaults. No product code is edited by this task.
* Query unit: one frame, one set of `k` distinct token ids, answered by
  `Engine._count_positional`, which is the call both paths use. Exact output
  equivalence is the count **and** the occurrence starts.

## 3. Corpus family

One generator (`corpus.py`), one seed (`20261215`), a 2,000-word synthetic
vocabulary with Zipf-like rank weights, two revisions per document, three
documents per class, five size classes. The only swept variable inside the family
is the number of words per revision:

| class | words per revision |
|---|---:|
| S1 | 250 |
| S2 | 1,000 |
| S3 | 4,000 |
| S4 | 16,000 |
| S5 | 64,000 |

`PILOT.md` records the frame bytes each class produced before the freeze
(1.2 KB → 231 KB). The reported frame bytes are measured again in the run.

## 4. Selectivity levels and why they are two families

Six levels, applied to every active frame of every class:

| level | token set |
|---|---|
| `rand1`, `rand4`, `rand16` | 1 / 4 / 16 distinct ids drawn uniformly without replacement from the frame's distinct ids, by a seeded RNG |
| `hot1`, `hot4` | the 1 / 4 ids with the most positions in that frame |
| `all` | every distinct id in the frame |

The pilot showed that block bytes are unequal across token rank (§PILOT.md), so a
level named by term count is not a level of byte selectivity. Every cell
therefore reports three measured selectivities (bytes, blocks, records) and the
byte selectivity θ is the axis of the crossover.

## 5. Controls, run before any measured run

### 5.1 Arms

Three arms decode the same frame's own block payloads through the same code
path; only the number of blocks decoded differs, so the difference is known by
construction and is reported as a byte count:

| arm | arm A decodes | arm B decodes | expected ratio |
|---|---|---|---|
| null | every block | every block | 1.0 |
| half | every block | first half | 0.5 |
| eighth | every block | first eighth | 0.125 |

40 interleaved pairs per arm, seeded coin, on class S4.

### 5.2 Pass conditions (frozen)

| arm | accept band for the 95% interval of the median ratio |
|---|---|
| null | [0.90, 1.10] and the interval contains 1.0 |
| half | [0.40, 0.62] |
| eighth | [0.08, 0.18] |

All three must pass. **If any arm fails, no crossover number is reported and the
decision is BLOCKED.** A failing positive control is not fixed by widening the
band.

### 5.3 Resolution floor

The null arm's 95% interval half-width is the resolution floor, reported with
every result. Two regions whose measured medians differ by less than twice that
width are not claimed as different.

## 6. Measured run

### 6.1 Profiles and cache states

Two profiles on one machine — this is **not** two machines and no second machine
was reached:

* `warm` — the OS page cache is left alone. This is the merged record's profile.
* `dropped` — `posix_fadvise(POSIX_FADV_DONTNEED)` on the frame file and on its
  side-car before every read. This adds a real storage read, so it is a
  storage-latency profile and not a second machine.

Two cache states per cell:

* `cold` — every in-process cache cleared before the read (the decision pairs);
* `resident` — the same read repeated immediately with those caches populated
  (the residency term, 2 repeats).

### 6.2 Design

Paired and interleaved. For each pair a seeded coin decides which path runs
first; both paths then answer the same token set on the same frame. 8 pairs per
cell, 6 levels × 3 documents × 5 classes per (round, profile), 3 rounds, both
profiles. Every pair is checked for exact equivalence; a mismatched pair
invalidates the cell and the run is not reportable.

Additionally, one public-API equivalence check per class per round:
`count_phrase` on one `rand1` word against both engines must agree on the total
count and on the entry tuple.

### 6.3 Order and seeds

Rounds ascend, profiles in the order `warm`, `dropped`, classes ascending S1→S5,
levels in the fixed order above, documents in document order. No sample is
replaced, no run is repeated to move a number. Sample seeds derive from
`20261215` and the cell name; the same token sets are used in every round and
profile.

## 7. Metrics

1. **Paired latency** per cell: both arms' median and mean, the median paired
   ratio, its 95% interval (4,000-resample percentile bootstrap over pairs), and
   the count of pairs where the partial read was faster.
2. **Residency ratio**: the resident repeat's partial over full ratio.
3. **Byte selectivity** θ = frame bytes fetched / frame bytes, from the
   mechanism's own read set, and blocks fetched.
4. **Parts of one read**, each as its own timed call: side-car read + digest +
   header parse (`t_index`), body with the index resident (`t_body`), the frame
   read alone, the full decode alone, per-region decode and per-region digest at
   the frame's own region sizes, and the intersection alone.
5. **Per-frame preprocessing**: side-car build and its durable write, per frame.
6. **Side-car bytes** per frame and as a share of frame bytes.
7. **Resources**: wall clock, user and system CPU, `VmHWM`, total `rchar`.
8. **Equivalence**: per pair, count and occurrence starts must be identical.

## 8. Cost equation

For one query naming `k` token ids on one frame of `F` bytes:

```
C_full    = o_f + F·(c_r + c_df)
C_partial = o_p + κ·k + S·c_r + v_S + F_h·c_r + e·(R̄·c_r + v_R + d_R) + q + A/ρ
```

| term | unit | kind | how it is obtained |
|---|---|---|---|
| `F` | B | per frame | frame file size |
| `S` | B | per frame | side-car bytes in the manifest entry |
| `A` | µs | **per frame** | measured side-car build + durable write |
| `ρ` | queries/frame | **per reuse** | a parameter; reported at 1, 10, 100 |
| `o_p`, `κ·k`, `q` | µs | **per query** | fitted intercept of the partial arm, its fitted per-token term (the side-car does one binary search per token id, independent of the blocks those ids land in), and the measured intersection |
| `o_f` | µs | per query | measured median of the full arm |
| `e` | blocks | per query | counted from the side-car read set |
| `R̄` | B | per block | postings bytes / blocks, counted |
| `c_r` | µs/B | per byte | measured read-only call at that frame size and profile |
| `c_df` | µs/B | per byte | measured full decode-only call |
| `d_R` | µs/B | per byte | measured per-region decode |
| `v_S`, `v_R` | µs | per query | measured side-car call and per-region digest |

Derived crossover (blocks, then bytes):

```
e*(ρ, k) = (o_f + F·(c_r + c_df) − o_p − κ·k − S·c_r − v_S − F_h·c_r − q − A/ρ)
           / (R̄·c_r + v_R + d_R)
θ*(ρ, k) = e*(ρ, k)·R̄ / F
```

A partial read can only win where `e*(ρ) ≥ 1`. The smallest frame at which that
holds is the frame-size bound this report defends:

```
F_min(ρ) = (o_p + S·c_r + v_S + A/ρ + β) / (c_r + c_df),     β = R̄·c_r + v_R + d_R
```

`o_p`, `κ`, `o_f` and the intercept/`κ`/`β` split are **fits to measurements**
(ordinary least squares over the cells of one class and profile, with `k` and `e`
as regressors) and are labelled as fitted wherever they appear. Every other term
is a timed call or a counted byte.

## 9. Decision rule

The run is reportable only if all controls pass and every measured pair is
equivalent. Then:

* the crossover is stated per class, per profile and per ρ, with ranges over the
  three rounds rather than single medians;
* the region of loss is stated with its measured ratios, including small frames
  and high selectivity;
* a term is called dominant only if its measured share exceeds half of the
  modelled cost in that region;
* **READY_FOR_INDEPENDENT_REVIEW** needs the crossover to be resolved above the
  resolution floor in at least two classes and both profiles;
* **REVISE** if the crossover is resolved but the claim must be narrowed — for
  example if the loss region is wider than the win region;
* **KILL** if the partial path is never faster outside the resolution floor, or
  if any measured pair differs;
* **BLOCKED** if a control fails.

## 10. Caps and resource logging

| item | cap | action if hit |
|---|---:|---|
| exploratory pilot CPU | 30 min | stop; record |
| measured run CPU | 25 min | stop; report what finished |
| measured run wall | 45 min | the same |
| work directory on disk | 200 MB | the same |

Pilot actually used: 5.05 s of CPU, 24.2 s wall, 64.8 MB peak RSS (`PILOT.md`).
The measured run's wall, CPU, `VmHWM` and `rchar` are written into every result
file.

## 11. What this protocol cannot establish

1. Nothing about authentic corpora. The family is synthetic, with a Zipf-like
   rank distribution and one vocabulary size.
2. Nothing about a second machine. Both profiles run on the same 2-vCPU VM.
3. Nothing about a real storage device latency distribution: `dropped` shows the
   effect of the kernel fetching from the local block device, not of an SSD, HDD,
   network volume or object store.
4. Nothing about a block size other than B = 32.
5. Nothing about concurrent readers, and nothing about the warm-workload case
   beyond describing it.
6. The preprocessing term `A` is measured on this filesystem and includes its
   `fsync`; it is not a model of a different durability configuration.
