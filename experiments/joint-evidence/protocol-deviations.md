# Protocol deviations, Phase 0.1 (R156)

This file records every departure from the frozen protocol in the order it happened, what information was available when the decision was made, and what it does to the reported numbers. It is written after the run, from the run log, the git history and the audit script; it is not a preregistration and is not presented as one.

**The frozen protocol was never edited.** `protocol.json` has SHA-256 `8ab08ef0317587f985ac2591abf954ad01fc5e7668adb56b7abbcce9b4ae9d2b` both in the tree and in `results.json` (`protocol_sha256`), so there is no revised protocol to sit beside it. Everything below is a deviation from that one document, not a version of it.

---

## 1. Document scale raised, after a probe

| | |
| --- | --- |
| **When** | Before the frozen 1,000-instance run and before either pilot. |
| **Information available** | A 50-instance probe at the original ~1 KB document scale, in which all 15 candidate layouts collapsed to a single whole-document frame. |
| **What changed** | Synthetic documents raised to scientific-paper scale: 12 paragraphs, ~5-7 KB per document. |
| **Recorded numbers from the probe** | `uniform` 0.32%, `clustered`/`redundant`/`mixed`/`paper_like` 0.00%, at budget factor 1.25. |
| **Effect on the reported result** | The protocol's question is about choosing frame boundaries. At ~1 KB there were no boundaries to choose and H was 0.00-0.03% by degeneracy, which measures the generator, not the hypothesis. The scale change is what makes the experiment able to return either answer. It was made before any headline number existed. |

## 2. HotpotQA candidate unit changed from context paragraph to annotated sentence

| | |
| --- | --- |
| **When** | Before the pilot run; after the corpus was loaded and its structure inspected. |
| **Information available** | Each HotpotQA context paragraph as one atomic candidate makes every one of the 15 layouts physically identical (the paragraph is the frame at every granularity), so H is 0.00% by construction and the pilot would have been vacuous. |
| **What changed** | Candidates are annotated sentences, the unit HotpotQA itself labels. |
| **Effect on the reported result** | This is why the HotpotQA arm can discriminate at all. It still returns exactly 0.00%, and that zero is now a measurement rather than an artefact of the candidate decomposition. **Consequence for interpretation:** the HotpotQA arm is an annotation-conditioned oracle mechanism experiment over a fixed ten-paragraph distractor pool. It is not full-corpus retrieval, and its zero does not describe retrieval over the HotpotQA corpus. |

## 3. Primary budget factor moved from 1.25x to the unconstrained 2.0x

| | |
| --- | --- |
| **When** | Declared as 1.25x in the protocol; changed before the frozen run. |
| **Information available** | `J` already charges stored bytes at `lambda_s = 1`. A binding storage cap can only remove layouts from the joint arm's feasible set and can only shrink H, so a capped primary budget reports an artefact of the cap alongside the mechanism. |
| **What changed** | Primary budget factor 2.0x (unconstrained); `primary_budget_factor` in `results.json` is 2.0. |
| **Effect on the reported result** | The full 1.0-2.0 curve is reported instead of one point, so the capped regime is still visible: mean H is 0.00% at 1.0x, 0.34% at 1.1x, 3.01% at 1.25x, 3.79% at 1.5x, 4.25% at 2.0x. A reader who prefers the originally declared 1.25x gets 3.01% and the same verdict. |

---

## Post-run changes (not protocol deviations, disclosed for completeness)

These happened after the frozen results existed. None of them changes a measurement; both are recorded because a reader comparing the committed tree to the run log would otherwise see unexplained differences.

### 4. Instance identifiers made unique (artifact defect, fixed after the audit)

The independent audit (`audit_results.py`) found that the 240 sweep instances shared an `instance_id` across the five `rho` cells: the tag was `{family}-{seed:05d}-rho`, which encodes the sweep kind but not the swept value, so 1,240 instances produced 1,060 distinct identifiers and 900 duplicated `(instance_id, budget)` keys in `oracle_headroom.csv`.

- **Fix:** the tag now includes the swept value (`...-rho0.75`, `...-redundancy0.60`). `benchmark.py` was re-run with the same seed (156) and the same arguments.
- **Effect on numbers:** none. Seeds, families, weights, layouts, budgets and the objective are untouched, only the identifier string differs; the regenerated `results.json` reports the same headline figures (synthetic mean 4.25%, median 0.00%, QASPER 14.21%, HotpotQA 0.00%). `audit_recomputed.json` now reports 1,240 unique instances, 6,200 rows, `rows_per_instance` exactly `[5]`, and 0 duplicate keys.
- **Why it matters:** without unique identifiers the sweep rows cannot be joined back to their cell, and any per-instance aggregation silently mixes cells. The audit exists to catch exactly this class of defect.

### 5. Local virtualenv renamed `.venv-joint` to `.venv`

Environment only, to fall under the repository's existing `.gitignore` entry. No tracked file changed, and no dependency version changed (`zstandard 0.25.0`, `scipy 1.14.1`).

---

## What was *not* changed

No weight (`lambda_s`, `lambda_u`, `token_weight`, `read_weight`), layout family, workload parameter, label-noise level, seed, budget set or falsification threshold was altered after any reported result was seen. The weight-sensitivity sweep was added to the protocol's declared arm list before the run as a disclosure, and is reported in full rather than selected on. The `paper_like` family, which is the least favourable to the hypothesis, was a predeclared family and is reported unmodified.
