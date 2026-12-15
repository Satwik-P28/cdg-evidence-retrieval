# Theorem attempts — CDG-RQ-006

The assignment lists five proof obligations. Each was attempted. This file records what was
tried and what came out. The proofs are in `proofs.md`; the reduction is in
`reduction-audit.md`.

## T1 — Exact pairwise score-difference expressions

**Task.** Derive exact pairwise score-difference expressions before and after the mutation.

**Attempted.** Expanded the frozen score for two documents, factored the common denominator, and
separated the document part from the collection part (Lemma 1).

The result is a single expression:

```
s_g(d1) - s_g(d2) = Σ_t w_g(t) (k1+1) (f_{t1}C_2 - f_{t2}C_1) / ((f_{t1}+C_1)(f_{t2}+C_2)),
```

with `C_i = c1 + c2 len_i/Λ_g` and the pair form
`G_t(Λ) = c1(f_{t1}-f_{t2}) + (c2/Λ)(f_{t1}λ2 - f_{t2}λ1)`, affine in `1/Λ`. The change across
the mutation is one line: `w` changes only if `df` changes, `Λ` changes by `(len(d+)-len(d*))/N`,
and the unchanged documents' `C_i` change only through `Λ`.

**Outcome.** Derived and exact. It is elementary algebra: no new lemma, and it is the standard
"term weight times document factor" split of BM25.

## T2 — Single-term reversals, IDF cancellation, length normalization

**Task.** Characterize single-term ranking reversals, including IDF cancellation and
length-normalization effects.

**Attempted.** Proved three statements (Lemmas 2 and 3):

1. **IDF cancels exactly.** For one term, `s_g(d) = w_g(t) B_t(d)` with the same positive
   weight for every document, so the order depends only on `B_t(d)` and the id tie-break. It
   does not depend on `df_t`, on `N`, or on the IDF value, as long as the value is positive.
2. **Only the average length matters.** `B_t(d)` depends on the generation only through
   `Λ_g`. So the mutation changes the one-term ranking only through the change in average
   length.
3. **One crossing per pair.** The pair form is affine in `1/Λ`, so each pair has at most one
   critical average length

```
Λ* = -3 (f_{t1}λ2 - f_{t2}λ1)/(f_{t1}-f_{t2}),      c2/c1 = 3.
```

A pair reverses in one step exactly when `Λ*` lies in the open interval between `Λ_g` and
`Λ_{g+1}`, with the id tie-break handling endpoint ties.

**Outcome.** Exact and clean, but it is the kinetic-sorting model: keys that depend on one
parameter, every pair crossing at most once. The three statements are special cases of
"sorted order changes only at pairwise crossings". No new lemma.

## T3 — Tight worst-case bound, or impossibility of a subquadratic bound

**Task.** Establish a tight bound on `I(g, g+1)`, or prove that a proposed subquadratic bound
is impossible.

**Attempted.** Upper bound `I <= C(N-1,2)` by counting. For the lower bound, a family where
every pair has the same critical average length: documents with `len = 2f - 3N/4` for
`f = N+1, ..., 2N-1` (Theorem 5). All their `B` curves pass through one point, so a single
replacement that moves `Λ` across that point reverses every pair.

**Outcome.** `max I = C(N-1,2)` for one-term queries, attained for every `N ≡ 0 (mod 4)` with
`N >= 8`. Two consequences:

- No **uniform** `o(N^2)` bound on `I` holds under the frozen contract, because the one-term
  query `a` is inside the contract. The maximum is `Theta(N^2)` along infinitely many `N`.
  Exact attainability for every `N` is not established.
- The bound is the **trivial** one. The assignment states that the trivial bound is not a
  contribution. Attainability is a pencil degeneracy of parametric sorting, and the tightness
  of the trivial total number of crossings is already stated by Abam and de Berg for kinetic
  sorting. That is a crossing-count statement, not a runtime statement. So this is a lemma,
  not a theorem.

The construction uses no IDF change at all, which also shows that the coupling of IDF changes
is not needed for the worst case.

## T4 — Coupled statistics versus independent score intervals

**Task.** Determine whether coupled statistic changes give a stronger transition
characterization than independent score intervals.

**Attempted.** Derived the exact two-term condition (Lemma 4): with
`V_t = (k1+1)(f_{t1}C_2 - f_{t2}C_1)/((f_{t1}+C_1)(f_{t2}+C_2))`, the pair is reversed exactly
when `<w_g, V(Λ_g)>` and `<w_{g+1}, V(Λ_{g+1})>` have opposite signs. At fixed `Λ` this is a
half-plane (double-wedge) test on the weight vector.

**Outcome.** When the average length does not change, the condition is a double-wedge test on
the weight vector and is exact, so it is strictly stronger than the interval bound, which gives
only a superset. When the average length also changes, the document coefficients move, and the
projection-order picture does not apply; the condition is the two-endpoint sign test and no
reduction is claimed. In both cases the "strength" is the definition of comparing two linear
functionals; it is not a new lemma. The coupling (both weights from the same `df` counts, both
document coefficients from the same `Λ`) restricts the possible document-frequency change
vectors to at most nine for a fixed starting collection; that is not nine universal projection
directions. The restriction yields no new bound and no subquadratic guarantee. The quantitative two-term bound is also the trivial one: with the query `a OR b` on
a collection where no document contains `b`, every `B_b` term is zero and the two-term scores
equal the one-term scores, so Theorem 5 applies. A two-term instance in which both terms
genuinely contribute and all pairs reverse was **not** constructed, and would not change the
bound.

## T5 — Comparison with published results and CDG's rank certification

**Task.** Compare every surviving theorem against published results and CDG's existing
rank-certification work.

| candidate | nearest published result | relation |
|---|---|---|
| one-term exact reversals (Lemmas 2–3) | kinetic sorting, one crossing per pair (Basch–Guibas–Hershberger; Abam–de Berg) | instance; no new lemma |
| `max I = C(N-1,2)` (Theorem 5) | Abam–de Berg tight lower bounds for kinetic sorting; pencil as extremal instance | instance; trivial bound attained |
| two-term exact condition (Lemma 4) | allowable sequences / arrangement of lines through the origin; projection order under a rotating direction | instance, and only at fixed average length |
| historical BM25 scoring | Berberich et al. 2007; U et al. 2010; 2024 time-travel reproducibility | setting is prior art |
| interval bound as a safe pruning device | WAND, MaxScore | baseline; the exact test only removes the superset |
| ordering certificate for a frozen scorer | CDG formal-contract section 3; H19-E rank certificate | CDG already certifies a frozen ordering |

**Outcome.** No candidate is distinct from a known result. The only exact statements are
instances of standard parametric sorting and, at fixed average length, planar projection order;
the only quantitative statement is the trivial bound attained.

## Why the attempt stopped

The kill gate names "reduces to standard parametric sorting, historical BM25, conventional
score-bound pruning or existing CDG results". All four apply. Continuing would mean either
building the two-term full-reversal instance (a variant of the same pencil construction, not a
new theorem) or an incremental algorithm. Incremental maintenance complexity was not established
and is outside this campaign's scope. Neither is authorised as a substitute, and neither would
clear the acceptance gate.

## What was not done

- No frozen enumeration and no oracle. The assignment allows the experiment only if the
  literature and algebraic reduction gate survives. It does not survive.
- No benchmark, no corpus, no production change.
- No weighting scheme, neural component, larger alphabet or bigger corpus was added to answer
  the kill.
