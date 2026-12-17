# CDG-R001: closest prior work and the "already established" test

This file answers one question: **is the proposed result already established?**
It reads the committed record only. It does not re-run Phase 0.1.

## 1. What Phase 0.1 already measured

`research/rounds/round-156/report.md` and the C1 ablation answer the mechanism
question directly, by exhaustive enumeration of 15 layouts per instance rather
than by any bound:

| Instance set | Arm A heterogeneous headroom | Arm B matched-format headroom | Incremental co-access (arm B) | Co-access layouts selected |
| --- | ---: | ---: | ---: | ---: |
| synthetic, 1,000, factor 2.0 | 12.4375% | **10.0427%** | **0.0032 pp** (max 2.23 pp) | 2 / 1,000 |
| synthetic, 1,000, factor 1.25 | 10.5055% | 5.4125% | — | — |
| QASPER dev, 60 | 16.0100% | 16.0159% | 0.0115 pp (1 / 60) | 1 / 60 |
| HotpotQA dev, 60 | 0.0062% | 0.0300% | 0.0000 | 0 / 60 |

Arm C, the store-only reference, reports 3.8462% on the same synthetic
instances. The honest reading of the committed record is that **frame
granularity is worth about 10 pp under matched accounting and co-access
structure is worth about 0.003 pp**. The mechanism conclusion is already
negative and closed.

The quantity a bound would certify is therefore already measured, exactly, on
the same instances a certificate would have to talk about.

## 2. What the matched-format accounting changed, and why it bears on this question

C1 held the encoding fixed and charged every layout its `CDGLK1` serialised
length. That changed the *level* of headroom (12.44% → 10.04%) without changing
the mechanism result (0.0042 → 0.0032 pp). Two consequences matter here:

- A bound stated on arm A does not transfer to arm B, because `S(G)` differs by
  encoding. Any certificate has to name its accounting arm. This assignment
  fixes arm B.
- The budget cap is `beta * S_min` and `S_min` is arm-specific, so the feasible
  sets differ between arms. A bound over "feasible co-access layouts" is
  therefore also accounting-specific. That is a modelling dependency, not a
  physical fact, and it makes the certificate narrower than it first appears.

## 3. The relaxation inequality is textbook

The bound class in `derivation.md` is a max-plus substitution of a lower bound on
a weighted covering program. The standard tool is the LP relaxation of weighted
set cover: relaxing `x in {0,1}` to `x in [0,1]` gives a polynomial-time lower
bound on the integer optimum, and its integrality gap is bounded by the harmonic
number `H_n`, with worst case `Theta(log n)`. This is a standard teaching
result (for example Trevisan's CS261 lecture notes; the Dartmouth CS notes on LP
relaxations; Oberlin's `advalg` notes state the gap theorem explicitly). The LP
dual, the Lagrangian relaxation of a covering integer program, and the
"subgradient dual bound" are the same family of tools.

Nothing in that family is new, and nothing in it is specific to compression or
to co-access. What would be new is only the *instantiation*: a certificate for
one objective, one workload family and one accounting arm.

The derived certificate is also not a "result" in the sense of a theorem: the
identity in `derivation.md` §2 is a restatement of the definition of a minimum
over a finite union, and the bound is one relaxation inequality.

## 4. Direct evaluation is already the cheap path at this scale

Measured from the committed record and this assignment's own harness:

- the 15-layout evaluation of 1,000 synthetic instances took **175 s** in the
  committed run (that run also solves four baseline arms and the budget grid);
- the matched-format synthetic arms took **44 s + 67 s** for the same instances;
- the exhaustive solver is used whenever a query has at most 14 relevant
  candidates, which is the normal case here (6 documents × 12 paragraphs, about
  13 relevant candidates per query).

So the exact quantity costs seconds per hundred instances, and the entire
certificate's value proposition is "cheaper than an exact solve that is already
seconds long". This is the redundancy gate G4: the *technique* is established
and the *quantity* is already computed more directly than a bound would compute
it.

## 5. Prior evidence that cheap layout proxies mislead

R113 is the in-repo negative control for cheap stand-ins: source-only storage
and read proxies **reversed the actual ranking** of two layout policies once
query-access skew and SQLite page effects were included. R29 and R53 show that
compressed read bytes are not latency. Both constrain what a cheap certificate
could be trusted to say: a proxy that is tight on a modelled objective is still
not evidence about a deployed layout.

## 6. What is genuinely not established

- No committed artifact bounds the incremental co-access benefit; the only
  committed values are direct measurements.
- No committed artifact shows that a bound can be made tight enough to replace
  the exact solve.
- A general worst-case bound on the benefit of a finer frame partition, stated
  independently of a workload, is not in the repository and is not standard in
  this form.

But those gaps are about **tightness and cost**, not about a missing
mathematical tool. The assignment's three-part test (valid, nontrivial, cheap)
therefore has to be decided by measurement, which is what `results.csv` does.

## 7. Pooled figures (corrected after an independent audit)

An earlier revision of this file repeated a reviewer statement that **12.07%**
(synthetic arm B) and **18.23%** (QASPER) could not be located in committed
artifacts, and quarantined them. That was **wrong: it was a definition error,
not a missing artifact.** The committed summaries carry per-block means, so the
pooled value cannot be read from a summary field, but it is computable from
`experiments/joint-evidence/matched_format_rows.csv`:

- synthetic arm B: **12.072077%** (27,701,662.00 blind vs 24,357,496.00 joint,
  1,000 main rows);
- QASPER arm A (heterogeneous): **18.230999%**;
- QASPER arm B (matched): **18.272550%**.

So 18.23% is arm A only and must not be presented as matched-format QASPER; the
consistent matched-format pair is 12.0721% and 18.2726%. The verification record
is `research/validation/pooled-headroom.md` (correction branch
`docs/cdg-r001-figure-corrections`).

This assignment still does not use those figures: it computes its own aggregates
and never computes a pooled ratio-of-sums in `results.csv`. The primary
estimator remains mean-of-instance-ratios.

## 8. Verdict of this file

The proposed result is **already established in the sense that matters**: the
bound is a textbook relaxation instantiation, and the quantity it would certify
is already computed exactly and cheaply at the committed scale. Gate G4 fails on
the argument, before any measurement is considered. The measurement in
`results.csv` then decides whether a *tighter* certificate exists that would
overturn that judgement.
