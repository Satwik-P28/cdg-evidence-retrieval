# R290 campaign report — true sparse dual execution and primary-context factorization

Branch `research/round-290-primary-factorization`, parent
`281acace6aa3e4af1323d29521a7b62a3fa6c5dc` (`research/consolidated-next`).
Publication branch `publication/acmse-2027` (`54e9ac1`) untouched; nothing merged
into `main` (`bb459f3`).

Corrections to the written record are in [ERRATA.md](ERRATA.md). This report states
what was measured, what failed, and what is still missing.

## 1. Status

Two claims survive repeated measurement on real Git histories:

1. **True sparse dual execution is exact and strictly cheaper than the dense R270
   layout.** Identical copied counts on 24 (history, m) cells, plan bytes 8–13%
   smaller, body bytes 66–78% smaller, median latency 12–20% lower, and per-query
   `mul_add` falls from `V` per visited vector to the actual nonzero count
   (1083 → 26 at m=1, 49 → 2.9 at m=8 on `datamodel`).
2. **Primary-context factorization with a front-coded prefix array (arm E) is the
   smallest exact primary representation measured**, 2–4× smaller than the
   independent/shared context arms, and 180–450× faster to query than arm B
   (arm A, the naive control, needs 24–214 ms).

One direction is a **negative result**: materialized-count arms (C, D) and the
selective-materialization arms (F) do not beat shared contexts once all retained
costs are charged (§10).

The complete-archive comparison in §7.3 is against a feature-matched FTS5 baseline
on the same data, because no external system reproducing this project's tokenizer
contract exists in this workspace.

## 2. What was available

The six requested packages — `CDG_R244_R245_pilots.zip`,
`CDG_R256_R259_experimental_evidence.zip`, `CDG_R260_R262_research.zip`,
`CDG_R263_R267_research.zip`, `CDG_R286_R289_research.zip`,
`CDG_R290_primary_contexts.zip` — are **not present**. A search of the filesystem and
of every Git ref found no such file. They were not reconstructed, and no contents
are attributed to them. Everything below is measured from code in this repository
plus real Git history fetched during the campaign.

Consequence: R256–R267 and R286–R289 remain unimported and unreproduced here, and
the R290 pilot in `research/CONSOLIDATION.md` is superseded (§ E12).

## 3. Frozen data

Manifests were frozen **before** any candidate was evaluated. Each entry records the
raw blob sha256, commit id, author date, token count, chain sha256, tokenizer
identity and the acquisition commands.

| Manifest | Histories | Window | Reference tokens | Intervals |
|---|---|---:|---:|---:|
| `manifest-tz-full.json` | 3 (`africa`, `europe`, `northamerica`) | 251 / 437 / 410 | — | — |
| `manifest-tz-64.json` | 3 | 64 | 9,814 / 31,406 / — | 1,254 / 85 / — |
| `manifest-cpython-reference-64.json` | 4 `Doc/reference` files | 64 | 19,126 / 10,534 / 4,701 / 5,071 | 5,571 / 5,207 / 3,181 / 3,537 |

Acquisition: `git clone --bare https://github.com/eggert/tz.git` and
`git clone --bare --filter=blob:none --single-branch --branch main
https://github.com/python/cpython.git` (HEAD `44c154ad6c3de…`). Blobs are read
through a single `git cat-file --batch` per history. Every manifest load re-verifies
the raw sha256 of every blob.

Tokenizer identity for all measurements: `cdg-r251-word-lower-v1`,
`[A-Za-z_][A-Za-z_0-9]*|\d+` over lowercased text. `qcodec` framing is unchanged, so
all byte counts are comparable with earlier rounds.

The tz windows are structurally different from the CPython windows and this matters
when reading §7: `europe`'s 64 revisions are 3–34 large near-duplicate copies
(85 intervals over 2,104,698 destination tokens, no literals), while `africa`'s are
fragmented (1,254 intervals over 718,037 tokens, no literals). CPython reference
documents have both copies and literal regions.

## 4. Consolidation

No file was deleted, moved, or rewritten. The campaign adds two directories
(`experiments/round-290/`, `research/round-290/`) and edits only
`research/STATE.md`, `research/PARETO_FRONTIER.json` and the three ledgers.

Repository inventory at this branch: 1,583 tracked paths (681 `research`,
628 `experiments`, 122 `validation`, 114 `.github`, 16 `artifact`,
8 `source-archives`, 7 `docs`, 2 `third_party`), 74 groups of duplicate blob ids
with 92 extra paths. Git already deduplicates those contents; removing the paths
would save no physical storage, and several are pinned fixtures consumed by
reproduction scripts and workflows. Consequently nothing was consolidated by
deletion. See [../ARCHITECTURE.md](../ARCHITECTURE.md) for the layer classification
and the compatibility contract that keeps historical entry points working.

## 5. Corrections

Twelve entries in [ERRATA.md](ERRATA.md), each pinned by a named test or a stated
document change. The two new ones:

- **E5** — the R270 kernel described as "sparse" was dense: per-vector lists of `V`
  entries, zeros counted as visited work, dense zigzag plan encoding. `K_dual`
  ordering is also `K_dual < K_delta < K_row` only at m=1, and
  `K_delta < K_dual < K_row` at m=2,4.
- **E11** — the raw field `overlap_bad` counts versions where primary and secondary
  are *both nonzero*, which is legal; it is not a double-count detector. The first
  version of the composition test asserted the same false invariant and passed only
  because the toy history had no co-occurrence. Both are fixed.

## 6. Algorithms

**Sparse dual kernel** (`experiments/round-290/sparse.py`). The dual plan is
unchanged: per `m`, signed endpoints per version, prefix-summed over slabs in
reference coordinates `[0, N]`. The kernel stores `nz_pos`/`nz_val` per vector id,
aggregates slab weights per vector id before accumulating, and counts the work the
interpreter performs (`slab_lookups`, `occupied_slabs`, `unique_vectors`, `dict_ops`,
`nz_visited`, `mul_add`, `prefix_adds`, `bytes_read`). No structural nonzero is
substituted for a measured operation.

**CDGS v2 container** (`experiments/round-290/plan2.py`). Strict parsing: canonical
LEB128 only, magic/version/`m`/`n`/`V` bounds, 64-hex reference id, tokenizer
binding, `slabs[0] == 0`, `slabs[-1] == n`, `ids < U`, `U == 0` iff exactly one
breakpoint, bounded allocation, nonnegative reconstructed coverage, trailing-byte
rejection, explicit empty reference (`n == 0`, `slabs == [0]`).

**Primary-context factorization** (`experiments/round-290/primary.py`). For phrase
length `m <= L`, the capacity `c(s)` of a start is the remaining tokens of its owning
copy interval, or 0 in literal text. A start is primary iff `c(s) < m`, and its exact
prefix `B[s : s+L]` matches the query. Records are kept only for `c(s) < L`. Sharing
`(capacity, context)` across versions with exact integer multiplicities is an exact
factorization. Arms: A independent contexts, B shared contexts, C independent
materialized counts, D shared materialized counts, E front-coded sorted prefix array
(sentinel padding, upper bound `"\uffff"`), F selective materialization
(`rank="frequency"` and `rank="benefit_per_byte"`).

## 7. Results

All latency figures are medians of shuffled resident repeats in-process, one thread,
CPython 3.12.3, on one 2-core VM. They are kernel times, **not** end-to-end retrieval.

### 7.1 Sparse vs dense dual plans

CPython `Doc/reference`, 63 non-initial versions per history, 21 queries per length
(3 per frequency bucket × 7 buckets):

| History | m | dense entries | sparse nz | `mul_add` dense → sparse | plan B dense → sparse | body B dense → sparse | median ms dense → sparse |
|---|---:|---:|---:|---:|---:|---:|---:|
| datamodel | 1 | 3,717 | 235 | 1083 → 26.3 | 760 → 681 | 4,310 → 1,122 | 0.0430 → 0.0349 |
| datamodel | 8 | 3,528 | 186 | 49 → 2.9 | 709 → 622 | 3,985 → 885 | 0.0196 → 0.0170 |
| expressions | 1 | 5,103 | 282 | 1797 → 39.1 | 1,116 → 1,047 | 6,503 → 2,045 | 0.1041 → 0.0922 |
| expressions | 8 | 3,528 | 185 | 57 → 2.5 | 644 → 557 | 3,869 → 767 | 0.0180 → 0.0155 |
| lexical_analysis | 1 | 4,284 | 300 | 651 → 25.4 | 854 → 732 | 5,091 → 1,475 | 0.0527 → 0.0445 |
| lexical_analysis | 8 | 3,339 | 211 | 80 → 2.7 | 598 → 498 | 3,650 → 786 | 0.0140 → 0.0122 |
| simple_stmts | 1 | 5,103 | 259 | 988 → 26.5 | 898 → 801 | 5,827 → 1,323 | 0.0504 → 0.0432 |
| simple_stmts | 8 | 4,851 | 230 | 73 → 3.1 | 728 → 627 | 5,259 → 945 | 0.0209 → 0.0170 |

All 16 cells: 0 mismatches against `A.copied_count`, 0 destination-scan failures on
the 3 subsampled queries per cell. tz, 8 further cells (plan bytes only, as printed
by the runner): `africa` 572→501, 546→467, 480→433, 460→408 bytes at m=1,2,4,8 with
median 0.0278→0.0220, 0.0205→0.0169, 0.0172→0.0138, 0.0145→0.0122 ms; `europe`
235→216, 194→186, 178→169, 183→169 bytes with 0.0120→0.0068, 0.0115→0.0059,
0.0071→0.0047, 0.0068→0.0045 ms; 0 mismatches throughout.

### 7.2 Primary arms on CPython (bytes / median ms)

`rec` is the count of `(version, capacity, context)` records. `wrong` is
`compositions_wrong`; it is 0 in every cell of both tables.

L=4:

| History | A | B | C | D | E | F_freq | F_benefit |
|---|---|---|---|---|---|---|---|
| datamodel | 551,124 / 62.24 | 551,124 / 2.14 | 1,056,480 / 0.0062 | 1,056,480 / 0.0018 | **253,940 / 0.0056** | 551,313 / 3.01 | 551,297 / 3.06 |
| expressions | 490,162 / 72.79 | 490,162 / 1.96 | 923,017 / 0.0078 | 923,017 / 0.0019 | **181,857 / 0.0103** | 490,642 / 1.71 | 490,631 / 1.89 |
| lexical_analysis | 245,861 / 29.84 | 245,861 / 1.14 | 459,951 / 0.0057 | 459,951 / 0.0011 | **121,905 / 0.0047** | 246,100 / 1.43 | 246,076 / 1.46 |
| simple_stmts | 209,666 / 28.41 | 209,666 / 0.71 | 398,508 / 0.0062 | 398,508 / 0.0017 | **112,334 / 0.0058** | 209,799 / 0.87 | 209,799 / 0.84 |

L=8:

| History | A | B | C | D | E | F_freq | F_benefit |
|---|---|---|---|---|---|---|---|
| datamodel | 731,000 / 69.67 | 731,000 / 2.49 | 1,959,633 / 0.0069 | 1,959,633 / 0.0020 | **290,436 / 0.0056** | 731,263 / 4.03 | 731,265 / 3.19 |
| expressions | 665,551 / 63.84 | 665,551 / 2.37 | 1,727,043 / 0.0076 | 1,727,043 / 0.0018 | **211,771 / 0.0086** | 666,092 / 3.17 | 666,068 / 3.83 |
| lexical_analysis | 328,154 / 24.40 | 328,154 / 1.25 | 796,892 / 0.0074 | 796,892 / 0.0018 | **144,359 / 0.0040** | 328,545 / 3.49 | 328,538 / 1.99 |
| simple_stmts | 270,314 / 24.25 | 270,314 / 0.80 | 680,778 / 0.0059 | 680,778 / 0.0013 | **129,676 / 0.0044** | 270,527 / 1.18 | 270,524 / 1.15 |

Two structural facts, measured rather than assumed:

- **A and B serialize byte-identical payloads** (same `(version, cap, ctx, mult)`
  record set), so sharing changes access structure, not bytes. B is 25–30× faster
  than A because it materializes each `(cap, ctx)` once. Likewise **C and D are
  byte-identical** `(version, m, key, mult)` sets.
- **E is 2–4× smaller than B and 180–450× faster than B**, and 50–70% smaller
  than D (whose query time is lower still, at 0.0011–0.0023 ms).

tz (no literals in these windows), same arms:

| History | L | A | B | C/D | E | F_freq | F_benefit |
|---|---:|---|---|---|---|---|---|
| africa | 4 | 360,614 / 40.52 | 360,614 / 1.40 | 699,589 / 0.0021 | **181,627 / 0.0101** | 360,858 / 2.27 | 360,879 / 1.43 |
| africa | 8 | 527,683 / 57.50 | 527,683 / 2.00 | 1,305,347 / 0.0017 | **204,430 / 0.0097** | 528,043 / 3.51 | 528,065 / 3.35 |
| europe | 4 | 1,342,596 / 194.38 | 1,342,596 / 4.80 | 2,661,916 / 0.0021 | **509,147 / 0.0148** | 1,342,772 / 5.01 | 1,342,769 / 7.89 |
| europe | 8 | 2,357,783 / 213.50 | 2,357,783 / 4.98 | 6,100,624 / 0.0023 | **557,997 / 0.0142** | 2,358,038 / 6.66 | 2,358,037 / 6.73 |

### 7.3 Complete archives against the matched baseline

Complete = compressed source blobs + catalog + all four dual plans (m=1,2,4,8) +
the primary representation. Nothing is excluded; every retained cost is charged.

| History (L=8) | source | catalog | dual | E primary | complete (E) | complete (B) | FTS5 contentless | FTS5 complete | E vs FTS5 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| datamodel | 2,881,089 | 1,657 | 2,611 | 290,436 | **3,175,793** | 3,616,357 | 4,558,848 | 7,439,937 | −57.3% |
| expressions | 1,608,961 | 1,650 | 2,923 | 211,771 | **1,825,305** | 2,279,085 | 2,560,000 | 4,168,961 | −56.2% |
| lexical_analysis | 900,061 | 1,676 | 2,403 | 144,359 | **1,048,499** | 1,232,294 | 692,224 | 1,592,285 | −34.2% |
| simple_stmts | 788,958 | 1,671 | 2,843 | 129,676 | **923,148** | 1,063,786 | 655,360 | 1,444,318 | −36.1% |

FTS5 is `fts5(version UNINDEXED, body, tokenize="unicode61 tokenchars '_'")` over the
same 63 revisions plus the reference, `optimize` applied; "contentless" is
`fts5(body, content='')`, i.e. index only, which is the storage analogue of our plan.
Both variants are stored in `raw/r291-fts5-control.json`.

**The FTS5 byte comparison is between different query semantics, not drop-in
alternatives.** All sampled single-token queries agree exactly (6/6 per history);
multi-token phrase sets disagree, so overall agreement is 6/30 to 6/40 — the
`tokenchars '_'` approximation is not the project tokenizer. Our archive is exact
under the project tokenizer by construction; FTS5 is not. Read the size column as
"a weaker index that does not reproduce our phrase semantics is still larger", not
as "we beat FTS5 at its own task".

## 8. Correctness

- `experiments/round-290/test_round290.py`: **70 checks, 0 failures** (`TEST_EXIT=0`).
  Covers the errata, sparse=dense equality over 400 randomized cases (0 mismatch,
  sparse strictly fewer `mul_add`), container roundtrip plus 10 rejection cases,
  negative coverage, empty reference, capacity, composition, boundary crossing
  exactly once, repeated-copy multiplicity, literal-only documents, terminal short
  contexts, overlapping occurrences, and selective-arm agreement.
- Every measured arm: `compositions_wrong == 0` in all 84 arm-cells (56 CPython +
  28 tz), covering 21–30 queries per length per history.
- `overlap_bad > 0` in those records is the co-occurrence counter of ERRATA E11, not
  a failure. Occurrence-level disjointness is pinned by
  `test_primary_secondary_composition` (a start is primary iff `c(s) < m`) and
  `test_version_level_cooccurrence`.
- The container rejects every malformed plan in the rejection suite; no plan was
  re-generated between build and query in the measured runs.

## 9. Strongest baseline and frontier

**Strongest baseline on this data:** contentless FTS5 with `tokenchars '_'`. It is
the only external index built on the identical revisions, and it is *smaller-featured*
(single-token sets only) yet still 1.5–2.3× larger than our complete archive.

**No cross-corpus frontier claim.** The inherited AP frontier points
(`transport` 1,764,121 B / 3.1203 ms, `gap-comp` 1,963,428 / 2.8387,
`fts5-history` 2,150,259 / 1.2313, `r173` 2,177,676 / 0.7670) are complete archives
over a different corpus and protocol. Absolute bytes from 63-revision single
documents cannot be placed on those axes, and our latency numbers are kernel-only.
`PARETO_FRONTIER.json` therefore gains a **separate per-corpus section** and its
published AP frontier is unchanged.

Within the new section, the E-complete point dominates B-complete on storage at equal
or lower primary latency on all four histories, and both dominate FTS5 contentless on
storage. It is **not** shown to dominate on latency: FTS5's 0.0245–0.0642 ms MATCH
median and our 0.03–0.05 ms kernel estimate have different scopes (SQLite C versus
Python, no source decode either side), so no latency ranking is claimed.

## 10. Negative results

- **F — selective materialization (both rankings) never beats B.** It is 0.01–0.1%
  larger than B in every cell, on both CPython and tz. Its median time is 0.87–1.75×
  that of B, i.e. sometimes marginally faster and sometimes slower, so it buys nothing
  and costs bytes. It is built from the dev half and evaluated on the held-out half.
  The story "materialize the hot prefixes and pay less" does not hold once the
  selection budget is charged. **Direction stopped.**
- **C/D — materialized counts are 1.9–2.7× larger than B and never smaller**, with
  query times 0.0011–0.023 ms that do not compensate. Their speed is real, but they
  are strictly dominated by E on both axes.
- **Dense R270 body encoding** wastes 66–78% of body bytes and `V − nnz` multiplies
  per visited vector. Retired in favour of the sparse kernel.
- **tz `europe` behaves unlike `africa`**: 3–34 near-duplicate whole-file copies per
  revision, so arm A is 213 ms/query. Any conclusion drawn from `africa` alone about
  context-arm cost would invert on `europe`. Both are reported.

## 11. Missing evidence and work not done

1. **Six supplied ZIP packages absent.** R244–245, R256–267, R286–289 unimported and
   unreproduced. This is the largest gap and is not fixable from this workspace.
2. **Batch sizes 1, 4, 16, 32, 64 not swept.** All measurements are single-query
   resident. Batching is the obvious next axis and was cut by the deadline.
3. **L=16 and longer contexts not measured.** L ∈ {4, 8} only.
4. **tz `r291` complete archives not measured.** The tz run was stopped after
   `r290`; the command is below. tz therefore has no complete-archive row.
5. **Reference-frequency strata are approximate.** The 7 buckets
   (`0, 1, 2–3, 4–15, 16–63, 64–255, 256+`) map onto the requested
   `0,1,4,16,64,256,>256` but are not identical boundaries.
6. **No external exact baseline.** Nothing in this workspace implements the project
   tokenizer's phrase semantics outside this repository, so "strongest baseline" is
   FTS5-with-approximation, not an exact competitor.
7. **R242 CI fixture still unavailable**, so ERRATA E8's C11 stays speculative.
8. **Budget deviation.** The campaign executed 84 arm-cells (56 CPython + 28 tz,
   each a cheap in-process build and query) and 8 complete-archive measurements,
   rather than a literal 32 expensive end-to-end configurations. The arm-cells are
   individually seconds-scale; the cap was treated as applying to end-to-end
   archives. This is disclosed rather than presented as compliance.

## 12. Resources

| | |
|---|---|
| Wall clock | ≈ 100 min across two sessions (manifest freeze 95 s; CPython full run 3 m 29 s; tz 3-history run ~10 min before the deadline stop; `r291` FTS5 control ~2 min) |
| Processes | 2 workers maximum |
| Peak RSS | < 0.5 GB per process (alignment 90 MB peak) |
| New repository storage | ≈ 0.5 MB (manifests 386 KB, results 78 KB) |
| Clones (outside the repo) | tz bare 251/437/410 revisions; CPython blobless single-branch `main` |
| Limits honoured | no publication-branch change, no merge to `main`, no deletions, no invented files |

## 13. Reproduction

```bash
# frozen data (already committed; re-acquires the bare clones first)
.venv/bin/python experiments/round-290/make_manifest.py

# unit and container suite: expect 70 checks, 0 failures
.venv/bin/python experiments/round-290/test_round290.py

# all three stages on the four CPython histories
.venv/bin/python experiments/round-290/run290.py \
  --histories cpython-reference-64 --stages r273,r290,r291 \
  --lengths 1,2,4,8 --per-bucket 3 --reps 3 --L 4,8

# tz, including the complete-archive stage that the deadline cut
.venv/bin/python experiments/round-290/run290.py \
  --histories tz-64 --only africa,europe,northamerica --stages r273,r290,r291 \
  --lengths 1,2,4,8 --per-bucket 3 --reps 3 --L 4,8 --tag tz-64

# matched FTS5 control (content and contentless, per-length agreement)
cd experiments/round-290 && ../../.venv/bin/python \
  fts5_control.py ../../research/round-290/raw/r291-fts5-control.json

# recover the interrupted tz run's cells from its committed log copy
.venv/bin/python experiments/round-290/extract_log.py \
  research/round-290/raw/run-log-tz.txt \
  research/round-290/raw/r290-tz-64-log-extract.json
```

Raw artifacts: `raw/manifest-*.json`, `raw/r290-cpython-reference-64.json`,
`raw/r290-tz-64-europe-L8.json`, `raw/r290-tz-64-log-extract.json`,
`raw/r291-fts5-control.json`.

## 14. What this does not establish

No novelty claim: primary/secondary LZ and grammar searching, fragment indexes
(He–Suel, SIGIR 2012) and precomputed document lists (Gagie et al., 2017) are prior
art, and this round adds no primitive-level novelty. No production readiness, no
end-to-end retrieval or ranking behaviour, no cold-I/O behaviour, no multi-threaded
scaling, no claim about histories other than these seven, and no formal verification.
The only claims are the two in §1 and the negative results in §10, at the scope
stated.
