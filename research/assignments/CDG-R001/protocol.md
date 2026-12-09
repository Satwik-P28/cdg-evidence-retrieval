# CDG-R001 protocol (pre-registered)

**Assignment:** independent review question CDG-R001, *co-access optimization
limits*. **Owner:** this assignment only. Phase 0.1, Phase 0.2A, the integrated
archive programme and Q-EPIC are closed and are **not** reopened, re-run or
edited here.

## 1. Question

Can a **nontrivial, computationally cheap** upper bound certify the maximum
incremental benefit of co-access-aware compressed layouts over optimised
conventional frame layouts?

Three words carry the test:

- **valid** — the bound is never below the measured quantity;
- **nontrivial** — the bound is tighter than the free envelope that already
  exists in the committed artifacts, and tight enough to support a decision;
- **cheap** — the bound costs materially less than computing the quantity
  exactly.

## 2. Authorization and scope

| Item | Decision |
| --- | --- |
| Phase 0.1 reopening | **Not authorized.** Artifacts under `experiments/joint-evidence/` are read-only here and are not re-run, regenerated or edited. |
| New computation | Permitted: this assignment re-derives seeded synthetic instances from the committed generator and imports the committed modules read-only. |
| Datasets | **None acquired.** The QASPER and HotpotQA pilot rows are taken from the committed `matched_format_rows.csv`; no corpus is downloaded. |
| Production code | **Unmodified.** `cdg/`, `experiments/` and `scripts/` are untouched. |
| Historical evidence | **Not rewritten.** Pre-correction artifacts, reviewed heads and audit records are untouched. |
| Maintenance PRs, Q-EPIC | **Not touched.** |
| Compute cap | **2 CPU-hours.** Actual use is recorded in `manifest.json`. |

Because reopening is not authorized, the output is a **feasibility decision plus
a research proposal**, not a new experimental programme.

## 3. Bound definitions (frozen; see `derivation.md`)

- `B0 = H`, the committed headroom. Envelope bound from `J_conv <= J_ind`.
- `B1 = max(0, max_{g in co-access and feasible} (J_conv - lambda_s S(g) - lambda_u U(g)) / J_ind)`.
- `B2 = max(0, max_{g in co-access and feasible} (J_conv - lambda_s S(g) - lambda_u U(g) - sum_q LP(g,q)) / J_ind)`.
- Primary certificate reported: `B* = min(B0, B2)`.

Accounting: **matched format (arm B)** only, every layout charged its `CDGLK1`
serialised length. Budget factors: **2.0 (primary)** and **1.25 (secondary)**,
relative caps.

## 4. Data split, fixed before evaluation

| Split | Content | Use |
| --- | --- | --- |
| **Development** | synthetic seeds 0–99 in each of the 5 families (500 instances) | check that the harness reproduces the committed arm-B rows; measure the LP gap; no selection of the bound's form after seeing these numbers |
| **Held-out** | synthetic seeds 100–199 in each family (500 instances) | validity, tightness and cost |
| **Held-out (pilot)** | committed QASPER 60 articles and HotpotQA 60 questions, `matched_format_rows.csv` only | B0 only, because `S`/`U` of co-access layouts are not in the artifact |

The family presets, seeds, workload generator, layout definitions, weights and
budget grid are the committed ones and are not modified.

**Disclosure.** The derivation was written after reading the published
*aggregate* Phase 0.1 figures (arm B mean `10.0427%` headroom, `0.0032 pp`
incremental co-access, 2/1,000 instances). No per-instance held-out value was
inspected before the definitions in `derivation.md` were frozen. That the
mechanism is small was already public, so this assignment cannot be a blind test
of *whether* co-access helps; it tests only whether a cheap certificate exists.

## 5. Gates, fixed before the held-out run

A gate is **passed** only on the stated evidence.

| Gate | Pass condition | Fail consequence |
| --- | --- | --- |
| **G1 Validity** | No instance in either synthetic split with `B2 < I - 1e-12`, `B1 < I - 1e-12`, or `LP > C + 1e-9` | derivation rejected (hard) |
| **G2 Nontriviality** | `B* < B0` on **at least 90%** of held-out instances, and median `B*/I <= 10` | question rejected as not nontrivial |
| **G3 Cost** | total wall time of the cheapest valid bound (enumeration included) `<= 0.5x` the exact evaluation over all 15 layouts, measured in the same process | question rejected as not cheap |
| **G4 Prior art** | the certificate is not a textbook instantiation of an established relaxation bound, or, if it is, exact evaluation is *not* already cheap at the committed scale | question rejected as already established |

`G4` is a judgement gate with a written argument in `prior-art.md`; it cannot be
passed by measurement alone. `G2` and `G3` are measured. Any single failed gate
makes the decision **REJECT**. All gates pass makes it **RESUME**.

## 6. Estimator rules

- Headroom and the incremental benefit are **mean-of-instance-ratios**, matching
  the committed estimator. Any aggregate in this assignment names that
  estimator.
- **No pooled ratio-of-sums is computed anywhere in this assignment.** The two
  pooled figures quoted in issue #151 are reproducible from the committed rows
  (`12.072077%` synthetic arm B; `18.230999%` QASPER arm A; `18.272550%` QASPER
  arm B), as recorded in `research/validation/pooled-headroom.md`. An earlier
  revision of this protocol called them unlocatable; that was a definition
  error, since no summary field carries a pooled value. They are still not used
  here, because this assignment reports its own aggregates and never computes a
  pooled ratio-of-sums.

## 7. Stop rule

Stop after the feasibility decision. Do not build the certificate, do not
re-open Phase 0.1, do not propose a new benchmark campaign. If the decision is
REJECT, the negative result is preserved with the measured numbers that support
it.

## 8. Artifacts

`prior-art.md`, `protocol.md`, `derivation.md`, `results.csv`, `manifest.json`,
`decision.md`, plus the read-only harness `analysis/bound_check.py`.
