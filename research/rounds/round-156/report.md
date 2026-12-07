# R156 / Phase 0.1: Joint evidence-selection and physical-layout oracle

**Status: GATE NOT PASSED (split verdict).** Real annotated evidence is not uniformly favourable: QASPER dev shows **14.21%** mean headroom (median 14.95%) while HotpotQA distractor dev shows **exactly 0.00%** on all 60 questions and all budget factors. Synthetic families average **4.25%** mean headroom with a **0.0** median, and the largest synthetic gain appears in the neutral `uniform` control family, not in a family built to reward coupling. The measured headroom is a **compressed-frame granularity / read-amplification** trade-off, not evidence co-access structure: the oracle-grade co-access layout family was selected in **2 of 1,000** synthetic instances and never on the pilots.

This round implements the external planner's Phase 0.1 (`experiments/joint-evidence/`, protocol SHA-256 `8ab08ef0317587f985ac2591abf954ad01fc5e7668adb56b7abbcce9b4ae9d2b`). Nothing in the plan's methodology was substituted.

## Research question

Independent compression and evidence-selection decisions may leave measurable efficiency on the table. Does jointly selecting the physical layout and the evidence acquisition rule reduce the declared objective

```
J(G, pi) = lambda_s * S(G) + sum_q C(G, pi, q) + lambda_u * U(G)
```

relative to the best acquisition-blind layout decision? The metric is `H = (J_independent - J_joint) / J_independent`. It bounds what a deployable joint algorithm could reach; it is not a deployable gain.

**H is an improvement under an explicitly chosen exchange rate, not a latency or end-to-end reduction.** It is the percent reduction of a weighted sum in which one stored byte is traded for `read_weight` read bytes and `lambda_u` update bytes. A value of 4.25% means "4.25% less of that weighted sum under these declared weights"; it does not mean 4.25% faster, 4.25% less I/O, or 4.25% cheaper to run. Nothing in this round measured wall-clock time, CPU, decoded bytes or device I/O, and R29/R53 already showed that compressed read bytes are not latency. Every percentage in this report carries the weight set with it.

## What was built

`experiments/joint-evidence/` contains the five files the plan names.

| File | Contents |
| --- | --- |
| `protocol.json` | Frozen objective, weights, gold-information separation, 15 layout candidates in 6 families, workload and budget declarations, exhaustive/ILP contract, baselines, falsification gate. |
| `candidate_layouts.py` | Evidence-set model and physical layout enumeration: independent Zstandard frames, fixed 4/16/64 KiB frames, content-defined frames (1/4/16 KiB average, via `cdg.compressed_store.content_defined_chunks`), adjacent paragraph groups of 2/4/8, evidence co-access groups of 2/4/8, and shared content-addressed dependencies (`shared_para`, `shared_cdc_1024`). |
| `oracle.py` | Objective, exhaustive search on R33 `selection_lab.cost/covered/exact`, binary ILP on `scipy.optimize.milp` (HiGHS), acquisition-blind layout rules, the three named baselines plus R34 `acquire_with_observation`, and gold/deployable separation. |
| `benchmark.py` | 1,000 seeded synthetic instances in five families, the factor sweep, the QASPER and HotpotQA development pilots, CSV, three-panel SVG, weight sensitivity. |
| `test_oracle.py` | 20 tests: exact reconstruction of every layout, real `FrameSourceStore` byte and read accounting, exhaustive-versus-ILP agreement, `J_joint <= J_independent`, and enforcement of the gold/deployable split. |

Storage `S` is not a model estimate: it uses the exact pack and index record byte formulas of `FrameSourceStore`, validated against a materialised store (`0` mismatches over 45 store builds). Read cost `c_f` is a frame's compressed payload length, which is exactly what the store reports per frame, so a shared frame is charged once per query by construction.

## Correctness checks

| Check | Result |
| --- | --- |
| Exhaustive search versus ILP on every small problem (20 instances x 15 layouts x queries) | **6,000** problems, **0** disagreements, maximum absolute cost difference **0.0** |
| ILP beyond the exhaustive range (unrestricted candidate pools) | **1,200** problems with up to **40** candidates, all covered exactly |
| Layout reconstruction of every candidate span | **225** layouts exact |
| Modelled storage and per-span reads against a materialised `FrameSourceStore` (whole/fixed/CDC) | **45** store builds, **0** byte or read-accounting mismatches |
| `J_joint <= J_independent`, and `headroom >= 0` | asserted per row; every row satisfies it |
| Deployable policies invariant to gold labels, no gold channel in the observation type | 20/20 tests pass |

## Four quantities that must not be conflated

The round produces four different things, and the negative result depends on keeping them apart. Only the fourth is the plan's hypothesis.

| Quantity | What it is | Value here |
| --- | --- | --- |
| **1. Gold-informed oracle headroom** | Best achievable reduction of `J` when the layout decision may read the workload's annotated evidence co-access structure and each query gets the exact optimum. An upper bound on any joint algorithm, not a gain anyone can deploy. | Synthetic mean **4.25%** (median 0.00%), QASPER **14.21%**, HotpotQA **0.00%** |
| **2. Deployable acquisition performance** | What the policies that can actually run from observations achieve under the declared 15% label noise. Reported separately, never used as the H denominator. | Complete-witness recovery **0.2%** (synthetic), **3.1%** (QASPER), **10-12%** (HotpotQA) versus **100%** for the gold-informed arm |
| **3. Conventional frame-granularity benefit** | What a *fixed*, evidence-blind frame-size policy obtains on the same objective: choose 4 KiB or 16 KiB CDC frames once, no workload information at all. | Equals the joint figure to four decimals in every family (`mean_headroom_conventional_layouts` = `mean_headroom`); i.e. effectively **all** of the measured headroom |
| **4. Incremental benefit attributable to co-access** | The part of the headroom that exists *because* the layout follows evidence co-access structure — the plan's mechanism, isolated. | Co-access layouts selected **2 / 1,000** synthetic instances and **0 / 60** on both pilots; joint minus conventional = **0.00 pp**. Statistically indistinguishable from zero |

The fourth quantity is the one the hypothesis is about, and it is the one that is zero. The 14.21% QASPER figure is quantity 1 reduced by quantity 3 — a storage/read exchange rate obtainable from quantity 3 alone. Note also that quantity 2's negative "headroom" against R33/R34 (-20.9% and -25.9% on `clustered`) is **under-acquisition**, not cost superiority: those arms recover a complete witness on under 4% of queries.

## Synthetic workloads: 1,000 instances, 5 families

200 seeds per family, 6 documents of 12 paragraphs (~5-7 KB per document), 6 queries, 10 facets, primary budget factor 2.0 (unconstrained), label noise 0.15. 240 additional instances form the one-factor-at-a-time sweep.

| Family | mean H | median H | max H | share > 0 | H, conventional layouts only | joint storage / independent |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `uniform` (rho 0, no redundancy) | **16.21%** | 16.64% | 29.11% | 1.00 | 16.21% | 1.60x |
| `clustered` (rho 0.9) | 2.55% | 0.92% | 14.36% | 0.62 | 2.55% | 1.12x |
| `mixed` (rho 0.5, redundancy 0.3) | 1.76% | 0.00% | 12.62% | 0.42 | 1.76% | 1.10x |
| `redundant` (redundancy 0.6) | 0.41% | 0.00% | 12.15% | 0.12 | 0.40% | 1.05x |
| `paper_like` (rho 0.7, redundancy 0.15) | **0.32%** | 0.00% | 7.89% | 0.12 | 0.32% | 1.02x |

Overall: mean **4.25%**, median **0.00%**, 45.7% of instances strictly positive. Budget curve (mean H): 1.0x **0.00%**, 1.1x **0.34%**, 1.25x **3.01%**, 1.5x **3.79%**, 2.0x **4.25%** — monotone in the admissible layout set, and exactly zero when only storage-minimal layouts fit, as the definition requires.

**The headroom is not co-access headroom.** Jointly selected layouts are frame-granularity choices (`cdc_16384` 356, `fixed_16384` 231, `fixed_4096` 164, `cdc_4096` 130, `adjacent_para_2` 96, `shared_para` 9 instances). Co-access groups were selected **2 / 1,000** times, and `headroom_conventional` equals `headroom` to four decimals in every family: removing the oracle-grade co-access family from the joint arm changes nothing.

## Development pilots on real annotated evidence

Both corpora are development data already used by earlier CDG rounds (R54-R59, R96-R113). Neither is a hold-out and no confirmatory claim attaches to these numbers.

| Pilot | Instances | Queries | Candidates | mean H | median H | share > 0 | joint layouts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| QASPER 0.3 dev | 60 articles | 191 | 2,725 | **14.21%** | 14.95% | 0.92 | `fixed_4096` 22, `cdc_4096` 14, `fixed_16384` 6 |
| HotpotQA distractor dev | 60 questions | 60 | 2,489 | **0.00%** | 0.00% | 0.00 | identical to the independent choice in 60/60 |

QASPER: the acquisition-blind arm picks coarse units (`cdc_16384` 31, `fixed_65536` 24) and the joint arm picks 4 KiB frames on **55 of 60** articles, spending **1.30x** the storage to cut summed compressed read bytes. Mean headroom by budget: 1.0x 0.00%, 1.1x 4.58%, 1.25x 10.06%, 1.5x 13.89%, 2.0x 14.21%.

HotpotQA: **exactly zero**, with the joint arm choosing the same layout as the independent arm on every question and at every budget.

**Scope of the HotpotQA arm.** It is an *annotation-conditioned oracle mechanism experiment* over a fixed ten-paragraph distractor pool: candidate units are the annotated sentences, the pool is what the distractor setting supplies, and the oracle may read the gold supporting-fact annotations when choosing the layout. It is **not** full-corpus retrieval over HotpotQA, and its exact zero says nothing about retrieval over the full corpus — only that at one question per ~6 KB pool, with this candidate decomposition, joint layout selection has no room to help. Treat it as a mechanism probe that failed to fire, not as a benchmark score. Ten context paragraphs of ~0.4 KB serving a single question give coarse framing nothing to waste: the read amplification that joint optimization exploits does not exist at that query-per-corpus ratio.

## Why the QASPER headroom appears, and why it is not the plan's hypothesis

`J` charges stored bytes once and read bytes once per query. Coarse frames therefore hurt in proportion to *documents touched per query x queries served per stored corpus*. QASPER serves ~3.2 questions per paper from a ~8 KB storage-minimum article: whole-article reads per question are 3-6x the cost of reading the two or three paragraphs actually needed, and that repetition across questions pays for 30% more storage. HotpotQA serves one question per 6 KB pool, so the same mechanism yields nothing. The `uniform` synthetic family reproduces the QASPER regime (evidence spread across all six documents) and shows 16%; `paper_like`, where evidence concentrates in two hot documents, shows 0.3%.

In other words: the plan's specific joint hypothesis — that *evidence co-access structure* should shape the physical layout — is **not supported**. What this oracle measures is the already-known block-size / read-amplification trade-off (R38, R101, R103 in this repository), restated in a joint objective. Any frame-granularity policy captures it; joint selection adds nothing on top.

## Declared weights are the exchange rate, and they matter

Predeclared weights are `lambda_s = 1`, `lambda_u = 3`, `token_weight = 0.25`, `read_weight = 1`. One-factor-at-a-time sweep (12 seeds per family, overall mean H):

| read_weight \ lambda_u | 0 | 3 | 10 |
| --- | ---: | ---: | ---: |
| 0.5 | 1.98% | 1.26% | 0.42% |
| 1.0 | 6.19% | **4.64%** | 2.55% |
| 2.0 | 16.42% | 13.07% | 7.91% |

The family *ranking* is stable (uniform > clustered/mixed > redundant/paper_like at every setting) but the magnitude is a declared exchange rate between stored and read bytes, not a discovered constant. Any claim based on H must state these weights; a 10% threshold is meaningful only relative to them. This is the single largest interpretive limitation of the round.

## Falsification gate

The declared rule: *if joint optimization produces less than 10% headroom on realistic development workloads, or only improves synthetic cases deliberately constructed to favour it, do not proceed with the full joint architecture.*

- QASPER clears 10% (14.21%); HotpotQA is exactly 0.00%. The gate therefore **does not pass uniformly**.
- The synthetic gain is **not** confined to cases constructed to favour coupling — `uniform` is the neutral control — but the realistic `paper_like` family and the `redundant` family sit at 0.3-0.4%, i.e. below any practical threshold.
- The gain that does exist is attributable to frame granularity, not to joint co-access reasoning, and would be obtained by a fixed small-block policy without any evidence-conditioned optimization.

**Verdict: negative for the stated hypothesis, and the gate is not passed.** The conclusion, stated in the form the outside reader should be able to quote without further qualification:

> Within the evaluated layout families, workloads and objective definitions, the proposed co-access-aware joint layout mechanism did not demonstrate material incremental benefit beyond conventional frame-granularity selection. The remaining oracle headroom was workload-dependent and attributable to an established storage/read-amplification trade-off.

This is a statement about *this mechanism, these layout families, these workloads and this objective*. It is **not** the claim that joint retrieval-storage optimization is universally ineffective, and it should not be cited as one. What is falsified is narrower and still useful: conditioning the physical layout on annotated evidence co-access structure, at this granularity, adds nothing over picking a small fixed frame size.

**Recommendation: terminate the original mechanism.** Do not build Phase 1 on "co-access-aware joint design" as specified in the plan. If a successor phase proceeds at all, it must target the one thing that survives — the storage/read exchange rate at a given queries-per-corpus ratio — and must charge decoded-byte amplification and measured latency, which this oracle deliberately does not. Adding cross-document frame sharing to rescue the co-access hypothesis was explicitly considered and rejected: it changes the hypothesis rather than testing it, and quantity 4 above would still be the quantity of interest. A candidate successor *measurement* that does not attempt to rescue this hypothesis — dependency-certified reuse across revision boundaries — is prepared, and only prepared, as [the Phase 0.2 proposal](../../proposals/phase-0.2-dependency-certified-reuse.md).

## Secondary findings worth keeping

1. **R34 replicates and is worse than reported.** Under 15% label noise the deployable arms *under-acquire*: complete-witness rate is 0.2% (synthetic, 6,000 queries), 3.1% (QASPER, 191 queries) and 10-12% (HotpotQA) versus 100% for the gold-informed exact arm. Cost columns for those arms are therefore **not like-for-like** and must not be read as "baselines are cheaper": the apparent negative headroom of R34 repair against the joint oracle on HotpotQA (-2.97%) is under-acquisition, not superiority.
2. **The shipped `FrameSourceStore` index record cannot express linked frames.** Its per-source frame list stores each chunk's own raw length and the loader requires it to equal the frame's length, so a frame holding pieces of several documents needs a span-offset field the format does not have. Only `whole`, `fixed` and `cdc` layouts round-trip through the real store; the grouped and shared layouts are therefore byte-accurate in this oracle but not yet deployable. This is a concrete Phase 2 blocker, found by implementing the layouts rather than by reading the code.
3. **Per-frame overhead dominates on small documents.** At ~0.4 KB paragraphs a 69-byte frame record plus its index entry is a large fraction of the payload, which is the main reason fine framing never pays on HotpotQA. Charge it, as done here, before claiming a grouping gain.

## Disclosed pre-execution design changes

Made before the frozen 1,000-instance run and the pilot, each for a stated structural reason, and the first one after a probe whose numbers are shown here rather than hidden:

1. **Document scale.** The first generator produced ~1 KB documents; a probe over 50 instances showed every one of the 15 layouts collapsing to a single whole-document frame, so H was 0.00-0.03% by degeneracy. Document scale was raised to scientific-paper scale (12 paragraphs, ~5-7 KB) so frame boundaries are a real choice. The degenerate probe measured `uniform` 0.32%, `clustered`/`redundant`/`mixed`/`paper_like` 0.00% at budget 1.25.
2. **HotpotQA candidate unit.** Each context paragraph was initially one atomic candidate, which makes every layout physically identical (0.00% by construction). Candidates were changed to the annotated sentence, the unit HotpotQA actually labels.
3. **Primary budget factor.** Declared as 1.25x, changed to the unconstrained 2.0x before the run because `J` already charges storage at `lambda_s = 1`; a binding cap can only remove layouts from the joint arm and can only shrink H. The full 1.0-2.0 curve is reported instead of a single point.

No parameter, weight, family or threshold was changed after seeing the reported results, and the sensitivity sweep was added rather than selected on.

## Boundaries

Annotation coverage only; no semantic entailment, no generated answers, no latency, CPU, decoded-byte or device-I/O measurement. No cross-query frame caching is credited, so `C` is an upper bound on a caching system's read cost. The co-access layout family consumes the workload's annotated co-access counts, which is an oracle-grade input declared in the protocol; the conventional-only columns quantify what that privilege is worth (nothing, here). The pilots are development corpora already used by this project.

## Environment and test record

| Item | Value |
| --- | --- |
| Platform | Linux x86_64, Python 3.12.3 |
| `zstandard` | 0.25.0 (libzstd 1.5.7) |
| `scipy` | 1.14.1 (HiGHS via `scipy.optimize.milp`) |
| `numpy` | 2.2.6 |
| SQLite | 3.45.1 (Python `sqlite3` module) |

Commands and their actual outcomes on this tree:

| Command | Result |
| --- | --- |
| `.venv/bin/python -m unittest discover -s experiments/joint-evidence -p 'test_*.py'` | **20 tests, OK** |
| `SQLITE3EXT_INCLUDE=/tmp/sqlite-headers .venv/bin/python -m unittest discover -s tests/integrated -p 'test_*.py'` | **177 tests, OK** (1 skipped) |
| same, without `SQLITE3EXT_INCLUDE` | **2 failures**, both `tests.integrated.test_baseline_contract.NativeFts5Contract` |
| `.venv/bin/python experiments/joint-evidence/benchmark.py --instances 1000 --validate --seed 156` | exit 0, 134 s |
| `.venv/bin/python experiments/joint-evidence/benchmark.py --pilot --pilot-sample 60` | exit 0, 5 s |
| `.venv/bin/python experiments/joint-evidence/benchmark.py --sensitivity` | exit 0, 58 s |
| `.venv/bin/python experiments/joint-evidence/audit_results.py` | exit 0, recomputation agrees with `results.json` |

The two native-baseline failures are **environmental, and demonstrated rather than asserted**: a detached worktree at the unchanged parent commit `b402ef9` runs the same baseline-contract module and fails the same 2 tests without the header (`FAILED (failures=2)`), and passes with it (`OK`). The image has no root-installed SQLite extension development headers, so `sqlite3ext.h` is absent; the file was fetched from the SQLite amalgamation into `/tmp/sqlite-headers` and passed via `SQLITE3EXT_INCLUDE`. **No baseline test was skipped, weakened, removed or marked expected-failure.**

`experiments/joint-evidence/audit_results.py` is an independent recomputation, written against the raw CSV and JSON only: it re-derives rows, independent units, duplicate keys, arm completeness, per-family means and positives, conventional-only means, layout frequencies, storage multipliers, sensitivity range, witness rates and an article-clustered bootstrap for QASPER, then compares against the committed summary. Its first run found a real defect — sweep instances shared `instance_id` across `rho` cells, giving 1,060 unique ids for 1,240 instances and 900 duplicate `(id, budget)` keys — which was fixed and re-run; see [protocol-deviations.md](../../../experiments/joint-evidence/protocol-deviations.md). The audit now reports 1,240 unique instances, 6,200 rows, `rows_per_instance` `[5]`, 0 duplicate keys and 0 family-mean mismatches.

## Reproduction

```bash
python3 -m venv .venv && .venv/bin/pip install "zstandard==0.25.0" "scipy==1.14.1"
.venv/bin/python -m unittest discover -s experiments/joint-evidence -p 'test_*.py' -v
.venv/bin/python experiments/joint-evidence/benchmark.py --out-dir experiments/joint-evidence --instances 1000 --validate
.venv/bin/python experiments/joint-evidence/benchmark.py --out-dir experiments/joint-evidence --pilot --pilot-sample 60
.venv/bin/python experiments/joint-evidence/benchmark.py --out-dir experiments/joint-evidence --sensitivity
```

Local wall time: 134 s for the 1,240-instance synthetic run with validation, 5 s for both pilots (cached corpus downloads), 58 s for the sensitivity sweep, 0.6 s for the test suite.

Artifacts (SHA-256):

| File | SHA-256 |
| --- | --- |
| `protocol.json` | `8ab08ef0317587f985ac2591abf954ad01fc5e7668adb56b7abbcce9b4ae9d2b` |
| `oracle_headroom.csv` | `6dc88b43520c22292b372a14cac13239e6936255d13a97e8e34a72f35aaac027` |
| `headroom_vs_factors.svg` | `dbff1272057b68a3ce01eecc4944b1e671c4aa45ce66858e0667c36907932591` |
| `results.json` | `d140f095f465861621bba68c51356b9c713c61bd9bb9efc91f76d8a546b05eaf` |
| `pilot_qasper.csv` | `ef07b7845f0e8ef9a4d4d31eb0bdfb167dcecded482c5c5b1a428a6030bdfe5e` |
| `pilot_hotpotqa.csv` | `3c35b56bf4fc4302a95663301ff8d4ac8a8b78f82b6aeef0a0df2e53c94c4b7f` |
| `audit_recomputed.json` | `f38c8c1512f81cd266eb4916ae54e447c0cb26c66761aa1808c628cd6d36073b` |

[protocol](../../../experiments/joint-evidence/protocol.json) · [oracle_headroom.csv](../../../experiments/joint-evidence/oracle_headroom.csv) (6,200 rows) · [audit script](../../../experiments/joint-evidence/audit_results.py) · [audit output](../../../experiments/joint-evidence/audit_recomputed.json) · [protocol deviations](../../../experiments/joint-evidence/protocol-deviations.md) · [headroom vs factors plot](../../../experiments/joint-evidence/headroom_vs_factors.svg) · [results.json](../../../experiments/joint-evidence/results.json) · [QASPER pilot](../../../experiments/joint-evidence/pilot_qasper.csv) · [HotpotQA pilot](../../../experiments/joint-evidence/pilot_hotpotqa.csv) · [oracle](../../../experiments/joint-evidence/oracle.py) · [layout enumeration](../../../experiments/joint-evidence/candidate_layouts.py) · [driver](../../../experiments/joint-evidence/benchmark.py) · [tests](../../../experiments/joint-evidence/test_oracle.py)

Corpus provenance: QASPER 0.3 tar SHA-256 `a28fdf966db827bcee3d873107d6b6669864fb7ca8fbf73a192f5e39191bdb5a` (dev member `2ae7ee62a65b1c4225791c70de80c2aad4e8998cf1fd4f09a53103db4f21af93`); HotpotQA distractor dev JSON SHA-256 `e3da074df24e8369009918aa5cdbdd254dadcde4c63f7569d36afd6f2268caa8`. Both fetched transiently and never committed.
