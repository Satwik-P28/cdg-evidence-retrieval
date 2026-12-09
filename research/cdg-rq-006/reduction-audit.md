# Reduction audit — CDG-RQ-006

This is the central artifact. It records exactly which existing results were applied, what they
imply for `I(g, g+1)`, and which mathematical statement remains unresolved.

## 1. Purpose and method

The assignment asks whether BM25 statistic changes can produce arbitrarily many rank reversals
among unchanged documents, and whether the reversals can be characterised more tightly than
independent score bounds allow. It says to kill Stage 0 if the answer reduces to standard
parametric sorting, historical BM25, score-bound pruning or existing CDG results.

Method: reduce the frozen BM25 score to a one-parameter family (single term) and to a planar
linear functional (two terms), then match each reduction against a named published model. The
two reductions are three lines of algebra each; the rest of the audit is the match and the
limits.

## 2. The two reductions

### 2.1 Single term: a one-parameter kinetic sorting problem

From Lemma 2 and Lemma 3 of `proofs.md`:

```
s_g(d) = w_g(t) * B_t(d),     B_t(d) = (k1+1) f_td / (f_td + c1 + c2 len_d / Λ_g),
```

`w_g(t) > 0` is a common factor, so the ranking of unchanged documents is exactly the ranking
of the keys `B_t(d)`, each of which depends on the generation only through `Λ_g`. For a pair,

```
B_t(d1) < B_t(d2)  ⟺  G(Λ) < 0,    G(Λ) = c1(f1-f2) + (c2/Λ)(f1 λ2 - f2 λ1),
```

and `G` is affine in `1/Λ` with at most one positive root
`Λ* = -3 (f1λ2 - f2λ1)/(f1-f2)`.

That is exactly the kinetic-sorting model: `N` keys move as one parameter changes, every pair
crosses at most once, the sorted order changes only at crossings, and the number of order
changes between two parameter values is the number of pairs whose critical value lies between
them.

**Named match.** Kinetic sorting (Basch, Guibas, Hershberger; Abam and de Berg, *Kinetic
Sorting and Kinetic Convex Hulls*, 2007). Abam and de Berg prove tight lower bounds: with a
subquadratic maintenance cost one cannot obtain any significant speed-up on generating the
sorted list, even for linear motions, and their Theorem 6 is the matching upper bound when each
pair swaps `O(1)` times.

### 2.2 Two terms: projection order in the plane

From Lemma 4:

```
s_g(d1) - s_g(d2) = <w_g, V(Λ_g)>,     V_t = (k1+1)(f_{t1}C_2 - f_{t2}C_1)/((f_{t1}+C_1)(f_{t2}+C_2)).
```

At a fixed `Λ`, the ranking is the order of the document points under the linear functional
`<w, ·>`, and a pair reverses exactly when `w_g` and `w_{g+1}` lie on opposite sides of the
line through the origin perpendicular to `V`. As `w` moves, the order changes by adjacent
transpositions, one per crossed pair.

**Named match.** Allowable sequences and arrangements of lines through the origin (Goodman and
Pollack): the order type of a planar point set under a rotating direction changes by adjacent
transpositions, and every pair exchanges once per half turn. Sorting points by a linear
functional is the same object.

## 3. Audit table

| # | Result applied | Exact statement | Implication for `I(g,g+1)` | Settles the target? |
|---|---|---|---|---|
| A1 | Berberich, Bedathur, Neumann, Weikum, SIGIR 2007 | time-travel text search over versioned collections, BM25 statistics per generation | the scoring setting is prior art | setting only |
| A2 | U, Mamoulis, Berberich, Bedathur, SIGMOD 2010 | durable top-k over a time interval; order may change when a document is replaced | rank changes under replacement are published | phenomenon published |
| A3 | arXiv:2411.04051 (2024) | statistic changes "cause different result rankings" | the causal chain is published | phenomenon published |
| A4 | WAND; MaxScore | safe pruned ranking from per-document score bounds | the interval bound is a safe superset, not exact | baseline for T4 |
| A5 | Abam, de Berg, Comput. Geom. 2007 | tight kinetic-sorting lower bounds; trivial total is tight; subquadratic maintenance cannot help | single-term `I` is a kinetic-sorting change count | reduces T2 and T3 |
| A6 | Goodman, Pollack, allowable sequences | order type under rotating direction; adjacent transpositions; one exchange per pair | two-term `I` is a projection-order change count | reduces T4 |
| A7 | CDG formal-contract section 3 | historical ranking is rebuild-equivalent FTS5 BM25 with deterministic tie-break | the ranking object is already defined by CDG | setting |
| A8 | CDG H19-E rank certificate | a deterministic ranking certificate certifies ordering for a frozen scorer and corpus | ordering certification exists; a transition certificate is engineering | baseline |

## 4. What the reduction establishes

**(R1) The one-term answer is the kinetic-sorting answer.** Each pair has at most one critical
average length `Λ* = -3(f1λ2-f2λ1)/(f1-f2)`; the reversed set in one step is exactly the set of
pairs with `Λ*` in the interval; at most one reversal per pair; total at most `C(N-1,2)`.

**(R2) The trivial bound is attained.** Theorem 5: documents with `len = 2f - 3N/4` for
`f = N+1..2N-1` have all critical values equal to `3N/4 * 3 = 9N/4`, all curves meet at one
point, and one replacement that moves `Λ` across that point reverses all `C(N-1,2)` pairs. So
`max I = C(N-1,2)` and no `o(N^2)` bound exists under the contract. This is the pencil
degeneracy of a pseudoline arrangement; Abam and de Berg already prove the trivial total is
tight in the same model.

**(R3) The two-term answer is the planar projection-order answer.** The exact condition is a
sign test on a linear functional; at fixed `Λ` it is a double-wedge test on the weight vector.
It is strictly sharper than the interval bound, but only because the interval bound is a
superset; the exact test is the definition of a pair reversing.

**(R4) The coupling adds no lemma.** The only coupling is that both weights are IDF values of
the same generation and both document coefficients use the same `Λ`. This restricts the
possible weight pairs to at most nine direction classes per mutation. No bound, no
characterization and no impossibility statement follows from that restriction that is not
already the planar projection-order statement. The worst-case construction of Theorem 5 uses no
IDF change at all, so the coupling is not even needed for the extremal case.

## 5. What remains unresolved

Two items. Neither is the assignment's target, and neither is a substantive new lemma.

**(U1) A two-term instance with both terms contributing.** Theorem 5 attains the trivial bound
for one-term queries, and the same construction is also a two-term instance: put the query
`a OR b` on a collection where no document contains `b`; then `B_b(d) = 0` for every document
and the two-term scores equal the one-term scores. So the quantitative two-term bound is also
`C(N-1,2)` and is settled. What was **not** constructed is a two-term instance in which both
terms genuinely contribute to every document and all pairs still reverse. That variant would
not change the bound.

**(U2) An incremental maintenance algorithm.** Computing the reversed set after a mutation
without re-scoring all documents is an engineering question. The kinetic-sorting lower bound
(A5) already shows that a subquadratic maintenance cost cannot give a significant speed-up in
the general model, so no theoretical result is expected from this direction either.

## 6. Verification limits

- The BM25 algebra (Lemmas 1–4, Theorem 5) was verified by hand and by an arithmetic check in
  the shell: 0 sign mismatches over 7,952 nonzero single- and two-term pair comparisons, a
  single critical value `9N/4` for the construction, and all `C(N-1,2)` reversals for
  `N = 4, 20` and variants at `N = 3, 5, 6, 9, 100`. That check is not the frozen enumeration
  and no file from it is committed.
- The Berberich 2007 and SIGMOD 2010 papers were read only through publisher abstracts and
  search excerpts. Their statements here are limited to that material.
- The Abam–de Berg result was read through its abstract and theorem statement. The reduction
  uses only "each pair swaps `O(1)` times; the trivial total is tight; subquadratic maintenance
  cannot help", which is what the abstract states.
- The FTS5 IDF clamp value `1e-6` was taken from the repository's declared FTS5 convention. If
  the clamp were a different **positive** constant the statements are unchanged; if it were
  exactly zero the cancellation lemma would fail for a clamped term. That case is excluded by
  the declared convention and recorded in `definitions.md`.

## 7. Kill-gate mapping

| kill condition | status |
|---|---|
| reduces to standard parametric sorting | **met** — single term is kinetic sorting (R1); two terms is projection order (R3) |
| reduces to historical BM25 | **met** — A1, A2, A3 |
| reduces to conventional score-bound pruning | **met** — A4; the exact test only removes the superset |
| reduces to existing CDG results | **met** — A7, A8 |
| no substantive theorem survives | **met** — the tight bound is the trivial one attained; the characterization is the definition |
| only evidence is finite ranking counterexamples | not applicable; no enumeration was run |

## 8. What was not done, and why

- **No oracle and no enumeration.** The assignment allows the frozen experiment only if the
  literature and algebraic reduction gate survives. It does not survive. No `oracle.py`,
  tests, counterexamples or `results.json` are committed.
- **No benchmark, corpus or production change.** Out of scope.
- **No reopening of CDG-RQ-003, RQ-004 or RQ-005.**
- **No weighting scheme, neural component, larger alphabet or larger corpus** was added to
  answer the kill.
