# CDG research index

**Status: programme closed for new algorithm discovery. Disposition on the integrated archive claim:
`CLAIM NARROWED`. No further experiment is justified under the current programme.**

This index is the entry point to CDG's research record. It links the strongest positive findings,
the negative findings that constrain them, the exact experimental contract behind each, and the
limitations that bound what may be said. It is deliberately short: every number here is restated
from a committed artifact, and the artifact is linked.

Authority for the storage claims is
[`research/validation/integrated-archive/claim-ledger.md`](../../research/validation/integrated-archive/claim-ledger.md)
(merged in PR #153, merge commit `acd3030`, approved head `98700b6`, tree `aee1773`). Where this
index and the ledger differ, the ledger wins.

Reading rule: **"archive" means the complete committed on-disk artifact** (SQLite after `VACUUM`
plus any side frame pack). "Index-only" results are always labelled and never summed with archive
totals. Percentages name their comparator and their base.

---

## 1. The final disposition in one table

| Question | Answer | Where |
| --- | --- | --- |
| Does CDG establish ≥20% lower complete-archive storage than the strongest matched incumbent on ≥2 authentic families? | **Not established.** The authentic integrated experiment has never run, and a manifest screen makes a 20% result implausible on those cohorts. | ledger C1/C7/C12, report §3 |
| Does any storage result survive? | **Yes, three, each narrowly scoped** — source compression vs compressed snapshots, a depth-1 Pareto position vs delta controls, and a combined source-plus-index deduplication effect on a high-redundancy corpus (99.35% attributable to the index factor). | §2 below |
| Was the integrated claim disproved? | **No.** R130 tests the source layer only. The correct statement is *unestablished*, not *experimentally refuted*. | ledger C7 |
| Was anything independently reproduced? | **No.** All positive correctness and timing evidence is original-run evidence; the 47 reconstruction checks are arithmetic consistency, not reproduction. | §4 |
| Is another campaign justified? | **No.** Discovery is stopped; maintenance and reproducibility continue. | §6 |

**Approved interpretation, which this index must not paraphrase into something stronger:** *the broad
integrated claim remains unestablished. Existing source-layer experiments showed only a narrow
advantage over stronger controls, and the prospective integrated confirmation was retired before
execution.* R130 measures the source layer. The integrated experiment never ran, so the claim is
neither confirmed nor refuted, and no formulation is recorded as having "not reached" a threshold in
a test that was executed.

---

## 2. Strongest positive findings

Each row states the exact comparison, so the number cannot travel without it.

### 2.1 Bounded source compression against compressed snapshots

| Field | Value |
| --- | --- |
| Finding | Anchor-bounded delta compression reduces compressed source payload substantially against independent compressed snapshots under an otherwise identical archive. |
| Data | AP cohort, 74,364 revisions, 41,282 distinct contents (synthetic chronology; labelled non-authentic). |
| Comparator | Independent compressed snapshots with content-addressed reuse of identical blobs — a depth-0 control, adequate for a *source-layer* claim and **not** for the archive claim. |
| Result | Payload **77,308,655 → 52,029,958 B = −32.6984%**; complete archive **245,412,623 → 220,334,630 B = −10.2187%**. |
| Artifact | `experiments/round-148/results-74364.json`, [R148 report](../../research/rounds/round-148/report.md) |
| Bound | Against stronger delta controls the same layer is only 1.3–1.4% ahead (§2.2). |

### 2.2 A narrow Pareto position on two authentic Git histories

| Field | Value |
| --- | --- |
| Finding | On CPython and BIPs manifests, the bounded-anchor archive is the smallest **depth-1** archive among nine matched arms. |
| Data | CPython 355 revisions (pin `60403a5`), BIPs 395 revisions (pin `0d99ffd`); frozen manifests. |
| Comparators | independent snapshots; `prev_budget`; `anchor8` (strongest depth-1 anchor); `prev8` (depth-8 chain). |
| Result | CPython **5,210,112 B**: −43.16% vs snapshots, −24.29% vs `prev_budget`, **−1.32%** vs `anchor8`, **+1.11% (larger)** than `prev8`. BIPs **4,780,032 B**: −37.02%, −19.57%, **−1.44%**, **+1.48%**. |
| Artifact | `experiments/round-129/results-*.json`, `experiments/round-130/results-*.json` |
| Bound | `prev8` is depth 8 with mean decoded amplification 4.03 against CDG's 1.86 and max decode 9.43, so it is a reported sensitivity, not an eligible arm under the contract's decode gate. The choice between them is a depth/amplification policy, not a storage win. |

### 2.3 Combined deduplication effect on a high-redundancy corpus (R151)

| Field | Value |
| --- | --- |
| Finding | Across the A→D 2×2 factorial, the complete archive fell **28.6285%**. **99.35% of that change is attributable to the index factor and 0.65% to the source-policy factor**, with zero interaction. This is a **combined source-plus-index effect dominated by deduplication**, not an index-only intervention — both the index policy and the source policy differ between A and D. |
| Data | AP 74,364 revisions, 44.4866% of revisions repeat an earlier source. |
| Comparator | Same archive implementation, corpus, retrieval contract and receipt format, with **both source and index policies varied in a 2×2 factorial**. |
| Result | **220,334,630 → 157,256,231 B = −28.6285%** (combined A→D effect); index factor **99.35%**, source-policy factor **0.65%**, interaction **0 B**. |
| Artifact | `experiments/round-151/results-74364.json` |
| Bound | This is deduplication of repeated content, not compression. On the low-redundancy CLARK corpus the same factor is **+1.4970% (larger)**. |

### 2.4 Ingestion cost (descriptive)

| Field | Value |
| --- | --- |
| Finding | Under either matched source policy, quotient indexing lowered the median append cost recorded in R151. |
| Result | bounded_anchor **1,287.011 → 1,066.911 µs**; marginal **1,330.963 → 1,103.355 µs** — **−17.10%** in both cases (74,364 recorded appends). |
| Artifact | `experiments/round-151/results-74364.json` |
| Bound | Single runner, sequential arms, warm. Query cost does **not** improve: R153 records **+2.2959% median**, −7.6928% p95, −3.7929% batch against the optimized revision path. This is an ingestion observation, not a throughput claim. |

### 2.5 Bounded, reusable correctness properties

| Property | Evidence | Scope |
| --- | --- | --- |
| Byte-exact source reconstruction | R151/R129/R130 full readbacks, 0 mismatches reported | Original runs, exact bytes within a generation |
| Historical snapshot selection and rank parity | R129/R130/R153/R156 cross-checks; `max_score_error = 0` | Same scorer and tokenizer required |
| Byte-span receipts (R32 form) | Binds `(generation, source digest, original byte range)`; **validation requires the reader's manifest generation to equal the receipt's generation**, plus source-digest and range checks; replays at pinned/fresh/reopened states | Exact span reconstruction and generation consistency; a consistency commitment, not a signature |
| Whole-revision rank receipts (R119/R151 form) | Binds `(revision id, source digest, score, query, cutoff, ledger prefix, origin commitments)`; **an older cutoff may be replayed against a newer archive** when the retained state and the commitments and reconstruction checks validate | Evidence binding at whole-revision granularity. Returns **no** original source byte range, and does **not** use the byte-span generation-equality rule |
| Recovery after injected subprocess termination | Five writer stages per policy (`source`, `index`, `ledger`, `meta`, `commit`): **10** stage cases in R129 (2 policies), **45** in R130 (9 policies); the child exits via `os._exit(77)` | Injected fault, not power loss or an external kill guarantee |

The two receipt forms are **separate implementations with different replay contracts**, not one
integrated format; see [engineering-capabilities.md](engineering-capabilities.md) and the
[stage-count erratum](claims-audit.md).

---

## 3. Negative findings that constrain the positives

These are retained deliberately: they are the reason the positives are scoped as they are.

| Finding | Result | Why it matters |
| --- | --- | --- |
| External positional codec vs native FTS5 (R112) | BARM-R external store **59.36% / 68.73% larger** than native FTS5 on QASPER / SciFact | The custom posting codec does not beat the native index it would replace |
| Temporal TF-only index vs native (R121) | External packed coalesced 5,353,472 B vs native 4,657,152 B — **14.95% larger**, no phrase support | Native default retained |
| Compact temporal layouts (R122) | Local adaptive TF-only 2,420,736 B (−48.02%) and shared16k 1,286,144 B (−72.38%) vs native 4,657,152 B, but common-term latency worse | Storage-only Pareto, not a replacement |
| Native counts vs inversion (R118) | Native cutoff 57–82 µs vs inversion 135–142 µs | Prefer the native API; the ledger inversion is a reference control |
| Fragment compaction (R154/R155) | cdc64 **+21.63%** on AP 74,364, **+28.17%** on AP 10,009, **+65.34%** on CLARK; the single positive (halo64 −4.89%) costs **2.20× median** and **4.44× p95** latency and reverses on the other two cohorts | Granularity did not generalise |
| Co-access-aware layout (R156 / Phase 0.1) | **Matched-format arm B, budget factor 2:** modeled headroom **10.042701%** (mean of per-instance ratios), of which co-access contributes **0.003203 pp**, nonzero on **2/1,000** instances. **Native-format arm C, budget factor 1.25** — the stronger *native-format* control, not a weaker one — reports **3.0114%** headroom and **exactly zero** incremental co-access. Arm B is therefore not presented as universally the strongest control. The unmatched-format diagnostic arm reports 12.44% and 0.0042 pp. Falsification gate not passed | The named mechanism is worth nothing measurable; layout grouping is prior art. Headroom is a **modeled reduction in the declared weighted objective**, not measured latency or storage |
| Environment-relative dedup (R152) | CLARK **+1.50%** | Redundancy, not design, decides the sign |
| Query latency (R153) | Quotient vs optimized revision path **+2.30% median**, −7.69% p95, −3.79% batch | Mixed trade-off, not a speedup |
| Low read traffic ≠ low latency (R29) | Fewer compressed bytes read, worse warm latency | Read-amplification proxies are not performance |

---

## 4. Experimental contracts

A result is admissible only with the contract that produced it. These are the contracts behind §2:

| Claim | Data and pin | Comparator | Accounting base | Correctness gate |
| --- | --- | --- | --- | --- |
| Source compression (2.1) | AP 74,364, manifest `e12f3c39…` | depth-0 compressed snapshots | complete archive after `VACUUM` + side pack | exact source bytes, 0 score error |
| Depth-1 Pareto (2.2) | CPython `60403a5` / BIPs `0d99ffd`, manifests `b385e695…` / `4108f00c…` | nine matched arms, same schema | complete archive; depth and amplification reported per arm | 320 receipt checks per policy, 0 error |
| Combined deduplication (2.3) | AP 74,364 | 2×2 factorial: index factor × source policy; A→D combined effect reported with per-factor attribution | complete archive; payload and overhead split | 256 rank checks per arm, 64 batch replays |
| Index-only compression (R152) | AP 74,364 / 10,009, CLARK 1,161 | per-revision index, same query path | **index-only** — never summed with archives | 960 checks per policy |
| Latency (R153) | AP 74,364 | R153 `fast_revision` (optimized incumbent) | median, p95 and batch reported separately | identical bodies across policies |
| Git incumbent (R142) | AP 74,364 | same-round CDG coalesced | pack + index + aux + **retained retrieval SQLite** (163,471,360 B) | finalized-retrieval equivalence only; **both arms read-only** |

Two contract points are easy to get wrong and are stated here because the record got them wrong
first: the Git arm is a retrieval-equivalent archive, not a bare pack, and **neither** R142 arm
demonstrates transactional append.

The frozen prospective confirmation protocol is **retired and unexecuted**
([`confirmation-protocol.json`](../../research/validation/integrated-archive/confirmation-protocol.json)).
It records its own unresolved choices, including a confounded primary comparator. A future run needs
a new approved protocol; running the retired one would not test the claim.

---

## 5. Known limitations

1. **No independent reproduction.** No third party has rebuilt an archive or re-run a query. The
   [47 reconstruction checks](../../research/validation/integrated-archive/independent-reconstruction.json)
   verify arithmetic on committed aggregates; they are not reproduction.
2. **No generated archives committed.** No storage number can be re-measured from this repository
   alone; every archive figure is a restatement of a committed total.
3. **No memory measurement** for any arm, so a memory criterion cannot be evaluated at all.
4. **No cold or device I/O measurement.** All timing is warm, single-runner, and some arms are
   sequential rather than interleaved.
5. **Authentic cohorts are small and low-redundancy** (355/395 revisions, 80 paths, 1.29%/0.16%
   repeated bytes). The AP cohort has synthetic chronology.
6. **Corpora are not committed** and acquisition is not authorized.
7. **The native FTS5 extension is not built in the validation environment**; two contract tests fail
   closed without it, which is intended.
8. **No semantic guarantee anywhere.** Byte receipts establish identity within a generation, not
   truth, authorization or entailment.
9. **Some early results have weak controls** and are labelled as such (R32's rebuild-everything
   baseline; R25's connected-data analysis).
10. **Status is archival, not publication.** No peer-reviewed publication and no claim of
    state-of-the-art.

---

## 6. What happens next

Per the programme decision: engineering consolidation and reproducibility maintenance only.
See [engineering-capabilities.md](engineering-capabilities.md) for what the project actually
provides, [maintenance-plan.md](maintenance-plan.md) for the remaining engineering work, and
[handoff-atlas-tracejit.md](handoff-atlas-tracejit.md) for what is reusable elsewhere.

No new compression or retrieval hypothesis, no benchmark campaign, no external dataset acquisition.
