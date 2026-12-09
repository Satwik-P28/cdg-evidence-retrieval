# CDG-R001 decision: REJECT (no-go on a cheap co-access bound)

**Decision: REJECT.** A valid, tight upper bound exists, but it is **not
cheaper than computing the quantity exactly**, and the bound class is a textbook
relaxation. The question fails its own three-part test (*valid*, *nontrivial*,
*cheap*) on the cost and prior-art gates.

This is a feasibility decision only. Phase 0.1 is **not** reopened, no dataset
was acquired, no production code was changed, and nothing is merged.

## 1. What was done

1. Read the committed Phase 0.1 record: `research/rounds/round-156/report.md`,
   the C1 matched-format ablation, `docs/consolidation/research-index.md`, and
   `docs/consolidation/maintenance-plan.md`.
2. Wrote the prior-art test (`prior-art.md`) and the pre-registered protocol
   (`protocol.md`).
3. Derived and **froze** three bounds (`derivation.md`): `B0` the headroom
   envelope, `B1` the storage/update floor, `B2` the LP-relaxation floor. The
   admitted certificate is `B* = min(B0, B2)`.
4. Recorded the freeze in `manifest.json` — hashes of `derivation.md`,
   `protocol.md`, `prior-art.md` and the harness — **before** evaluating any
   held-out instance.
5. Rebuilt the seeded synthetic instances from the committed generator and
   evaluated 500 development and 500 held-out instances at budget factors 2.0
   and 1.25 under matched-format (arm B) accounting, plus the 120 committed
   pilot rows read from `matched_format_rows.csv`.
6. Checked validity at two levels: per instance (`B >= I`) and per query
   (`LP <= exact`), 9,000 query-layout checks per split.
7. Measured cost in the same process against the exact 15-layout evaluation.

The harness reproduces the committed arm-B rows: the maximum absolute difference
in `J_ind`, `J_conv` and `J_joint` is **0.0** over all 1,000 synthetic instances
(2,000 rows). Machine and versions are in `manifest.json`.

## 2. What was measured

Mean-of-instance-ratios, matched-format arm B, `J_ind > 0`. `I` is the
incremental co-access benefit; `B0`, `B1`, `B2`, `B*` are bounds on it.

| Split | factor | rows | mean I | max I | mean B0 | mean B1 | mean B2 | mean B* | B* / I |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| development | 2.0 | 500 | 0 | 0 | 10.0632% | 10.8148% | 0 | 0 | — |
| development | 1.25 | 500 | 0 | 0 | 5.5784% | 0.0654% | 0 | 0 | — |
| **held-out** | **2.0** | **500** | **0.0064 pp** | **2.2301 pp** | **10.0222%** | **11.1114%** | **0.0064 pp** | **0.0064 pp** | **1.00** |
| **held-out** | **1.25** | **500** | **0** | **0** | **5.2465%** | **0.0572%** | **0** | **0** | — |
| QASPER dev (committed rows) | 2.0 | 60 | 0.0115 pp | 0.6876 pp | 16.0159% | n/a | n/a | 16.0159% | — |
| HotpotQA dev (committed rows) | 2.0 | 60 | 0 | 0 | 0.0300% | n/a | n/a | 0.0300% | — |

Held-out detail at factor 2.0: `I` is non-zero on **2 of 500** instances
(`redundant-00108-main`, `mixed-00148-main`) and two co-access layouts are
selected. `B0` is exactly 0 on 124 of 500 rows and `B*` is exactly 0 on 498 of
500.

**The bound is essentially exact.** `B2` equals `I` to all recorded digits on
the held-out split, including both non-zero instances (ratio 1.00). The
per-query scan explains why: on 9,000 query-layout checks the LP value equalled
the exact cost on the median query (worst integrality gap 1.657 on development,
1.657 on held-out, 0 violations). The relaxation is nearly integral at this
instance size.

## 3. Gates (pre-registered in `protocol.md` §5)

| Gate | Requirement | Result | Status |
| --- | --- | --- | --- |
| **G1 Validity** | no counterexample in either synthetic split | 0 violations in 2,000 instance-rows; 0 violations in 18,000 query-layout checks | **PASS** |
| **G2 Nontriviality** | `B* < B0` on >= 90% of held-out rows and median `B*/I <= 10` | `B* < B0` on **75.2%** of rows at 2.0 (**53.6%** at 1.25); median `B*/I = 1.00` | **FAIL (literal)** |
| **G3 Cost** | cheapest valid bound, enumeration included, <= 0.5x exact | **1.30x** exact on both splits | **FAIL** |
| **G4 Prior art** | not a textbook relaxation, or exact evaluation not already cheap | textbook LP relaxation of weighted set cover; exact evaluation is seconds | **FAIL** |

G2 failed only on its aggregate form: on every held-out row where `B0 > 0`, the
bound beats the envelope (100%), and where it does not, `B0` is already 0 and
there is nothing to improve. The literal rule as pre-registered is not met, and
it is reported as not met rather than reinterpreted.

**G3 is the decisive failure.** Held-out, same process, factor 2.0:

| Step | Time (500 instances) |
| --- | ---: |
| layout enumeration (zstd, 15 layouts) | 24.12 s |
| exact acquisition, all 15 layouts | 4.93 s |
| exact evaluation, enumeration included | 29.05 s |
| LP bound, enumeration included | 37.73 s |
| ratio bound / exact | **1.299x** |

The measured bound time **understates** the true cost: `B2` also needs
`J_conv` exactly, which is 12 of the 15 exact solves and is not included in the
37.73 s. Charging it adds roughly 80% of 4.93 s, so the honest ratio is about
**1.44x**. Either way the bound is more expensive than the value it bounds.

There is a structural reason, not a coding artefact. The certificate bounds only
the co-access side of a difference, but `J_conv` appears in both the bound and
the exact quantity. Only **3 of the 15** layouts are priced by the relaxation;
at most one fifth of the exact work could be saved, and the measured LP solves
cost about 14x an exhaustive solve on these small problems (9,000 LPs in 13.6 s
against 45,000 exact solves in 4.93 s). Cheaper is not achievable in this
direction at this scale.

## 4. Prior art (G4)

The relaxation inequality and the integrality gap are standard results for
weighted set cover, with a worst-case gap of order `log n` (see `prior-art.md`
§3). The derivation here is a max-plus substitution of that inequality over
three alternatives — an instantiation, not a new theorem. Combined with the fact
that the committed oracle already computes the exact quantity in seconds, the
proposed result is established in the sense that matters.

## 5. Negative and inconclusive findings retained

- **Negative (mechanism, unchanged):** co-access structure is worth
  **0.0032 pp** under matched accounting, selected on 2 of 1,000 instances. This
  assignment reproduces that on independent seeds (`2 of 500` held-out, max 2.23
  pp). Nothing here revives the mechanism.
- **Negative (certificate cost):** the tightest bound in this class costs more
  than the exact solve.
- **Negative (envelope):** `B0` alone is free only *after* the exact solve and
  is 3-to-4 orders of magnitude loose (10.02% against 0.0064 pp).
- **Inconclusive (pilots):** `B1`/`B2` cannot be evaluated on QASPER and
  HotpotQA without re-enumerating layouts, which would need the corpora. Per the
  no-acquisition rule, only `B0` is reported there. This is a stated gap, not a
  silent omission.
- **Inconclusive (scale):** the cost conclusion holds for 13-candidate queries
  at paper scale. It does not extend to workloads where the exact solve is
  expensive, which this assignment did not measure.

## 6. Pooled figures (corrected)

**12.07%** (synthetic arm B) and **18.23%** (QASPER) are reproducible from the
committed rows: 12.072077%, 18.230999% (QASPER arm A, heterogeneous) and
18.272550% (QASPER arm B, matched). The earlier "cannot be located" statement was
a definition error, not a missing artifact: no summary field carries a pooled
value, so it must be computed. See `research/validation/pooled-headroom.md`.

18.23% is arm A only and must not be read as matched-format QASPER. This
assignment still does **not use** these figures; it computes its own aggregates
and no pooled ratio-of-sums appears in `results.csv`. The primary estimator stays
mean-of-instance-ratios.

## 7. Research proposal (not implemented)

Only one follow-up would change this decision, and it is not proposed for
implementation now:

> A certificate could only pay if the exact solve became expensive relative to
> the bound — for example with candidate pools far above 13 per query, or with a
> dual bound that does not need `J_conv` evaluated exactly. Test that hypothesis
> only on held-out workloads where exact evaluation exceeds the bound by a
> measured margin, and pre-register the cost ratio.

Until then, the honest engineering conclusion is: **compute the quantity; do not
certify it.** The exact quantity is already the cheapest available path.

## 8. Reproduce

```bash
python3 -m venv .venv && .venv/bin/pip install "zstandard==0.25.0" "numpy==2.5.5" "scipy==1.18.1"
cd research/assignments/CDG-R001
../../../.venv/bin/python analysis/bound_check.py --split dev     --out results_dev.csv
../../../.venv/bin/python analysis/bound_check.py --split heldout --out results.csv --append
../../../.venv/bin/python analysis/bound_check.py --split pilot   --out results.csv --append
../../../.venv/bin/python analysis/bound_check.py --split heldout --out results.csv --summarize
../../../.venv/bin/python analysis/validity_scan.py --split dev
../../../.venv/bin/python analysis/validity_scan.py --split heldout
```

Compute used: under **0.1 CPU-hours** (well inside the 2 CPU-hour cap).
