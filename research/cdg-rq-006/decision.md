# Stage 0 decision — CDG-RQ-006

## Decision

**KILL.**

The BM25 rank-transition question reduces to two published models, and the only quantitative
statement is the trivial bound, attained.

- **Single-term queries.** `s_g(d) = w_g(t) B_t(d)` with `w_g(t) > 0` common to all documents,
  so IDF cancels exactly and the ranking depends only on the second factor, which depends on
  the generation only through `Λ_g`. Each pair has at most one critical average length
  `Λ* = -3(f1λ2 - f2λ1)/(f1-f2)`, so the pair reverses at most once and the reversed set in one
  step is a set of pairs with `Λ*` in an interval. That is kinetic sorting of keys with one
  crossing per pair.
- **Two-term queries.** `s_g(d1) - s_g(d2) = <w_g, V(Λ_g)>`, a linear functional of the IDF
  vector at fixed `Λ`. The exact reversal condition is the sign test, equivalently a
  double-wedge test in the plane. That is projection order under a rotating direction, i.e. an
  allowable sequence.
- **The bound.** `max I = C(N-1,2)` for one-term and two-term queries: the upper bound is
  counting, and the construction `len = 2f - 3N/4` makes all critical values equal (all `B`
  curves pass through one point), so one replacement that moves `Λ` across that point reverses
  every pair. The bound is the trivial one, and the attainability is the pencil degeneracy of a
  pseudoline arrangement.

## Why

Every kill condition applies:

1. **Standard parametric sorting.** Single-term is kinetic sorting (Basch–Guibas–Hershberger;
   Abam–de Berg's tight lower bounds). Two-term is projection order / allowable sequences
   (Goodman–Pollack).
2. **Historical BM25.** Berberich et al. 2007 establish time-dependent BM25 scoring over
   archive generations; U et al. 2010 establish durable top-k under replacement; the 2024
   time-travel paper states that statistic changes cause ranking changes.
3. **Conventional score-bound pruning.** WAND and MaxScore are the interval bound. The exact
   condition is strictly sharper, but only because the interval bound is a superset; the exact
   condition is the definition of comparing two scores.
4. **Existing CDG results.** `formal-contract.md` section 3 defines historical ranking as
   rebuild-equivalent FTS5 BM25 with deterministic tie-break; H19-E certifies ordering for a
   frozen scorer and corpus.
5. **No substantive theorem survives.** The tight bound is the trivial bound attained, and the
   necessary-and-sufficient characterization is the definition.

The assignment's requirement that a result exploit "correlated collection-statistic changes" is
met by no surviving result: the worst-case construction uses no IDF change at all, so the
coupling is not needed even for the extremal case.

## What was checked

1. Derived the exact pairwise difference and the pair form (Lemma 1), and checked the sign law
   against direct score computation: 7,952 nonzero comparisons, 0 mismatches.
2. Proved the single-term cancellation and the one-crossing structure (Lemmas 2–3).
3. Built the extremal family and verified all `C(N-1,2)` reversals for `N = 4, 20` and variants
   at `N = 3, 5, 6, 9, 100`.
4. Derived the two-term exact condition (Lemma 4) and checked it numerically: 0 mismatches in
   7,952 nonzero comparisons after correcting the per-term denominator.
5. Compared each statement against the named published results (T5 table).

The arithmetic checks were run in the shell as `python3 - <<PY` snippets. They are not the
frozen enumeration and no file from them is committed.

## What remains unresolved

- **U1.** A two-term instance in which both terms genuinely contribute to every document and
  all pairs reverse. Not constructed; it would not change the bound.
- **U2.** An incremental maintenance algorithm for the reversed set. The kinetic-sorting lower
  bound already limits any subquadratic maintenance guarantee; not a Stage 0 theorem.

Neither is the assignment's target, and neither is a substantive new lemma.

## What was not done

- No frozen experiment and no oracle. The assignment allows the experiment only if the
  literature and algebraic reduction gate survives. It does not survive. No `oracle.py`, tests,
  counterexamples or `results.json` are committed.
- No benchmark, no corpus, no production change, no workflow change.
- No weighting scheme, neural component, different alphabet or bigger corpus was added.
- CDG-RQ-003, RQ-004 and RQ-005 were not reopened.

## What would reopen this

A BM25-specific transition phenomenon that is not a crossing of a one-parameter key family and
not a projection-order change: for example, a document pair whose order reverses twice while
`Λ` moves monotonically. That would break Lemma 3 and would show a structure beyond parametric
sorting. No such pair exists under the frozen scoring, because Lemma 3 is proved from the score
form itself.

## Pins

- Repository: `Satwik-P28/cdg-evidence-retrieval`
- Branch: `research/cdg-rq-006-bm25-rank-transitions`
- Base: `main` at commit `09a41f540853eb07a70de58cde9aac5ebad146ff`, tree
  `c48153607ec187d01ed388c20f7e2255e3b0acd2`
- Stage 0 artifacts commit: `b740e7735e07a9b4a011cbb25721eafdf5f4bd6c`, tree
  `e831c25dc1bc86e08fad14c008da69b6028432da`
- Branch head: the commit that adds this line. Its hash and tree are recorded in the PR body,
  because a file cannot contain the hash of the commit that contains it.

## Closing statements

- **Branch:** `research/cdg-rq-006-bm25-rank-transitions`
- **Head and tree:** recorded below and in the PR body.
- **Stage 0 decision:** KILL.
- **New mathematical claim:** none survived. No novelty is claimed.
- **Named existing result it extends:** none. The nearest results are Abam and de Berg's tight
  kinetic-sorting bounds (which already give the tightness of the trivial total) and the
  allowable-sequence structure of projection order. No extension is claimed.
- **Cheapest step that would falsify the kill:** exhibit a document pair whose order reverses
  twice while `Λ` moves monotonically, or a two-term reversal that is not a sign change of a
  linear functional of `w` at fixed `Λ`. Both are finite hand checks with three documents.
