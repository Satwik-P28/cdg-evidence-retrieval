# CDG-ROUTE-001 — protocol amendment 4, the final corrective amendment

Status: **amendment, timestamped, retained.** `PROTOCOL.md` (sha256
`b2fbdd50f01043da19dd1a0c575e717a7491c0535d98602358be573ecdc59c18`),
`PRIOR-ART.md`, and Amendments 1, 2 and 3 are unchanged. This file supersedes
`PROTOCOL.md` §3.3 item 8 and §4.4, and the corresponding wording of
`PROTOCOL-AMENDMENT-3.md`, on the points named below, and it governs where they
disagree.

Written and committed **before** `router.py` is run again at this revision. At
this commit `results/routing.json` holds the numbers of head `1739e9a` and the
corrected run has not happened.

## 1. What the targeted review found

The targeted review on draft PR #185
(`research/cdg-route-001/REVIEW-rv182-route-001-state-charge.md`) answered the
state question against the record, and the consultant ruled ACCEPT WITH CHANGES,
one blocker. The finding:

`router.py` fits **20 models** — 5 folds × 2 profiles × 2 cache states — with
separate coefficients per state. The full-arm `log F` slope is about **0.98** in
the cold state and **0.33** in the resident state, so the two states are two
different models. The route must read the cache state to pick which model to use.
That read is part of the decision and must be charged.

Amendment 3 charged the route only for metadata and token inspection, on the
ground that the state flag does not enter the regression. That reasoning is
wrong: model selection consumes the state even when the coefficients do not.

## 2. What this amendment changes

### 2.1 The charged accounting is primary again

| accounting | charge | status |
|---|---|---|
| **charged (primary)** | the whole cheap decision, including the cache-state read | the route's charge for the verdict |
| minimal (counterfactual) | metadata and token inspection only | retained and reported beside it; not the verdict |

At the charged accounting the decision costs **3,092.595 µs** warm and
**3,210.768 µs** dropped. The state read is 0.29 to 0.31 µs per unit as this
record measures it, which is **170.52 µs** warm and **172.74 µs** dropped over
540 units.

### 2.2 The three-way distinction

The record must state these apart, in these words:

1. **Regression inputs:** `F`, `k`, `mean_id`. These enter the fitted arms and
   nothing else does. `S` is not used.
2. **Model-selection inputs:** the **cache state** (cold or resident, an
   in-process dictionary-membership test, measured at 0.29 to 0.31 µs) and the
   **page-cache profile** (warm or dropped). The profile is a **harness-supplied
   experimental assumption**: the pilot ran each profile on purpose.
3. **Unmeasured costs:** the **production acquisition of the page-cache
   profile**. No cost for learning whether the OS page cache is warm or dropped
   is measured anywhere in this record — not in the pilot, not in CDG-COST-002.

The sentence in `REPORT.md` §1 and `PROTOCOL-AMENDMENT-3.md` that the route
"reads `F`, `k`, `mean_id` and nothing else" is **withdrawn** as a statement
about the route. It is true of the regression only.

### 2.3 Superseded frozen text

* `PROTOCOL.md` §3.3 item 8 says the OS page-cache residency cannot be seen by a
  router. In this experiment the page-cache profile is not seen but **supplied**
  by the harness. The frozen sentence stands for production; §2.2 above says what
  this record actually assumes.
* `PROTOCOL.md` §4.4 says the models are fitted per profile and per cache state.
  This amendment makes explicit what that implies for the charge: a per-state
  model needs a state read, and the state read is charged.

The frozen files are not edited; their digests still verify.

## 3. What the run is expected to show, stated before it runs

From the committed numbers at `1739e9a` and the review's arithmetic:

| quantity | warm | dropped |
|---|---:|---:|
| decision cost, charged | 3,092.595 µs | 3,210.768 µs |
| route regret, charged | 4,075.265 µs | 4,002.180 µs |
| advantage over `always_partial`, charged | 2,877.506 µs | 3,573.435 µs |
| E2 absolute clause (advantage < cost) | **fires** | does not fire |
| **primary label** | **`NEGATIVE-BASELINE`** | the same (one profile suffices) |
| counterfactual label at the minimal charge | `CANDIDATE_FOR_INDEPENDENT_REVIEW` | the same |

Two counterfactuals the ruling asks to keep, both from the committed numbers:

* **If the state must come from the OS**, with no measured price, the E2
  absolute clause fires above **0.1166 µs per unit warm** and **0.6557 µs per
  unit dropped**.
* **With equal state pricing** — the route and the two-line flag rule both paying
  the state read — the two-line rule wins by **2,166.0 µs warm** and
  **1,554.1 µs dropped**, and the route's loss to the state-appropriate trivial
  choice is **cold +610.1 µs** and **resident +3,110.0 µs**.

The "2.0 times at one seventeenth" framing of revision 3 is withdrawn: it charged
the two-line rule for a state read the route did not pay for. At the charged
accounting the two-line rule is 2.1 times better at 1/18 of the decision cost.

## 4. What does not change

The seven comparators; the 540 cells; the 1,080 decision units; the
leave-one-class-out folds; charging rules A and B; stop conditions E1, E3, E4;
the E2 clauses; the label rule; the caps; and every measured number. No fit is
invented and nothing is re-measured: the run recomputes the labels and the
comparisons from `results/decision-cost.json` and CDG-COST-002's published cells.

## 5. Disposition

The consultant ruled: close the research line as a bounded negative, after this
final amendment and one targeted exact-head check that verifies the corrected
charges, the restored label, the assumption disclosures and unchanged evidence.
No full review and no new measurement are required. PR #182 stays draft. This
record does not clear a merge, and does not bypass PR #181's acceptance gate.
