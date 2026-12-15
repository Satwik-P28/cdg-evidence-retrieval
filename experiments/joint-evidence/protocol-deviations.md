# Protocol deviations, Phase 0.1 (R156)

This file records every departure from the frozen protocol in the order it happened, what information was available when the decision was made, and what it does to the reported numbers. It is written after the run, from the run log, the git history and the audit script; **it is a retrospective reconstruction, not a preregistration, and is not presented as one.**

## Provenance of this record (added after external review, issue B6)

The repository can establish only the following:

- `protocol.json` has exactly one committed version (added in commit `d5c9a65`) and its SHA-256 matches the digest recorded in `results.json`.
- The committed protocol **contradicts itself** about the primary operating point: `budget.primary_operating_point` is `2.0`, while `falsification_gate.decision_inputs[0]` names `1.25` as primary.
- There is **no timestamped earlier protocol version, no pre-run log and no preregistration artifact** in the repository.

Therefore the statement below that "1.25 was declared first and changed to 2.0 before the frozen run" rests on the authors' recollection and on the surviving `decision_inputs` line. It is a retrospective reconstruction. Earlier drafts of this file asserted that the protocol "was never edited" as if that settled the chronology; it does not — it settles only that there is a single committed protocol file. Both operating points are now reported in full (`1.25x` → 10.51%, `2.0x` → 12.44% corrected), and `protocol-effective.json` records declared versus implemented settings.

Also corrected: the protocol's claim that factor 2.0 is "unconstrained" is **false as written**. Measured on 15 seeded instances, 2.0 admits every one of the 15 enumerated layouts on only 7 of them. It is reported as the **2.0x capped budget**.

---

## 1. Document scale raised, after a probe

| | |
| --- | --- |
| **When** | Before the frozen 1,000-instance run and before either pilot. |
| **Information available** | A 50-instance probe at the original ~1 KB document scale, in which all 15 candidate layouts collapsed to a single whole-document frame. |
| **What changed** | Synthetic documents raised to scientific-paper scale: 12 paragraphs, ~5-7 KB per document. |
| **Recorded numbers from the probe** | `uniform` 0.32%, `clustered`/`redundant`/`mixed`/`paper_like` 0.00%, at budget factor 1.25. |
| **Effect on the reported result** | The protocol's question is about choosing frame boundaries. At ~1 KB there were no boundaries to choose and H was 0.00-0.03% by degeneracy. The scale change is what makes the experiment able to return either answer, and was made before any headline number existed. |

## 2. HotpotQA candidate unit changed from context paragraph to annotated sentence

| | |
| --- | --- |
| **When** | Before the pilot run; after the corpus was loaded and its structure inspected. |
| **Information available** | One context paragraph per atomic candidate makes all 15 layouts physically identical (the paragraph is the frame at every granularity), so H is 0.00% by construction. |
| **What changed** | Candidates are annotated sentences, the unit HotpotQA itself labels. |
| **Effect on the reported result** | This is why the arm can discriminate at all. **Consequence for interpretation:** it is an annotation-conditioned oracle mechanism experiment over a fixed ten-paragraph distractor pool, not full-corpus retrieval. |

## 3. Primary budget factor moved from 1.25x to 2.0x

| | |
| --- | --- |
| **When** | Per this record, declared as 1.25x and changed to 2.0x before the frozen run. The surviving evidence is `falsification_gate.decision_inputs[0]`, which still names 1.25; see "Provenance" above. |
| **Information available** | `J` already charges stored bytes at `lambda_s = 1`. A binding storage cap can only remove layouts from the joint arm's feasible set and can only shrink H, so a capped primary budget reports an artefact of the cap alongside the mechanism. |
| **What changed** | Primary budget factor 2.0x. **Not** "unconstrained": measured admission is 7/15 instances at 2.0. |
| **Effect on the reported result** | The full curve is reported: 0.00 / 7.18 / 10.51 / 12.34 / 12.44% (corrected). A reader who prefers the gate's declared 1.25x gets 10.51% and the same verdict. |

---

## Post-run changes (not protocol deviations, disclosed for completeness)

### 4. Instance identifiers made unique

The first audit found that sweep instances shared an `instance_id` across the five `rho` cells (1,060 unique ids for 1,240 instances, 900 duplicate keys). The tag now includes the swept value. No measurement changed.

### 5. Local virtualenv renamed `.venv-joint` to `.venv`

Environment only; no tracked file and no dependency version changed.

### 6. Corrections required by the PR #149 external review (B1-B8)

Applied after the review of head `ad0effd`, on the same branch, with the pre-correction artifacts preserved byte-for-byte in `pre-correction/`. Full mapping in the report's "What the review changed" section. In summary:

- **B1** symmetric co-access pair lookup (a real defect in the mechanism's own implementation);
- **B2** content deduplication separated from grouping in `shared_para`;
- **B3** blind arm and reference storage minimum restricted to conventional layouts;
- **B4** hypothetical layouts charged their actual serialised bytes, including frame-relative offsets;
- **B5** fail-closed independent audit replacing the aggregating one;
- **B6** this file's provenance section plus `protocol-effective.json`;
- **B7** provenance-checked pilot caches and precise pilot/deployable-arm labelling;
- **B8** Phase 0.2 proposal rewritten around correctness-equivalent comparators.

Seeds (`--seed 156`), weights, layout families, workload definitions and the 10% threshold were unchanged. The corrected headline is higher (mean 12.44% vs 4.25%); the mechanism-specific increment remains ≈ 0 (0.0042 pp). Both versions are preserved.

---

## What was *not* changed

No weight (`lambda_s`, `lambda_u`, `token_weight`, `read_weight`), layout family, workload parameter, label-noise level, seed, budget set or falsification threshold was altered after any reported result was seen, in either version. The weight-sensitivity sweep was a declared disclosure reported in full rather than selected on. The `paper_like` family, the least favourable to the hypothesis, is predeclared and reported unmodified.
