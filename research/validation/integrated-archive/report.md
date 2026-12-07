# Integrated Archive Claim Validation — report

**Disposition: `CLAIM NARROWED`, no further experiment justified.**

This is the second review cycle. The first head (`1a84950`) was returned `CHANGES REQUIRED` because
its Git baseline, cross-build accounting and missing-control estimates were materially wrong. Those
are corrected below, along with the manifest-derived screening the first version lacked. The
disposition is unchanged and now rests on corrected evidence.

The broad claim — ≥20% lower complete archive storage against the strongest applicable matched
storage incumbent on ≥2 authentic corpus families — is **not established**. It has not been
disproved by an authentic integrated experiment either: R130 tests the bounded-anchor **source**
layer, not the complete R151 source-plus-quotient mechanism, and the integrated mechanism has never
run on an authentic family. What has changed since the first version is that the manifest data now
make that experiment look unpromising before it is run.

| Item | Value |
| --- | --- |
| Base commit | `66642b93c674a4823bd8aff16134228c02399c85` |
| Base tree | `c14ee065451b22a0d936b1fda98e72ff8386ee38` |
| Branch | `research/integrated-archive-claim-validation` |
| First reviewed head | `1a8495063183f15f3aacb0df5509b0505a63edc5` (CHANGES REQUIRED) |
| Head | the commit adding these corrections; SHA reported in the pull request body |
| Merged? | No. Not merged, not self-approved. |

---

## 1. What changed in this correction cycle

| Review item | Correction | Where |
| --- | --- | --- |
| §5 Git baseline misrepresented | The 214,888,975 B total is **a Git-sourced archive with the full retrieval database**, not a bare pack. Components, shares, same-round comparison, decode/activation bounds and git version corrected. | §2 F4, `claim-ledger.md` C10, `baseline-contract.md` §2 |
| §6 cross-build accounting | The 26,189,856 B is **unallocated cross-build overhead**, not a measured provenance layer. The identity is exact; the 184,320 B is a separate source-policy overhead difference. | §2 F8 |
| §6 missing control | Two explicit counterfactuals with stated assumptions; 182,743,823 B is the effect-transfer estimate. Confirmed the harness already supports the missing arm. | §2 F9 |
| §4/§6 activation eligibility | The 1.5 activation gate was unsatisfiable by `anchor8` on BIPs (1.6530); eligibility is now depth ≤ 1 **and max decode ≤ 2.5**, with activation reported. | `baseline-contract.md` §9, `confirmation-protocol.json` |
| §3 manifest screening | Added manifest-derived exact-content redundancy for both authentic histories with a SHA-1/SHA-256 cross-check. | §2 F2, F10 |
| §3/§4 source compression | R148's 77,308,655 → 52,029,958 B payload reduction (**32.6984%**) is restored as its own result under its own comparator. | §2 F3 |
| §4 "exclusively deduplication" | Narrowed to: deduplication is the dominant **incremental** factor in R151 A→D, not the whole benefit of the archive. | §2 F1, `claim-ledger.md` C1 |
| §7 literature | Added verified citations: Anick & Flynn 1992; He/Yan/Suel 2009; He/Zeng/Suel 2010; He & Suel 2012; Bille et al. 2016; Bille & Gørtz 2020. | `claim-ledger.md` §"Prior art" |
| §7 Phase 0.2A corroboration | Bounded read-only corroboration of the archived headline from `measurements.csv` — the four **synthetic** S1–S4 families (`results.json` records `authentic_families: []`, so there are no authentic-family figures to corroborate). No Phase 0.2A evidence touched. | `phase-0.2a-corroboration.md` |
| §7 ingestion | R151's −17.10% median append time is reported beside the R153 query comparison. | §2 F5 |

### 1a. Second correction cycle (documentation only)

The report at `fcd6af5` was returned `CHANGES REQUIRED` for archival accuracy, with the numerical
corrections accepted. This cycle fixes four record errors and two framing errors; **no number
changed and no measurement was added**:

| # | Item | Correction |
| --- | --- | --- |
| 1 | Git transactional interpretation | The R142 coalesced arm is a **read-only finalized** representation, exactly like the Git arm. "Transactional append: yes" was wrong; the transactional property belongs to other CDG configurations, not to this comparison. |
| 2 | Pack construction path | `experiments/round-142/pack_archive.py` does not exist; the implementation is `experiments/round-134/pack_archive.py`, imported by R142. |
| 3 | Redundancy denominators | AP's 44.4866% counts **duplicate revision rows**; CPython/BIPs 1.2900%/0.1638% count **repeated source bytes**. The directly comparable revision shares are AP 44.487%, CPython 1.127%, CLARK 0.345%, BIPs 0.253%. |
| 4 | Prospective protocol | Retired as an unexecuted design record; its D-vs-B2 primary comparator still embedded the confounder the contract forbids. A new approved protocol is required if the direction reopens. |
| 5 | Literature priority | Anick & Flynn 1992 described as early foundational work, not as "the first" versioned indexing scheme. |
| 6 | Phase 0.2A deliverable | The supplementary record requested was the researcher model's literature report on IVM and signed multiplicities; that report was never received, so this directory carries arithmetic corroboration instead. The substitution is recorded as a limitation in §6. |

---

## 2. Findings

### F1 — The 28.63% is real, and it is the *incremental* effect of index deduplication

R151 is a clean 2×2 factorial (source-frame policy × index policy) and it separates exactly:

| Arm | Source policy | Index | Total bytes | Payload | Overhead | Index rows |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| A | bounded_anchor | per-revision | 220,334,630 | 52,029,958 | 168,304,672 | 74,364 |
| B | marginal | per-revision | 219,925,031 | 51,804,679 | 168,120,352 | 74,364 |
| C | bounded_anchor | quotient | 157,665,830 | 52,029,958 | 105,635,872 | 41,282 |
| D | marginal | quotient | **157,256,231** | 51,804,679 | 105,451,552 | 41,282 |

- Total effect D − A = **−63,078,399 B = −28.6285%**; the reported 28.63% reproduces.
- Index main effect **−62,668,800 B = 99.35%** of *this* reduction; source-policy main effect
  **−409,599 B = 0.65%**.
- **Interaction is exactly zero** (D − B − C + A = 0). The quotient saving is identical to the byte
  under both source policies.
- Payload is unchanged by the index factor: 52,029,958 B in A and C.

Three qualifications the first version got wrong or overstated:

1. **Scope of the 99.35%.** It is the attribution *of the A→D difference only*. It does not say that
   source compression is worth 0.65% of CDG's storage results in general; that is a different claim
   with a different comparator (F3).
2. **The 1,894.35 B per removed row is a net average effect**, not a measured physical size of a
   posting row: 62,668,800 B lost 33,082 index rows, and the quotient difference bundles FTS storage,
   catalogs, mappings and page allocation. R151 records no per-table byte breakdown, so the
   components cannot be separated. (R152's own per-table data suggests ≈2,023 B/row for the FTS
   component alone; that is a different build and is not a decomposition of this figure.)
3. **The mechanism is deduplication of repeated content**, and its size is a property of the corpus
   (F2, F10), not of the archive design.

### F2 — The mechanism's value is a function of exact-content redundancy

| Corpus | Revisions | Distinct contents | Duplicate **revisions** / revisions | Repeated **bytes** / raw bytes | Quotient index vs per-revision |
| --- | ---: | ---: | ---: | ---: | ---: |
| AP (index-only) | 74,364 | 41,282 | **44.4866%** | not computed | **−45.1113%** |
| AP (index-only) | 10,009 | 5,651 | 43.5452% | not computed | −43.27% |
| CLARK (index-only) | 1,161 | 1,157 | 0.3445% | not computed | **+1.4970% (larger)** |
| CPython (manifest) | 355 | 351 | **1.1268%** | **1.2900%** | not tested |
| BIPs (manifest) | 395 | 394 | **0.2532%** | **0.1638%** | not tested |

The two denominators are independent measures and must not be read as one series: the AP and CLARK
figures are the share of retained **revision rows** that repeat an earlier source, while the manifest
figures are the share of **bytes**. Where both exist (CPython, BIPs) they differ in both directions
(1.1268% vs 1.2900%; 0.2532% vs 0.1638%), and AP's repeated-byte share was never computed. The
screening conclusion is the same under either measure: authentic histories are unpromising workloads
for exact-content quotient indexing.

The two rows that matter for confirmation were missing from the first version and are now computed
from the committed R129 manifests (§F10).

### F3 — Source compression is a real result against its own comparator

The first version let "0.65% of A→D" eclipse the source result. R148, same AP cohort, gives the
correct comparison for the source layer:

| R148 policy | Compressed source payload |
| --- | ---: |
| Independent compressed snapshots (with dedup) | 77,308,655 B |
| Bounded-anchor compression | 52,029,958 B |

**−32.6984% source-payload reduction**, and **−10.2187%** on the complete archive (245,412,623 →
220,334,630 B). The R151 *marginal* policy adds only 0.65% on top of bounded-anchor. Those are two
separate claims: "an anchor-bounded delta layer beats compressed snapshots by 32.70% on payload" and
"choosing among four anchors instead of one adds ~0.2%". Only the first is a source-compression
result, and it is real.

### F4 — The Git-sourced archive is a retrieval-equivalent archive, not a bare pack (corrected)

The first version called 214,888,975 B "a plain Git pack with no positional index". That was wrong.
`experiments/round-142/news_native_pack.py` copies the finalized archive, substitutes Git SHA-1
pointers for the source representation, and keeps the retrieval database. The total decomposes as:

| Component | Bytes | Share |
| --- | ---: | ---: |
| Git compressed pack | 50,095,467 | 23.31% |
| Git pack index | 1,156,968 | 0.54% |
| Git auxiliary structures | 165,180 | 0.08% |
| **SQLite historical retrieval database** | **163,471,360** | **76.07%** |
| **Total** | **214,888,975** | 100% |

The component sum matches the recorded total exactly. Git version is recorded as **2.56.1**, and the
pack construction lives in `experiments/round-134/pack_archive.py` — imported by
`experiments/round-142/news_native_pack.py`, which puts `round-134` on `sys.path` — not in a
`round-142` file. That implementation runs `git pack-objects --window=10 --depth=<d>
--compression=9 --threads=1 --delta-base-offset --no-reuse-delta --no-reuse-object` and verifies the
pack with `git verify-pack -v`. The first version's claim that the command details were unavailable
was wrong, and the first correction cycle's path (`experiments/round-142/pack_archive.py`) was wrong
too; both are corrected here.

**The same-round comparison is the only valid one:**

| R142 finalized archive | Bytes |
| --- | ---: |
| Git depth-1 source representation + SQLite retrieval | 214,888,975 |
| CDG bounded-anchor coalesced | 215,190,054 |

Git is **0.1399% smaller** (301,079 B). Comparing 214,888,975 B with R151's 220,334,630 B mixes two
different builds (coalesced read-only frames vs transactional append) and is not a like-for-like
comparison.

**What legitimately distinguishes the arms**, per the implementation's own limitations list and the
recorded metrics:

| Property | Git depth-1 | CDG coalesced |
| --- | ---: | ---: |
| Max decode ratio | **32.589655** | 2.487654 |
| Max activation ratio | 19.108179 | 1.5 |
| Mean decode ratio | 1.397566 | 1.642834 |
| Transactional append equivalence | No (read-only finalized) | No (read-only finalized) |
| Cross-document / future-object delta selection | Yes (offline) | No (same-article anchors only) |

**Corrected interpretation.** Both arms in this comparison are **read-only finalized
representations**: `experiments/round-134/pack_archive.py` states in its own module docstring that
the Git arm is a "static/finalized baseline" with "no claim of equivalent incremental update or crash
semantics", and R142's limitations say the same of the coalesced CDG layout. Transactional append
parity is therefore **not** a property either side holds here; it belongs to the other CDG archive
configurations (R147/R151) that this comparison deliberately does not use.

So the honest reading is: on an equal finalized-retrieval contract the Git representation is 0.14%
smaller and decodes up to **13.1× further**, at a much looser amplification bound; CDG's coalesced
frame representation is essentially the same size with a tighter decode bound but forgoes
offline cross-document delta selection. That is a **finalized-storage and retrieval trade-off at
near-identical size** — not a storage defeat, and not an append-capability trade-off. 0.14% is far
inside the 20% threshold, so it neither supports nor undermines the broad claim either way.

### F5 — Latency and ingestion (R153 and R151)

| AP 74,364 | Median | p95 | Batch (64 receipts) |
| --- | ---: | ---: | ---: |
| R153 `fast_revision` (optimized incumbent) | 1,102.988 µs | 6,327.981 µs | 452,519.388 µs |
| R153 `quotient` | 1,128.311 µs | 5,841.181 µs | 435,355.909 µs |
| Change | **+2.2959%** | **−7.6928%** | **−3.7929%** |

| R151 ingestion, median append | Revision index | Quotient index | Change |
| --- | ---: | ---: | ---: |
| bounded_anchor source | 1,287.011 µs | 1,066.911 µs | **−17.10%** |
| marginal source | 1,330.963 µs | 1,103.355 µs | **−17.10%** |

The index factor therefore **lowers ingestion cost by ~17.1% under either matched source policy**
while costing 2.3% at the median query and winning 7.7% at p95 and 3.8% on batch replay. That is
descriptive evidence from a single runner with sequential arms; it is worth retaining, and it is
strictly narrower than any "faster" claim.

The legacy-to-quotient ratios (27.67× in R151, 19.24× in R153) are **withdrawn** as evidence of a
quotient advantage: they compare a path that loads the full rank ledger with one that does not.

### F6 — Fragment and posting compaction

| Round / cohort | Arm | vs compact raw index |
| --- | --- | ---: |
| R154 AP 74,364 | cdc64 / cdc32 / fixed32 | +21.63% / +58.41% / +136.85% |
| R154 AP 10,009 | cdc64 | +28.17% |
| R154 CLARK | cdc64 | +65.34% |
| R155 AP 74,364 | halo64 / bridge128 / bridge64 | **−4.89%** / −0.88% / +10.52% |
| R155 AP 10,009 | halo64 | +0.79% |
| R155 CLARK | halo64 | +32.53% |

The single positive costs 2.20× median and 4.44× p95 query latency (378 → 832 µs; 3,095 →
13,737 µs) and reverses sign on the other two cohorts.

### F7 — Correctness evidence: strong, and attributable only to its original runs

Zero exactness mismatches are reported across ~76k source readbacks, >2k rank checks, 64-receipt
batch replays per R151 arm, 320 receipt checks per R129 policy and 10 injected writer-fault stages
per policy. These are **counters produced by the original runs**; the receipt bodies were not
persisted, so no third party can re-derive them. The 45 reconstruction checks in
`independent-reconstruction.json` are consistency checks on committed aggregates — they are not
evidence that the original measurements were correct.

### F8 — Cross-build accounting (corrected)

| Quantity | Bytes |
| --- | ---: |
| R151 arm D overhead (total − payload) | 105,451,552 |
| R152 AP `raw` index-only total | 79,261,696 |
| **Unallocated cross-build overhead** | **26,189,856** |
| per revision (74,364) | 352.1846 |

The identity is **exact by construction**:

```
79,261,696 + 26,189,856 + 51,804,679 = 157,256,231
```

The first version described this as a "provenance layer" and then added a spurious 184,320 B
residual. Both were wrong. The 26,189,856 B is **unallocated**: it may contain provenance tables,
frame and content catalogs, the rank ledger, mapping differences, page allocation or any other schema
difference, and R151 has no per-table breakdown with which to apportion it. The **184,320 B is
something else entirely** — the R151 overhead difference between the two source policies
(168,304,672 − 168,120,352), which belongs to the source factor, not to this identity. The payload
difference between the same two policies is 225,279 B (52,029,958 − 51,804,679).

Consequence: index-only numbers (R152's −45.11%) and archive numbers (R151's −28.63%) remain on
different bases, and the difference is now labelled rather than explained away.

### F9 — The missing snapshot+quotient control (corrected)

Control C — quotient indexing over **independent compressed snapshots** — was never built as an arm.
Two explicit counterfactuals, neither measured:

| Estimate | Assumption | Value | vs arm A |
| --- | --- | ---: | ---: |
| Effect transfer | the observed −62,668,800 B quotient saving transfers unchanged in bytes to R148's complete snapshot archive (245,412,623 B) | **182,743,823 B** | −17.06% |
| Policy-independent overhead | R148's snapshot payload (77,308,655 B) plus arm D's measured overhead (105,451,552 B), i.e. the quotient overhead does not depend on the source policy | 182,760,207 B | −17.05% |

The two differ by 16,384 B. They are **hypothetical estimates, not archives**, and the first version's
choice was arbitrary. The zero interaction observed between bounded_anchor and marginal does **not**
establish zero interaction with snapshot storage — a snapshot arm has one frame per revision, so its
catalog and mapping behaviour is structurally different.

**The harness already supports the arm.** `experiments/round-151/joint_archive.py` accepts
`policy in ("snapshot", "bounded_anchor", "marginal")` independently of `quotient`, and `append()`
branches to a full compressed frame for `snapshot`; only the four-element arm list in `run()` omits
the combination. A measured control therefore needs **a one-line harness change** (add
`("snapshot", True)` to the arm list) plus its validation assertion — not a new algorithm, and not
this PR.

### F10 — Manifest-only opportunity screen (new)

Computed from the committed R129/R130 manifests, which carry `source_sha256`, `blob_sha1` and byte
count per retained revision. No corpus was read; this is a property of the committed records.

| Quantity | CPython | BIPs |
| --- | ---: | ---: |
| Retained revisions | 355 | 395 |
| Distinct source digests | 351 | 394 |
| Duplicate revisions | 4 | 1 |
| Repeated source bytes | 201,930 | 17,710 |
| Duplicate revisions / retained revisions | **1.1268%** | **0.2532%** |
| Repeated bytes / total raw bytes | **1.2900%** | **0.1638%** |
| SHA-1 grouping agrees with SHA-256 grouping | yes | yes |

The two authentic histories repeat 1.29% and 0.16% of source **bytes** — or, on the revision-count
denominator, 1.13% and 0.25% of **revisions**; the two measures are independent and are never mixed.
Both are poor hosts for a mechanism whose measured benefit comes from deduplicating repeated content
(AP repeats 44.49% of its revisions; AP's repeated-byte share was not computed). This is **not** an
upper bound on physical index saving — posting-list size and page layout need not scale linearly with
source bytes — and AP's −45.11% must not be extrapolated to these cohorts. It is screening evidence,
and it is strong enough that acquiring these corpora solely to repeat the 28.63% experiment has no
credible prior reason to succeed.

---

## 3. Acceptance criteria, re-assessed

| # | Criterion | Assessment |
| --- | --- | --- |
| 1 | ≥20% vs strongest matched incumbent on ≥2 authentic families | **Not established.** R130 measures the *bounded-anchor source layer*, not the integrated mechanism. That layer is −1.32%/−1.44% vs `anchor8` and larger than `prev8`. The integrated mechanism has not run on an authentic family; F10 makes a 20% result implausible there, which is not the same as demonstrated. |
| 2 | Zero exactness mismatches | Reported pass, attributable to the original runs; not reproduced. |
| 3 | Full accounting | **Partial.** Aggregate bytes exist; cross-build attribution (F8) and per-table component accounting do not. |
| 4 | Optimized latency and ingestion vs strongest paths | **Supported descriptively**: R153 supplies optimized query comparisons (F5), R151 supplies ingestion (−17.10%). |
| 5 | Tail latency, memory, amplification, depth | **Partial.** Tail, amplification and depth are reported; **no round records memory**. |
| 6 | Independent reproduction | **Not met.** Arithmetic reconstruction is not experimental reproduction. |
| 7 | Correct trade-off interpretation | Satisfied after the Git and cross-build corrections in F4 and F8. |

The failed native-FTS5 tests remain a real execution prerequisite: the suite runs 177 tests, and the
two `NativeFts5Contract` failures mean the native backend is **not** ready. The bypassed suite
(`CDG_ALLOW_MISSING_NATIVE=1`) covers the remaining engine contracts and does not establish native
readiness.

---

## 4. Verification performed in this cycle

| # | Command | Result |
| --- | --- | --- |
| 1 | `reconstruct.py --out ... --summary` (after both correction cycles) | **47 checks, 47 passed, 0 failed** |
| 2 | component-sum check on R142 | 50,095,467 + 1,156,968 + 165,180 + 163,471,360 = **214,888,975**, matches recorded total |
| 3 | same-round comparison | 214,888,975 vs 215,190,054 → **−0.139913%** |
| 4 | identity check | 79,261,696 + 26,189,856 + 51,804,679 = **157,256,231**, exact |
| 5 | source-policy overhead difference | 168,304,672 − 168,120,352 = **184,320** |
| 6 | manifest grouping, both digest columns | CPython 355/351/4/201,930 (1.2899606%); BIPs 395/394/1/17,710 (0.1637600%); SHA-1 and SHA-256 partitions identical, byte counts stable within digest |
| 7 | Phase 0.2A recomputation | 240 rows, 30,720 query checks; pooled headrooms S1 4.9993/S2 7.9551/S3 5.6586 (arm E) and 5.4042/8.7162/5.9578 (arm F), S4 rewrite 66.5821 (arm F) — reproduces the archived figures exactly (synthetic families only; `authentic_families` is empty) |
| 8 | `python -m unittest discover -s tests/integrated` | **177 tests, 2 failures, 1 skipped, exit 1** (both `NativeFts5Contract`, no compiled extension) |
| 9 | `CDG_ALLOW_MISSING_NATIVE=1` + same suite | **177 tests, OK (skipped=3), exit 0** |

The 47 checks are consistency checks on committed aggregates. They verify that every restated figure
follows from the artifacts; they do not verify the artifacts themselves.

---

## 5. Evidence that could not be found

| Missing | Consequence |
| --- | --- |
| Authentic corpora (CPython, BIPs, CLARK) and the AP cohort | No archive rebuilt, no receipt re-issued, no query re-timed. |
| Generated archive databases | No surviving artifact can be re-audited or re-measured. |
| Compiled `cdgfts` extension | Two baseline-contract tests fail closed; no index can be built. Source is present. |
| R151 per-table byte breakdown | The 105.5 MB overhead and the 26.19 MB unallocated term cannot be apportioned. |
| Per-observation timing arrays, receipt bodies, crash records | Distributions and individual checks cannot be re-derived; only scalars exist. |
| Peak memory of any arm | Acceptance criterion 5 cannot be evaluated for any round. |
| GitHub Actions artifacts / job logs | Referenced (R152 run 45881355795) but not retrievable here and not downloaded. |

**Removed from this list:** the R142 Git construction details. The version (2.56.1) and the pack path
(`experiments/round-134/pack_archive.py`, imported by R142) are recorded in the repository; the first
version's claim that they were unavailable was incorrect.

---

## 6. Phase 0.2A corroboration and literature

`phase-0.2a-corroboration.md` records a bounded, read-only corroboration of the archived Phase 0.2A
headline from `experiments/edit-impact-audit/measurements.csv`. All four family headrooms reproduce
exactly under the published pooled ratio-of-sums definition (per-row means differ by ≤0.143 pp). No
Phase 0.2A evidence was modified and Phase 0.2A is not reopened; it remains REJECT at `66642b93`.

The scope limit matters: `results.json` records `authentic_families: []`, so all four families are
the synthetic S1–S4 edit-impact workloads. What reproduces is the synthetic-family headline, not an
authentic result, and nothing in this corroboration bears on the REJECT disposition.

**Deliverable limitation, recorded rather than papered over.** The supplementary record the review
asked for was the separate researcher model's literature report on incremental view maintenance,
signed multiplicities and the relevant prior art. That report was **never received in this
environment**, and the archive's own earlier request for it is not recorded here. What this directory
contains instead is a recomputation of the existing synthetic Phase 0.2A arithmetic. Both are useful
and they are **not the same deliverable**: the arithmetic corroboration says nothing about IVM,
signed multiplicities, or prior art, and must not be cited as if it did. If the IVM literature
record is still wanted, it requires that report or a new literature review — neither of which is in
scope for this documentation-only cycle.

Verified citations added to the ledger (see `claim-ledger.md` §"Prior art"):

- Anick, P. G., & Flynn, R. A. (1992). *Versioning a Full-text Information Retrieval System.* SIGIR '92, 98–111. doi:10.1145/133160.133183.
- He, J., Yan, H., & Suel, T. (2009). *Compact Full-Text Indexing of Versioned Document Collections.*
- He, J., Zeng, J., & Suel, T. (2010). *Improved Index Compression Techniques for Versioned Document Collections.* CIKM '10, 1239–1248. doi:10.1145/1871437.1871594.
- He, J., & Suel, T. (2012). *Optimizing Positional Index Structures for Versioned Document Collections.* SIGIR '12, 245–254. doi:10.1145/2348283.2348319.
- Bille, P., Cording, P. H., Gørtz, I. L., Skjoldjensen, F. R., Vildhøj, H. W., & Vind, S. (2016). *Dynamic Relative Compression, Dynamic Partial Sums, and Substring Concatenation.* ISAAC 2016, LIPIcs 64, 18:1–18:13. doi:10.4230/LIPIcs.ISAAC.2016.18.
- Bille, P., & Gørtz, I. L. (2020). *Random Access in Persistent Strings.* ISAAC 2020, LIPIcs 173, 48:1–48:16. doi:10.4230/LIPIcs.ISAAC.2020.48.

These matter to the ledger's honesty: indexing versioned collections by reusing content across
versions is a 30-year line of work, and the quotient index here is an application of it, not a
novel mechanism.

---

## 7. Disposition and recommendation

### `CLAIM NARROWED` — no further experiment justified

Three findings survive, each with its own scope:

| Finding | Scope | Status |
| --- | --- | --- |
| Bounded-anchor source compression vs independent compressed snapshots | AP 74,364 and the two authentic Git cohorts | **Positive against the specified baseline**: −32.70% payload / −10.22% archive on AP; −43.16%/−37.02% complete archive on CPython/BIPs |
| Bounded-depth archive storage vs stronger delta controls | CPython/BIPs, nine arms | **Narrow Pareto trade-off**: −1.32%/−1.44% vs `anchor8`, larger than `prev8`, at a much tighter decode bound |
| Exact-content index deduplication | AP (44.49% of revisions duplicate an earlier source); CLARK negative | **Substantial on high-redundancy corpora; +1.50% on low-redundancy** |

None establishes a broadly superior compression algorithm. The integrated mechanism is unproven on
authentic data, and the manifest screen says the opportunity there is small: 1.29% and 0.16% of
source **bytes** repeat on CPython and BIPs (1.13% and 0.25% on the revision denominator), against a
mechanism whose measured benefit came from a corpus where 44.49% of **revisions** duplicated an
earlier source. The denominators differ, so the two figures are compared as orders of magnitude, not
as a ratio.

**Why no further experiment is justified now.** A confirmation run on these two cohorts would cost
real work to answer a question whose prior is already weak, and it would not settle the broad claim
even if it succeeded: with the incumbent required to use quotient indexing too (as it must, or the
experiment merely re-measures the known dedup advantage over a redundant index), the remaining
difference is the source layer, whose measured advantage against strong delta controls is ~1.3%.

**What would justify one later**, in order of value:

1. A **single-store comparator** that indexes the compressed archive without duplicating source text
   into `docs.body`. This is the one measurement that could materially move the numbers, because the
   current schema stores the source twice; it is proposed here, not built.
2. A corpus with **high exact-content redundancy and authentic chronology** — which CPython and BIPs
   are not, by manifest measurement.
3. The one-line **snapshot+quotient arm** (F9) if the counterfactual gap matters more than the above.

### Data acquisition

**Not requested, and not authorized.** The ~65 MB request recorded in the first version is withdrawn
as a live request. It also had a technical defect the reviewer identified: a `--filter=blob:none
--depth 401` clone is not guaranteed to contain 400 path-touch first-parent commits. Any future
request must retrieve **the exact already-pinned objects** (the manifest's blob set, 15,653,966 B
CPython / 10,814,604 B BIPs raw) or otherwise demonstrate sufficiency, rather than assume a shallow
clone suffices.

### Where CDG stands

Keep CDG as an engineering and reproducibility project. The archive's exactness, receipt and
recovery contract is genuinely well tested and is the durable asset; the storage claim should be
published only in the three narrow forms above. No new mechanism is proposed, and none should be
built to keep the repository active.

---

## 8. Deliverables

| File | Contents |
| --- | --- |
| `claim-ledger.md` | 12 claims × the required fields; corrected C1/C2/C10, new C12 (manifest screen); verified prior art; "claims that must not be made" |
| `baseline-contract.md` | O1–O10; controls A–G with the corrected F entry; fair-comparison rules; both counterfactuals; corrected incumbent resolution and eligibility |
| `artifact-inventory.json` | 25 artifacts with SHA-256; corpora; missing raw records (Git details removed); manifest redundancy; acquisition withdrawn |
| `independent-reconstruction.json` | 47 machine-checked reconstruction rows across storage, Git, accounting, counterfactuals, manifests (both denominators) and Phase 0.2A |
| `confirmation-protocol.json` | **Retired, unexecuted.** Kept as a design record with its unresolved choices listed; it is not execution-ready and must not be run. A new approved protocol is required if the direction reopens. |
| `phase-0.2a-corroboration.md` | Read-only arithmetic corroboration of the archived Phase 0.2A headline |
| `reconstruct.py` | The script producing the reconstruction JSON |
| `report.md` | This document |
