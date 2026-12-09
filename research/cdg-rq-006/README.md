# CDG-RQ-006 — BM25 rank transitions across archive generations

**Stage 0 (theorem and prior-art reduction gate). Decision: KILL.**

## The question

Take two adjacent archive generations that differ by one document replacement. Unchanged
documents keep their lengths and term frequencies, but the shared collection statistics change:
the IDF values may move, and the average length `Λ` changes. Let `I(g, g+1)` be the number of
pairs of unchanged documents whose relative order changes between the two generations. Can `I`
be arbitrarily large, and can the reversals be characterised more tightly than independent
score intervals permit?

## The finding

The question has two published models and one trivial bound.

- **Single-term queries reduce to kinetic sorting.** `s_g(d) = w_g(t) B_t(d)` with `w_g(t) > 0`
  common to all documents, so IDF cancels exactly. `B_t(d)` depends on the generation only
  through `Λ_g`. Each pair has at most one critical average length
  `Λ* = -3(f1λ2 - f2λ1)/(f1-f2)`, so a pair reverses at most once. That is a family of keys
  moving with one parameter, every pair crossing at most once.
- **Two-term queries reduce to projection order when the average length is fixed.** The pair
  difference is `<w_g, V(Λ_g)>`, a linear functional of the IDF vector. At fixed `Λ` a pair
  reverses exactly when `V` lies in the double wedge between the two lines through the origin
  perpendicular to `w_g` and `w_{g+1}`; that is an allowable sequence. When `Λ` also changes,
  the points move, and no projection-order reduction is claimed.
- **The worst case is the trivial bound.** `max I = C(N-1,2)`, attained for every
  `N ≡ 0 (mod 4)` with `N >= 8` by documents with `len = 2f - 3N/4`: all `B` curves pass
  through one point, so one replacement of length `9N/4 + 1` that moves `Λ` across that point
  reverses every pair. The maximum is `Theta(N^2)` along infinitely many `N`; no uniform
  `o(N^2)` bound exists, and exact attainability for every `N` is not established.

So the answer to the first half of the question is "yes, almost all pairs", and the answer to
the second half is "yes, but the exact condition is the definition of a crossing". Nothing
survives the kill gate.

## Files

| file | contents |
|---|---|
| `README.md` | this index |
| `protocol.json` | frozen Stage 0 protocol, sources, decision |
| `definitions.md` | generations, frozen score, tie-break, `I(g,g+1)`, interval bound |
| `prior-art.md` | applied results with exact statements |
| `reduction-audit.md` | **the central artifact**: the two reductions, the audit table, the limits |
| `theorem-attempts.md` | T1–T5, what was attempted and what came out |
| `proofs.md` | Lemmas 1–4, Theorem 5, remarks |
| `decision.md` | the KILL decision, kill-gate mapping, pins, closing statements |

There is **no** oracle and no `results.json`. The assignment allows the frozen experiment only
if the literature and algebraic reduction gate survives. It does not survive.

## What is not claimed

- No new bound. The tight bound is the trivial one, attained.
- No new characterization. The exact condition is the sign of a linear functional.
- No exploitation of correlated statistic changes. The worst-case construction uses no IDF
  change at all.
- No benchmark, no corpus, no production change.

## What remains open

A two-term instance where both terms genuinely contribute and all pairs reverse (U1), and an
incremental maintenance algorithm (U2). Neither changes the bound; see
`reduction-audit.md` section 5.

## Base

`main` at `09a41f540853eb07a70de58cde9aac5ebad146ff`, tree
`c48153607ec187d01ed388c20f7e2255e3b0acd2`.
