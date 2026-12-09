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

That is the kinetic-sorting model: `N` keys move as one parameter changes, every pair crosses
at most once, the sorted order changes only at crossings, and the number of order changes
between two parameter values is the number of pairs whose critical value lies between them.
This is a structural identification of the reversed sets. It is not a runtime statement.

**Named match.** Kinetic sorting (Basch, Guibas, Hershberger; Abam and de Berg, *Kinetic
Sorting and Kinetic Convex Hulls*, 2007). Abam and de Berg prove that the trivial total number
of crossings is tight, and their maintenance lower bounds hold in the kinetic-sorting model.
Those bounds are model-dependent: quadratically many pair reversals do not by themselves imply
quadratic time to produce a new sorted list for BM25, and no such time bound is claimed.

### 2.2 Two terms: projection order in the plane at fixed average length

From Lemma 4:

```
s_g(d1) - s_g(d2) = <w_g, V(Λ_g)>,     V_t = (k1+1)(f_{t1}C_2 - f_{t2}C_1)/((f_{t1}+C_1)(f_{t2}+C_2)).
```

**Fixed average length.** If the replacement keeps `Λ` (same length), then `V` is fixed and the
ranking is the order of the document points under the linear functional `<w, ·>`. A pair
reverses exactly when `V` lies in the double wedge between the two lines through the origin
perpendicular to `w_g` and to `w_{g+1}`. As `w` moves, the order changes by adjacent
transpositions, one per crossed pair. The boundary of the wedge is two lines, not one.

**Named match, fixed-length case only.** Allowable sequences and arrangements of lines through
the origin (Goodman and Pollack): the order type of a planar point set under a rotating
direction changes by adjacent transpositions, and every pair exchanges once per half turn.

**When `Λ` also changes.** The points `V` move with `Λ`, so the two endpoint vectors differ and
the condition is the two-endpoint sign test, not a projection-order change on a fixed point
set. No allowable-sequence reduction is claimed for that case.

## 3. Audit table

| # | Result applied | Exact statement | Implication for `I(g,g+1)` | Settles the target? |
|---|---|---|---|---|
| A1 | Berberich, Bedathur, Neumann, Weikum, SIGIR 2007 | time-travel text search over versioned collections, BM25 statistics per generation | the scoring setting is prior art | setting only |
| A2 | U, Mamoulis, Berberich, Bedathur, SIGMOD 2010 | durable top-k over a time interval; order may change when a document is replaced | rank changes under replacement are published | phenomenon published |
| A3 | arXiv:2411.04051 (2024) | statistic changes "cause different result rankings" | the causal chain is published | phenomenon published |
| A4 | WAND; MaxScore | safe pruned ranking from per-document score bounds | the interval bound is a safe superset, not exact | baseline for T4 |
| A5 | Abam, de Berg, Comput. Geom. 2007 | tight kinetic-sorting bounds; trivial total number of crossings is tight | single-term `I` is a kinetic-sorting crossing count (structure only, no runtime claim) | reduces T2 and T3 |
| A6 | Goodman, Pollack, allowable sequences | order type under rotating direction; adjacent transpositions; one exchange per pair | two-term `I` is a projection-order change count **only when the average length does not change** | reduces T4 in that case only |
| A7 | CDG formal-contract section 3 | historical ranking is rebuild-equivalent FTS5 BM25 with deterministic tie-break | the ranking object is already defined by CDG | setting |
| A8 | CDG H19-E rank certificate | a deterministic ranking certificate certifies ordering for a frozen scorer and corpus | ordering certification exists; a transition certificate is engineering | baseline |

## 4. What the reduction establishes

**(R1) The one-term answer is the kinetic-sorting answer.** Each pair has at most one critical
average length `Λ* = -3(f1λ2-f2λ1)/(f1-f2)`; the reversed set in one step is exactly the set of
pairs with `Λ*` in the interval; at most one reversal per pair; total at most `C(N-1,2)`.

**(R2) The trivial bound is attained for infinitely many `N`.** Theorem 5: for `N ≡ 0 (mod 4)`,
`N >= 8`, documents with `len = 2f - 3N/4` for `f = N+1..2N-1` have all critical values equal
to `9N/4`, all curves meet at one point, and one replacement of length `9N/4 + 1` that moves
`Λ` from `9N/4 - 9/4 + 1/N` to `9N/4 + 1/N` reverses all `C(N-1,2)` pairs. So
`max I = C(N-1,2)` along infinitely many `N`, the maximum is `Theta(N^2)`, and no uniform
`o(N^2)` bound exists under the contract. Exact attainability for every `N` is not
established. This is the pencil degeneracy of a pseudoline arrangement.

**(R3) The two-term answer is the planar projection-order answer only at fixed average length.**
The exact condition is always the two-endpoint sign test on a linear functional. When `Λ` does
not change, the points are fixed and the condition is a double-wedge test on the weight vector,
bounded by the two lines perpendicular to `w_g` and `w_{g+1}`. When `Λ` also changes, the points
move, and the projection-order picture does not apply. The exact test is strictly sharper than
the interval bound, but only because the interval bound is a superset; it is the definition of a
pair reversing.

**(R4) The coupling adds no lemma.** The only coupling is that both weights are IDF values of
the same generation and both document coefficients use the same `Λ`. For a fixed starting
collection, this restricts the possible document-frequency change vectors to at most nine,
because each of the two frequencies can fall, stay or rise. Those are not nine universal
projection directions: the weight pairs depend on the starting `df` values and on the IDF curve.
No bound, no characterization and no impossibility statement follows from that restriction that
is not already the projection-order statement at fixed average length. The worst-case
construction of Theorem 5 uses no IDF change at all, so the coupling is not even needed for the
extremal case.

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
without re-scoring all documents was not analysed. Incremental maintenance complexity was not
established and is outside this campaign's scope.

## 6. Verification limits

- The BM25 algebra (Lemmas 1–4, Theorem 5) was derived by hand. **No numerical verification is
  claimed.** The shell checks used during the pass were not committed, so their inputs cannot
  be inspected, and one of them used a replacement length different from the proof text. The
  proof therefore stands on the algebra alone.
- The Berberich 2007 and SIGMOD 2010 papers were read only through publisher abstracts and
  search excerpts. Their statements here are limited to that material.
- The Abam–de Berg result was read through its abstract and theorem statement. The reduction
  uses only "each pair swaps `O(1)` times; the trivial total number of crossings is tight",
  which is what the abstract states. Their maintenance bounds hold in their model; they are not
  used here to limit any BM25 algorithm.
- The FTS5 IDF clamp value `1e-6` was taken from the repository's declared FTS5 convention. If
  the clamp were a different **positive** constant the statements are unchanged; if it were
  exactly zero the cancellation lemma would fail for a clamped term. That case is excluded by
  the declared convention and recorded in `definitions.md`.

## 7. Kill-gate mapping

| kill condition | status |
|---|---|
| reduces to standard parametric sorting | **met** — single term is kinetic sorting (R1); two terms is projection order at fixed average length (R3) |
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
