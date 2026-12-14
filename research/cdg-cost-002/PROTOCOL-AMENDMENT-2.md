# CDG-COST-002 — protocol amendment 2, after review rv181

Status: **amendment, written after the measured run.** `PROTOCOL.md` is not
edited and stays frozen at sha256
`34c2a60f95903b5b6f6b2eb07e50308386256bf478f216866bd015aa98081e8a`, commit
`a596b8d`. `PROTOCOL-AMENDMENT-1.md` is not edited either and stays at sha256
`f15ca35da02644afe7b876a5cdca1b65cfb13e722e685eb058ea4686c497db5b`, commit
`85136c5`.

This amendment supersedes **§8 (the cost equation) of `PROTOCOL.md` only**. It
was written after the measured run, so unlike amendment 1 it is **not
pre-registration**: it is a correction to a rule that the evidence showed to be
wrong, and it is disclosed as such. It was corrected once more after the
reproduction review rv182: `β` now has one definition, and the side-car entry
bytes are charged to `v_S` in words as well as in the equation.

## 1. Why a correction after the run

The independent review of head `d7392d8` (rv181) returned CHANGES REQUIRED on
three blocking findings. Two of them are in the frozen §8 equation:

* **R-B2, double counting.** §8 wrote `C_full = o_f + F·(c_r + c_df)`, but `o_f`
  is defined as the *measured median of the full arm*, and that median already
  contains the frame read and the full decode. The two costs were counted twice.
  The analysis code already used the other expression, so the equation and the
  code disagreed.
* **R-B3, wrong unit.** §8 defined `d_R` in µs per byte and then added it to
  per-block costs without multiplying by the region size `R̄`.

The third finding, **R-B1**, is not a protocol defect at all: §6.2 of the frozen
protocol specifies 6 levels × 3 documents × 5 classes per (round, profile), which
is 90 cells per file and 540 cells over the six files. The record's earlier
figure of 324 was an arithmetic error in the record, not a rule in the protocol.

No measurement rule changes here: not the corpus, the levels, the profiles, the
pairs, the order, the seeds, the equivalence gate, the control set, the decision
rule's thresholds, or the caps. **No measurement is added or repeated.** The
correction is algebra over the six committed result files, the committed
`setup.json` and the committed `public-equivalence.json`.

## 2. The corrected §8

For one query naming `k` distinct token ids on one frame of `F` bytes, all times
in microseconds:

```
C_full    = o_f                                                              (1)
C_partial = o_p + κ·k + v_S + q + χ·D + A/ρ                                  (2)
β         = χ·R̄                          (FITTED)        µs per block
β̂         = R̄·(c_r + d_R) + v_R          (measured)      µs per block
χ̂         = β̂/R̄ = c_r + d_R + v_R/R̄      (measured)      µs per byte
```

**One term, one place.** `o_f` is the full path's cost: the measured median of
the full arm, which already contains `F·(c_r + c_df)`. The measured per-byte
composition `F·(c_r + c_df)` is reported as a decomposition of `o_f` and is
never added to it; timed as separate calls it comes to 1.01–1.24× the median it
decomposes, because each part pays its own call overhead. Likewise the side-car
read `S·c_r` and the side-car entry reads are inside the measured index call
`v_S`, and the frame-header read `F_h·c_r` is inside the counted byte term `D`
(which holds frame ranges only), so none is added separately. In particular the
entry bytes are charged once, to `v_S`, and are not part of the regressor `D`.

**`β` has one definition.** `β = χ·R̄` is the fitted per-block term, and equation
(5) uses it. `β̂ = R̄·(c_r + d_R) + v_R` is the measured composition of the same
quantity: a check on the fit, not a second `β`. Equation (5) therefore mixes a
fitted block term with the measured `c_r + c_df`, and the record says so where it
gives the floor (`REPORT.md` §3, §7.3).

**Measured or counted, each as its own timed call or count:** `F`, `S`, `A`
(with `A_build` / `A_write`), `o_f`, `v_S`, `q`, `c_r`, `c_df`, `d_R`, `v_R`,
`R̄`, `e`, `D`, `k`. **Fitted** by ordinary least squares over the 54 cells of one
class and profile, with `k` and `D` as regressors: `o_p`, `κ`, `χ`, and so
`β = χ·R̄`. The fit target is `t_partial − v_S − q`, so the two measured per-query
terms are stated once and subtracted once. **A parameter, not a measurement:**
`ρ`.

Crossover in blocks and in byte selectivity:

```
e*(ρ, k) = (o_f − o_p − κ·k − v_S − q − A/ρ) / (χ·R̄)                  (3)
θ*(ρ, k) = e*·R̄ / F                                                    (4)
```

Frame-size floor, from the measured per-byte composition of the full path:

```
F_min(ρ, k) = (o_p + κ·k + v_S + q + A/ρ + β) / (c_r + c_df)           (5)
```

`F_min` is in bytes because its numerator is µs and `c_r + c_df` is µs/B. It is
a prediction of the fitted model at this representation's own measured
coefficients. It is **not** a lower bound on another index layout: another layout
has another `o_p`, `κ` and `β`.

## 3. What this amendment does not change

* The cell count is a recount, not a new design: **540** cells, 90 per file, 54
  per class and profile, 540 of 540 equivalent.
* The controls, their bands, the resolution floor (0.0032) and the recorded pass
  are unchanged.
* Every measured table in `REPORT.md` is unchanged: the paired ratios of §6.2,
  the loss region of §6.3, the residency term of §6.4, the equivalence gate of
  §6.5, the resources of §6.6, the measured crossing of §7.1 and the reuse
  break-evens of §7.2. The measured crossing does not use the model at all.
* The decision rule of §9 is unchanged, and the decision stays **REVISE**.

## 4. What changes in the record

Only modelled numbers move: `o_p` (now net of `v_S` and `q`), the new `β`, the
`χ`-against-`χ̂` comparison, `θ*(ρ, k)`, `F_min(ρ, k)` and the fit statistics in
`REPORT.md` §3, §7.3, §8.1 and §11. `results/cost-model.json` is regenerated by
`cost_model.py` from the committed files; no other result file is touched.

This amendment and the record correction are a response to a review, not a merge
clearance. The record stays unaccepted, PR #181 stays draft, and the record is
not closed.
