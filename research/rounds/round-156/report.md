# R156 / Phase 0.1: Joint evidence-selection and physical-layout oracle

**Status: GATE NOT PASSED (split verdict).** After external review and repair of four implementation defects, the corrected experiment is *more* favourable to layout optimization than the pre-correction run — synthetic mean headroom **12.44%** (median **10.80%**), QASPER dev **16.01%**, HotpotQA distractor dev **0.0062%** — and it still shows that the proposed mechanism contributes essentially nothing: the incremental benefit attributable to **evidence co-access structure** is **0.0042 percentage points** on average (max 2.10 pp, non-zero on 4 of 1,000 instances), **0.0114 pp** on QASPER (1 of 60 articles) and **exactly 0** on HotpotQA. Co-access layouts were selected 5/1,000 times.

Two versions of the evidence exist and both are preserved. The reviewed pre-correction artifacts are in [`experiments/joint-evidence/pre-correction/`](../../../experiments/joint-evidence/pre-correction/MANIFEST.md) with their SHA-256 hashes; every number in this report is from the corrected run, and §"What the review changed" maps each correction to its effect.

The frozen protocol (`protocol.json`, SHA-256 `8ab08ef0317587f985ac2591abf954ad01fc5e7668adb56b7abbcce9b4ae9d2b`) was never edited. Its contradictions and the retrospective chronology are recorded in [`protocol-effective.json`](../../../experiments/joint-evidence/protocol-effective.json) and [`protocol-deviations.md`](../../../experiments/joint-evidence/protocol-deviations.md).

## Research question

Independent compression and evidence-selection decisions may leave measurable efficiency on the table. Does jointly selecting the physical layout and the evidence acquisition rule reduce the declared objective

```
J(G, pi) = lambda_s * S(G) + sum_q C(G, pi, q) + lambda_u * U(G)
```

relative to the best acquisition-blind layout decision? The metric is `H = (J_independent - J_joint) / J_independent`.

**H is an improvement under an explicitly chosen exchange rate, not a latency or end-to-end reduction.** It is the percent reduction of a weighted sum in which one stored byte trades against `read_weight` read bytes and `lambda_u` update bytes. A value of 12.44% means "12.44% less of that weighted sum under these declared weights"; it does not mean 12.44% faster or 12.44% less I/O. Nothing here measured wall-clock time, CPU, decoded bytes or device I/O, and R29/R53 already showed compressed read bytes are not latency.

Two design facts bound every number below, and the review forced both into the open:

- **The acquisition-blind arm may only choose among conventional layouts.** The co-access family is enumerated from annotated co-access counts, so letting the blind rule or the reference storage minimum see it would smuggle gold structure into the baseline.
- **Factor 2.0 is a cap, not "unconstrained".** Measured: at 2.0, only 7 of 15 seeded instances admit all 15 enumerated layouts (10 layouts excluded in total). The protocol's phrase "unconstrained" is dropped; 2.0 is the *2.0x capped budget*.

## Four quantities that must not be conflated

| Quantity | What it is | Corrected value |
| --- | --- | --- |
| **1. Gold-informed oracle headroom** | Best reduction of `J` when the layout may read annotated co-access structure and each query gets the exact optimum. An upper bound, not a deployable gain. | Synthetic **12.44%** (median 10.80%), QASPER **16.01%**, HotpotQA **0.0062%** |
| **2. Deployable acquisition performance** | What policies that run from observations achieve under the declared 15% label noise (simulated prediction policies, not real evidence predictors). | Complete-witness recovery **0.18%** (`r33_greedy`) and **0.23%** (`r34_repair`) synthetic, **3.14%** both on QASPER, **11.67%** / **10.00%** on HotpotQA, versus **100%** for the gold-informed arms |
| **3. Conventional frame-granularity benefit** | What a fixed, evidence-blind layout policy obtains: group adjacent paragraphs, or pick 4/16 KiB CDC frames, with no workload information. | Conventional-only mean **12.4333%** vs full **12.4375%** — i.e. **all but 0.0042 pp** of the headroom |
| **4. Incremental benefit attributable to co-access** | The part of the headroom that exists *because* the layout follows co-access structure — the plan's mechanism, isolated. | Mean **0.0042 pp**, median **0**, max **2.10 pp**, non-zero on **4 / 1,000** instances; **0.0114 pp** QASPER (1/60); **0** HotpotQA |

Quantity 4 is the hypothesis, and it is ~0. Quantity 3 is where the corrected headroom grew: the pre-correction run under-charged grouped layouts and the comparison was miscalibrated in the mechanism's *favour* in one place (asymmetric co-access lookup) and *against* it in another (concatenated duplicate content, store-formula metadata). After repair the conventional benefit is much larger and the co-access increment is still negligible.

## What was built

| File | Contents |
| --- | --- |
| `protocol.json` | Frozen objective, weights, gold separation, 15 layouts in 6 families, workloads, budget grid, solver contract, baselines, gate. **Unchanged.** |
| `protocol-effective.json` | Effective parameters, the protocol's internal contradiction (2.0 vs 1.25), budget-admission measurement, retrospective chronology. |
| `candidate_layouts.py` | Evidence/layout model, symmetric co-access pairing, content deduplication, the experimental linked-pack serialisation for hypothetical layouts. |
| `oracle.py` | Objective, exhaustive search on R33 `selection_lab.cost/covered/exact`, binary ILP on `scipy.optimize.milp` (HiGHS, `mip_rel_gap=0.0`), blind rules restricted to conventional layouts, gold/deployable separation. |
| `benchmark.py` | 1,000 seeded synthetic instances across five families, factor sweep, QASPER + HotpotQA development pilots with provenance-checked caches, CSV, three-panel SVG, weight sensitivity, budget-admission measurement. |
| `audit_results.py` | Fail-closed independent reconstruction from raw artifacts; non-zero exit on any inconsistency. |
| `attribution.py` | Diagnostic ablation of each correction on a seeded subsample (not part of the reported numbers). |
| `test_oracle.py` (20) · `test_corrections.py` (16) · `test_audit.py` (13) | 49 tests total. |

Storage for whole/fixed/CDC layouts is the exact `FrameSourceStore` pack and index formula (validated against a materialised store). Storage for grouped/shared layouts is the **actual serialised size** of an experimental linked pack whose per-source records carry frame id, frame-relative start and length — the metadata the shipped store cannot express. Both bases are retained per layout (`storage_store_bytes`, `storage_serialized_bytes`) so they cannot be conflated.

## Correctness checks

| Check | Result |
| --- | --- |
| Exhaustive search versus ILP, every small problem | **6,000** problems, **0** disagreements, max absolute cost difference **0.0** |
| ILP beyond the exhaustive range | **1,200** problems, pools up to **40** candidates, all covered exactly |
| Layout reconstruction of every candidate span | **225** layouts exact |
| Modelled storage and per-span reads versus a materialised `FrameSourceStore` | **45** store builds, **0** mismatches |
| Serialised round-trip: serialize → drop → reload → reconstruct | every layout, exact source bytes, charged bytes == `len(blob)` |
| `J_joint <= J_independent`, `J_joint <= J_joint_conventional` | asserted per row, 0 violations in 6,200 rows |
| Fail-closed audit over the committed artifacts | **0** violations; 21 deliberate-corruption tests all caught (including NaN derived metrics, non-finite budget factors, dropped instances/families, ordering inversions and over-cap layouts) |
| Matched-format ablation: every layout charged its own `CDGLK1` length | asserted in `test_matched_format.py`, including whole/fixed/CDC modes; arms A/B/C and both cap modes produced |
| Pilot cache authentication against independently pinned digests | `test_pilot_provenance.py`: a payload re-digested by its own scheme is still rejected |
| Deployable policies invariant to gold labels; blind arm never selects an oracle-informed layout | 16 correction tests |

## Synthetic workloads: 1,000 instances, 5 families

200 seeds per family, 6 documents of 12 paragraphs (~5-7 KB per document), 6 queries, 10 facets, label noise 0.15, 2.0x capped budget. 240 additional instances form the one-factor-at-a-time sweep.

| Family | mean H | median H | max H | share > 0 | H, conventional only | incremental co-access (mean / max) | joint storage / independent |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `uniform` (rho 0, no redundancy) | **28.48%** | 29.62% | 39.62% | 1.00 | 28.48% | 0 / 0 | 1.34x |
| `clustered` (rho 0.9) | 9.80% | 10.54% | 21.60% | 0.96 | 9.80% | 0 / 0 | 1.20x |
| `mixed` (rho 0.5, redundancy 0.3) | 10.62% | 10.55% | 24.76% | 0.94 | 10.61% | 0.0084 pp / 0.93 pp | 1.33x |
| `redundant` (redundancy 0.6) | 10.92% | 10.89% | 30.91% | 0.86 | 10.91% | 0.0127 pp / 2.10 pp | 1.14x |
| `paper_like` (rho 0.7, redundancy 0.15) | **2.37%** | 0.42% | 17.51% | 0.55 | 2.37% | 0 / 0 | 1.06x |

Overall: mean **12.44%**, median **10.80%**, **860/1,000** strictly positive, instance bootstrap 95% CI **[11.76%, 13.11%]**. Budget curve: 1.0x **0.00%**, 1.1x **7.18%**, 1.25x **10.51%**, 1.5x **12.34%**, 2.0x **12.44%** — zero at the storage-minimum-only point, as the definition requires.

Jointly selected layouts are frame-granularity choices: `adjacent_para_2` 194/200 in `uniform`, `shared_para` 178/200 in `redundant` and 115/200 in `mixed`, `adjacent_para_8` 77/200 in `paper_like`. Co-access groups were selected **5 / 1,000** (2 in `redundant`, 3 in `mixed`).

## Development pilots on real annotated evidence

Both corpora are development data already used by earlier CDG rounds (R54-R59, R96-R113). Neither is a hold-out and no confirmatory claim attaches to these numbers. The corpus caches are authenticated before use against pinned archive digests and, since C3, against parsed-content digests pinned in version control rather than a digest stored beside the payload; both caches authenticated on this run without a rebuild.

| Pilot | Instances | Queries | mean H | median H | share > 0 | incremental co-access | joint storage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| QASPER 0.3 dev | 60 articles | 191 | **16.01%** | 17.31% | 0.93 | 0.0114 pp (max 0.686 pp, 1/60) | 1.26x |
| HotpotQA distractor dev | 60 questions | 60 | **0.0062%** | 0.00% | 0.02 | 0.0 | 1.001x |

QASPER: article-clustered 95% CI **[13.54%, 18.38%]**; the joint arm differs from the blind layout on most articles; co-access layouts chosen on **1 of 60** articles. Headroom by budget: 1.0x 0.00%, 1.1x 4.89%, 1.25x 12.69%, 1.5x 15.90%, 2.0x 16.01%.

**QASPER witness construction.** The required set of each retained question is the **union of successfully matched annotated evidence across its answers** — 212 questions seen, 191 retained, 9 affected by unmatched evidence, 66 unmatched evidence strings out of 376 answers. This is a legitimate physical-cost construction, but it is *not* equivalent to recovering any one sufficient human-annotated witness.

**HotpotQA scope.** This arm is an *annotation-conditioned oracle mechanism experiment* over a fixed ten-paragraph distractor pool with annotated-sentence candidates. It is not full-corpus retrieval, and its ~0.006% describes mechanism opportunity at one question per ~6 KB pool, not a benchmark score.

## Why a gain appears, and why it is not the plan's hypothesis

`J` charges stored bytes once and read bytes once per query, so coarse frames hurt in proportion to *documents touched per query x queries served per stored corpus*, and fine grouping wins when the same corpus is read many times. QASPER serves ~3.2 questions per ~8 KB paper, so whole-article reads cost several times the paragraphs actually needed and the repetition pays for extra storage. HotpotQA serves one question per ~6 KB pool: 0.006%. The neutral `uniform` synthetic family reproduces the QASPER regime (28.5%); `paper_like`, where evidence concentrates in two hot documents, shows 2.37%.

That is the storage/read amplification trade-off (R38, R101, R103), restated inside a joint objective. **It is obtainable from a fixed, evidence-blind grouping policy**, which is exactly what the conventional-only column measures: 12.4333% of the 12.4375%. The plan's mechanism — co-access structure shaping the layout — adds **0.0042 pp** on average and never more than 2.10 pp, on 4 of 1,000 instances.

That conclusion survives the matched-format ablation (§C1 below): when every layout is charged the same linked-pack encoding the headline falls to **10.04%**, the co-access increment falls to **0.0032 pp** (2/1,000 instances), and the store-only reference remains far below at **3.85%**. Encoding is worth about **2.4 pp** of the reported 12.44 pp; physical grouping is worth the rest.

## Declared weights are the exchange rate

Predeclared: `lambda_s = 1`, `lambda_u = 3`, `token_weight = 0.25`, `read_weight = 1`. One-factor-at-a-time sweep (12 seeds per family, overall mean H, corrected run):

| read_weight \ lambda_u | 0 | 3 | 10 |
| --- | ---: | ---: | ---: |
| 0.5 | 8.90% | 4.10% | 1.50% |
| 1.0 | 20.31% | **12.63%** | 4.97% |
| 2.0 | 33.74% | 26.35% | 14.78% |

Family ranking is stable (uniform > redundant/mixed/clustered > paper_like at every setting); the magnitude is a declared exchange rate between stored and read bytes, not a discovered constant. This remains the single largest interpretive limitation.

## Falsification gate

Declared rule: *if joint optimization produces less than 10% headroom on realistic development workloads, or only improves synthetic cases deliberately constructed to favour it, do not proceed with the full joint architecture.* Threshold unadjusted at 10%.

- QASPER clears 10% (**16.01%**); HotpotQA does not (**0.0062%**). The gate therefore **does not pass uniformly**, exactly as before the correction.
- The realistic synthetic family `paper_like` sits at **2.37%**, below any practical threshold.
- The gain that exists is attributable to frame granularity, not joint co-access reasoning: removing the oracle-informed family from the joint arm changes the mean by 0.0042 pp.

**Verdict: negative for the stated hypothesis, and the gate is not passed.** The conclusion, in quotable form:

> Within the evaluated layout families, workloads and objective definitions, the proposed co-access-aware joint layout mechanism did not demonstrate material incremental benefit beyond conventional frame-granularity selection. The remaining oracle headroom was workload-dependent and attributable to an established storage/read-amplification trade-off.

This is **not** the claim that joint retrieval-storage optimization is universally ineffective, and must not be cited as one.

**Recommendation: terminate the original mechanism.** Do not build Phase 1 on "co-access-aware joint design" as specified. A candidate successor *measurement* that does not attempt to rescue this hypothesis is prepared, and only prepared, as [the Phase 0.2 proposal](../../proposals/phase-0.2-dependency-certified-reuse.md); it is not approved for implementation.

## What the review changed (issues B1-B8)

Every item below was raised against the reviewed head `ad0effd`. Both versions of the evidence are preserved; the gate was not adjusted in either direction.

| # | Defect | Repair | Effect on the numbers |
| --- | --- | --- | --- |
| **B1** | `coaccess_counts` stored canonical `(a,b)` pairs but `_coaccess_clusters` looked them up in argument order, losing every reversed edge — it suppressed the very structure the hypothesis is about. | One `pair_key`/`pair_count` helper used for storage and both lookups; permutation and planted non-adjacent tests. | **+0.0046 pp** overall on the attribution subsample (12.0969% → 12.1015%); one `mixed` cell moves. Small in aggregate, but the mechanism is now measured correctly. |
| **B2** | `shared_para` grouped paragraphs by content digest and then **concatenated** the members, storing N copies of one paragraph. | Content deduplication separated from grouping: the frame holds each distinct payload once and every member records the same frame-relative start. | Deduplication saves **5,787 bytes over 100 instances** (57.9 B/instance; 60/100 affected). Makes `shared_para` genuinely cheapest in `redundant` (178/200 selections). |
| **B3** | The blind arm and the reference storage minimum chose from all layouts, including the gold-enumerated co-access family. | `conventional_layouts` / `oracle_informed_layouts` split; blind choice and `storage_min` computed on conventional only; joint arm keeps both. Adversarial fixture (oracle layout with storage = 1) and gold-annotation-invariance test. | No numeric change on the attribution subsample (0.12101537 both ways) because the co-access family never had the minimum storage there; the information boundary is now enforced and tested rather than incidental. |
| **B4** | Hypothetical layouts were charged the store record formula, whose per-source mapping omits the frame-relative offset and repeats a 64-hex digest and 32-byte checksum per segment. | Experimental `CDGLK1` linked pack with frame-relative offsets; serialize → drop → reload → reconstruct verified for every layout; charged bytes are the real serialised bytes. Docs corrected: the store *can* deduplicate identical whole frames, it *cannot* map subranges into grouped frames. | **Dominant driver.** Charging the store formula instead gives **4.43%** overall vs **12.10%** corrected on the subsample. The store formula over-charges segment-heavy layouts, which understated conventional grouping headroom. |
| **B5** | The audit read stored `headroom`/`headroom_conventional`, copied sensitivity and solver summaries, and did not fail on inconsistency. | Headroom and the co-access increment recomputed from objective columns per row; uniqueness, budget-cell completeness, finiteness, witness counts and objective ordering checked; non-zero exit on any violation; copied summaries labelled "consistency check only"; 12 corruption tests. | No change to reported values (they agreed), but the instrument now catches corruption. Audit exits 0 with **0 violations** on the corrected artifacts. |
| **B6** | `protocol.json` says 2.0 in the budget section and 1.25 in the gate's decision inputs; the deviation record's chronology is unverifiable; 2.0 was described as unconstrained. | `protocol.json` preserved unchanged; new `protocol-effective.json` records declared vs implemented settings, the contradiction, the retrospective chronology, and both operating points. Budget admission measured; 2.0 renamed a **cap**. | Reporting only. Admission: 2.0 excludes ≥1 layout on **8 of 15** instances. Both 1.25x (10.51%) and 2.0x (12.44%) are reported. |
| **B7** | Pilots were under-described and the cache was trusted blindly; "deployable" arms were gold-derived simulations. | Cache hits require pinned archive digests **and** a recorded content digest (both caches rebuilt at this correction; since C3 the content digest is pinned in version control instead); QASPER witness documented as a union with unmatched-evidence counts (9/212 questions, 66 strings); arms relabelled **simulated prediction policies**; `r34_observed` relabelled an **idealized oracle-verifier reference**. | No change to headroom. Provenance and labelling only. |
| **B8** | Phase 0.2 required certified reuse to beat *identical* uncertified reuse — algebraically impossible with non-negative certificate overhead — and used recomputation as the only denominator. | Proposal rewritten: eight correctness-equivalent arms, gate measured against the strongest correctness-equivalent incumbent, certificate attribution via reduced validation cost / more safely reusable state / defined assurance gain; trust model, dependency-completeness assumptions, verification contract and failure conditions specified; unsupported prior-art claim withdrawn; negative controls corrected. | None (proposal only). Recommendation is **AUDIT FURTHER**, not implement. |

Nothing was tuned toward a passing or failing result. Seeds (`--seed 156`), weights, workload definitions, layout families and the 10% threshold are identical to the reviewed run; the corrected result happens to be more favourable to headroom overall and still fails the gate on HotpotQA and `paper_like`.

## Review 2 corrections (C1-C4)

Review 2 accepted B1, B2, B3 and B6, accepted B8 as an unimplemented proposal, and independently recomputed the corrected objective values. It required four further corrections. All four are implemented. No workload, instance set, seed, weight, layout family or budget factor changed, and no reviewed artifact was rewritten: the corrected heterogeneous-format results remain preserved at `014228b` with recorded digests in [`reviewed-heads/014228b/MANIFEST.md`](../../../experiments/joint-evidence/reviewed-heads/014228b/MANIFEST.md).

### C1 — matched-format storage ablation

The reported experiment charges whole/fixed/CDC layouts by the shipped `FrameSourceStore` record formula and grouped/shared layouts by the experimental `CDGLK1` linked pack, so a physical-layout decision and a metadata-encoding decision are priced by the same objective. [`matched_format.py`](../../../experiments/joint-evidence/matched_format.py) holds the encoding fixed:

| Arm | Representation space | Accounting |
| --- | --- | --- |
| **A** | all 15 layouts | heterogeneous — store formula for store-expressible layouts, `CDGLK1` for hypothetical ones. **The reported experiment.** |
| **B** | all 15 layouts | matched — every layout charged its actual `CDGLK1` serialised length (`dataclasses.replace(layout, storage_bytes=layout.storage_serialized_bytes)`) |
| **C** | the 6 store-expressible layouts | real store formula — a restricted representation-space reference, **not** a matched test |

Same 1,000 main instances, 240 sweep instances, 60 QASPER and 60 HotpotQA instances, same weights, prediction seed, layout definitions and budget factors. Each arm is also evaluated against **its own** conventional storage minimum (relative budget), and A and B additionally against a **common absolute byte cap**, so a change in feasible-layout admission is separated from a change in accounting. Per instance and per budget the diagnostic records blind / conventional / joint best layout, `J` for each, headroom, incremental co-access, storage minimum and cap, and the storage, acquisition and update components.

| Instance set | factor | A (heterogeneous) | B (matched `CDGLK1`) | C (store-only reference) |
| --- | ---: | ---: | ---: | ---: |
| synthetic main, 1,000 | 2.0 relative | **12.4375%** | **10.0427%** | 3.8462% |
| synthetic main, 1,000 | 2.0 common absolute | 12.4375% | 10.0427% | — |
| synthetic main, 1,000 | 1.25 relative | 10.5055% | 5.4125% | 3.0114% |
| synthetic main, 1,000 | 1.25 common absolute | 10.5055% | 8.4096% | — |
| synthetic sweep, 240 | 2.0 relative | 12.3919% | 10.8580% | 3.9312% |
| QASPER dev, 60 articles | 2.0 relative | 16.0100% | 16.0159% | 13.9510% |
| HotpotQA dev, 60 questions | 2.0 relative | 0.0062% | 0.0300% | 0.0000% |

Per family, matched arm B at 2.0 on main instances: `uniform` 26.93%, `clustered` 7.16%, `mixed` 7.23%, `redundant` 7.99%, `paper_like` 0.90%; overall median 7.40%, 755/1,000 strictly positive. (Heterogeneous arm A: 28.48%, 9.80%, 10.62%, 10.92%, 2.37%; store-only arm C: 14.39%, 2.55%, 1.74%, 0.22%, 0.32%.)

**Attribution of format effects versus layout effects.** At an equal byte cap and factor 2.0 the encoding mix is worth **2.39 pp** of the 12.44 pp headline (≈19% of it); the remaining **10.04 pp** survives when every layout is charged the same linked-pack encoding. At factor 1.25 the equal-bytes difference is **2.09 pp** (10.51% → 8.41%); the rest of the larger relative-budget gap (5.41%) is an *admission* effect, not a layout effect: arm B's conventional storage minimum is 7,753 B against 9,004 B, so a factor-of-1.25 cap admits fewer grouped layouts. The store-only reference stays far below both (3.85%), so what A and B both measure is physical grouping, not the ability to name a layout the deployed format cannot express.

**The mechanism conclusion is unchanged and the conventional-layout headroom is real.** Under matched accounting the co-access family contributes **0.0032 pp** mean, **2.23 pp** maximum, on 2 of 1,000 instances (heterogeneous: 0.0042 pp, 2.10 pp, 4/1,000); QASPER 0.0115 pp on 1/60; HotpotQA exactly 0. A co-access layout is selected on 3/1,000 matched versus 5/1,000 heterogeneous. Neither the negative result nor the grouping gain depends on the mixed encodings.

**What this changes in the claims.** The B4 diagnostic (4.43% store formula vs 12.10% corrected) conflated two effects: real encoding cost and cap/admission shifts, because the cap is a multiple of the storage minimum. Measured at equal bytes, encoding is worth about **2.4 pp, not 7.7 pp**. The headline numbers above remain the heterogeneous-accounting experiment that was actually run; every statement about layout headroom is now given in both accountings.

### C2 — audit gaps closed

`audit_results.py` now treats `incremental_coaccess` as mandatory, rejects non-finite budget factors, checks every derived metric (headroom, conventional headroom, co-access increment) for finiteness **before** comparing — `nan > tolerance` is false, so a NaN previously passed — and requires `J_joint <= J_joint_conventional <= J_independent` within tolerance. It also verifies that the expected instance count and every per-family count match the committed run configuration, and (where the fields exist) that storage sizes are positive and the selected layout fits its recorded cap. Nine new corruption tests cover a NaN in each derived metric, a missing `incremental_coaccess` column, removal of all five budget rows for one instance, a conventional oracle worse than the independent arm, non-finite budget factors, an over-cap selected layout, zero storage size and a dropped family; each makes the audit exit nonzero. The audit still makes no claim to validate raw solver or sensitivity measurements: those remain labelled summary consistency checks.

### C3 — pilot caches authenticated against independent digests

Previously the parsed-content digest was stored in the same mutable cache as the payload, which detects corruption but not origin. Both corpora are now authenticated against digests pinned in version-controlled [`corpus-provenance.json`](../../../experiments/joint-evidence/corpus-provenance.json) (archives: QASPER tar `a28fdf…`, dev member `2ae7ee…`, parsed content `8dd686…`; HotpotQA source `e3da07…`, parsed content `a05598…`), and the payload's self-recorded digest is no longer trusted. `test_pilot_provenance.py` shows that a payload modified and re-digested by its own scheme is still rejected. Both caches authenticated on the rerun (`cache_rebuilt: false`); the pilot sample, witness definitions and exclusion rules are unchanged, and the pilot numbers are identical.

### C4 — Phase 0.2 denominator corrected

Section 6.1 of the [Phase 0.2 proposal](../../proposals/phase-0.2-dependency-certified-reuse.md) now defines `W_incumbent` as the minimum over **all** applicable correctness-equivalent incumbents — full recompute, CDG cached/shared, prepared/temporal, conventional exact incremental maintenance and conservative validation — with eligibility defined by equivalent output semantics, correctness, resource accounting and trust model, and an explicit rule that a cheaper valid incumbent is not excluded for lacking the certificate format. The proposal additionally charges rebuild-on-verification-failure and any other work needed to return a correct result. The 15% threshold, the two-family requirement and the **AUDIT FURTHER** disposition are unchanged, and no Phase 0.2 code was written.

## Protocol deviations and provenance

`protocol.json` was never edited; its digest matches `results.json`. The three pre-run design changes are recorded, with the information available at the time, in [protocol-deviations.md](../../../experiments/joint-evidence/protocol-deviations.md). **The chronology is a retrospective reconstruction**: the repository contains no timestamped earlier protocol version, no pre-run log and no preregistration record, and none has been manufactured. The only in-artifact trace of 1.25 as a primary point is the gate's `decision_inputs` field. Both operating points are reported.

## Environment and test record

| Item | Value |
| --- | --- |
| Platform | Linux x86_64, Python 3.12.3 |
| `zstandard` | 0.25.0 (libzstd 1.5.7) |
| `scipy` | 1.14.1 (HiGHS), `numpy` 2.2.6 |
| SQLite | 3.45.1 (Python `sqlite3` module) |

| Command | Result |
| --- | --- |
| `.venv/bin/python -m unittest discover -s experiments/joint-evidence -p 'test_*.py'` | **Ran 72 tests — OK** |
| `SQLITE3EXT_INCLUDE=/tmp/sqlite-headers .venv/bin/python -m unittest discover -s tests/integrated -p 'test_*.py'` | **Ran 177 tests — OK (skipped=1)** |
| same without `SQLITE3EXT_INCLUDE` | **2 failures**, `test_baseline_contract.NativeFts5Contract` |
| `benchmark.py --instances 1000 --validate --seed 156` | exit 0, 175 s |
| `benchmark.py --pilot --pilot-sample 60` | exit 0, 8 s (cache authenticated against the pinned digests: `cache_rebuilt: false` for both corpora) |
| `matched_format.py --stage synthetic --families uniform,clustered` | exit 0, 44 s, 12,400 rows |
| `matched_format.py --stage synthetic --families redundant,mixed,paper_like` | exit 0, 67 s, 18,600 rows |
| `matched_format.py --stage pilot` | exit 0, 9 s, 3,000 rows |
| `matched_format.py --stage summarize` | exit 0, 34,000 rows aggregated |
| `benchmark.py --sensitivity` | exit 0 |
| `audit_results.py` | exit 0, **0 violations** |
| `attribution.py --seeds 20` | exit 0 |

The two native-baseline failures are **environmental and demonstrated**: a detached worktree at the unchanged parent `b402ef9` fails the same 2 tests without the header and passes with it in this same image. No baseline test was skipped, weakened or removed.

## Limitations

- **H is an exchange rate, not latency.** The sweep spans 1.50%-33.74%; every threshold must be quoted with its weights.
- **The budget cap interacts with the storage basis.** The cap is `factor * storage_min`, so the accounting used for grouped layouts shifts which layouts are feasible. This is why B4 appeared to change the headline so much: at equal bytes the encoding mix is worth about 2.4 pp, and the rest of that 7.7 pp gap was admission. It remains a modelling dependency, not a physical fact.
- **The headline is reported under heterogeneous accounting**, because that is the experiment that was run (real store bytes for deployable layouts). The matched-format arm charges every layout its linked-pack length, which no shipped format can serve for the store-expressible layouts either; it is the comparable measurement, not the deployable one.
- Factor 2.0 is a cap: on 8 of 15 seeded instances at least one enumerated layout exceeds it.
- Annotation coverage only: no semantic entailment, no answer correctness, no decoded-byte amplification, no CPU or device I/O.
- **No cross-query frame reuse is credited**, so `C` is an upper bound on a caching system's read cost.
- The co-access family consumes oracle-grade annotated co-access counts; the conventional-only column prices that privilege (at 0.0042 pp).
- Deployable arms are **simulated prediction policies** derived from gold labels under a declared noise model; they establish an information boundary, not an end-to-end evidence predictor. `r34_observed` is an idealized oracle-verifier reference.
- Both pilots are development corpora already used by this project.
- Grouped/shared layouts are byte-accurate and serialisation-verified but **not deployable** through the shipped `FrameSourceStore`; that format cannot map a document onto a subrange of a shared frame.

## Secondary findings

1. **R34 replicates and is worse than reported.** Complete-witness rates are 0.18% (`r33_greedy`) and 0.23% (`r34_repair`) synthetic, 3.14% on QASPER, 11.67% / 10.00% on HotpotQA, versus 100% for the gold-informed arms. Cost columns for those arms are **not like-for-like**; their apparent advantage is under-acquisition, not superiority.
2. **Under-charging metadata can change a conclusion.** The store record formula repeats a 64-hex digest and a 32-byte checksum per segment; a linked pack stores one digest per frame and uvarint offsets. The difference is enough to move measured headroom from 4.43% to 12.10% on the same instances.
3. **A control that cannot fail is not a control.** The co-access family lost 995/1,000 times; before the B1 repair it was being compared with a lookup that could not see reversed pairs. Correctness of the mechanism's own implementation is a precondition for rejecting it.

## Reproduction

```bash
python3 -m venv .venv && .venv/bin/pip install "zstandard==0.25.0" "scipy==1.14.1"
.venv/bin/python -m unittest discover -s experiments/joint-evidence -p 'test_*.py' -v
.venv/bin/python experiments/joint-evidence/benchmark.py --out-dir experiments/joint-evidence --instances 1000 --validate --seed 156
.venv/bin/python experiments/joint-evidence/benchmark.py --out-dir experiments/joint-evidence --pilot --pilot-sample 60
.venv/bin/python experiments/joint-evidence/benchmark.py --out-dir experiments/joint-evidence --sensitivity
.venv/bin/python experiments/joint-evidence/audit_results.py
.venv/bin/python experiments/joint-evidence/matched_format.py --stage synthetic --families uniform,clustered
.venv/bin/python experiments/joint-evidence/matched_format.py --stage synthetic --families redundant,mixed,paper_like
.venv/bin/python experiments/joint-evidence/matched_format.py --stage pilot
.venv/bin/python experiments/joint-evidence/matched_format.py --stage summarize
.venv/bin/python experiments/joint-evidence/attribution.py --seeds 20
```

Artifacts (SHA-256, corrected run):

| File | SHA-256 |
| --- | --- |
| `protocol.json` (unchanged) | `8ab08ef0317587f985ac2591abf954ad01fc5e7668adb56b7abbcce9b4ae9d2b` |
| `oracle_headroom.csv` (6,200 rows) | `5ce8c79f242ecad6fd045ff9810f4cb216b306f86dd72b9138538a8d709fe04f` |
| `headroom_vs_factors.svg` | `e8c1b79f4685d6b68ecc5727aca0cc82921bd65336062445065d494bb2533098` |
| `results.json` | `8e3b4801e5267b8a38043dfebc3a9cbd4cb9e822dae69d2ea794502a2436655a` |
| `pilot_qasper.csv` | `76be0d07427afa5bafaff514f5ab9f6f57e64f2cc3538b94fa499547f7fc7c76` |
| `pilot_hotpotqa.csv` | `8d1e8d4a0b82eafd7508e7b6baec0835870906f4b41e642b6c3de3727b3a4364` |
| `audit_recomputed.json` | `197165e75db4fc0fd833ab5c57d891a2a33e1c4e3bfa61b7206e64b5c9581ff3` |
| `attribution.json` | `bd443bf4af95207dc53df85d2bd4d2f284027a5d05b36d99985b53a04c8d394d` |

Pre-correction artifacts and hashes: [`pre-correction/MANIFEST.md`](../../../experiments/joint-evidence/pre-correction/MANIFEST.md).

Corpus provenance: QASPER 0.3 tar SHA-256 `a28fdf966db827bcee3d873107d6b6669864fb7ca8fbf73a192f5e39191bdb5a`, dev member `2ae7ee62a65b1c4225791c70de80c2aad4e8998cf1fd4f09a53103db4f21af93`, content digest `8dd6860aeb57f2d10148e73963beb3d3a3d970d13cd949f52eff8cb75534d555`; HotpotQA distractor dev JSON SHA-256 `e3da074df24e8369009918aa5cdbdd254dadcde4c63f7569d36afd6f2268caa8`. Both fetched transiently and never committed.
