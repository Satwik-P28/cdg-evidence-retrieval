# CDG-RQ-005 — Retention-constrained attractor repair under one substitution

**Stage 0 (theorem and prior-art reduction gate). Decision: KILL.**

## The question

Fix a string `T`, a minimum attractor `Γ` of `T`, and a single-character substitution giving
`T'`. To keep `Γ` valid for `T'` it must be repaired by adding positions. Let `r(T, T', Γ)` be
the minimum number of positions added, and let `R(n)` be the worst case over binary strings of
length `n`, all substitutions, and all minimum attractors. The target was

```
R(n) = Θ(√n).
```

## The finding

The target is true and already implied by published results.

- **Upper bound.** Lemma 2 of Fujie, Shibata, Nakashima and Inenaga, arXiv:2506.22778 (2025),
  starts from an arbitrary attractor `Γ` of `T` and constructs `Γ' = Γ ∪ A ∪ {i}` with
  `|A| = O(√n)`. The construction preserves `Γ`, so it is a repair, not just a fresh attractor.
  Explicitly, `r(T, T', Γ) <= ⌊√n⌋ + ⌈√n⌉ + 2`.
- **Lower bound, in the 2023 alphabet regime only.** Theorem 3.1 of the same paper (Akagi,
  Funakoshi, Inenaga, Inf. Comput. 291, 2023) gives `AS_sub(γ, n) = Ω(√n)`. With the counting
  bound `r >= γ(T') - γ(T)`, this gives `R_A(n) = Ω(√n)` — over the alphabet of that
  construction, which uses one distinct separator character per term and is not binary.

So the binary upper bound `R(n) = O(√n)` is a corollary. The binary statement
`R(n) = Θ(√n)` is **not** fully settled by the cited literature: the lower bound is not
established for binary strings. The assignment's first kill condition is met: the existing
sensitivity proof preserves the original witness set and gives the (upper) bound.

## Files

| file | contents |
|---|---|
| `README.md` | this index |
| `protocol.json` | frozen Stage 0 protocol, sources, decision |
| `definitions.md` | attractor, `γ`, repair `r`, target `R(n)`, elementary bounds |
| `prior-art.md` | the applied results with exact statements |
| `reduction-audit.md` | **the central artifact**: what was applied, what it implies, what is unresolved |
| `theorem-attempts.md` | T1–T4, what was attempted and what came out |
| `proofs.md` | Theorem A (upper bound), Theorem B (lower bound), Corollary C |
| `decision.md` | the KILL decision, kill-gate mapping, pins, closing statements |

There is **no** `tiny-oracle/`. The assignment allows it only if the literature gate survives.
It does not survive.

## What is not claimed

- No new theorem. The two proofs are corollaries of published results.
- No separation family. T3 was attempted and not constructed, and it is moot.
- No algorithm. The repair problem is minimum hitting set with preselected elements.
- No benchmark, no corpus, no production change.

## What remains open

Two items. First, the binary lower bound is not established by the cited literature, because the
2023 construction is not binary (U0). Second, a parameterized refinement `r <= f(γ(T), n)`
better than both `γ(T) + O(√n)` and `2√n + 3` is not settled (U2); it is not the assignment's
target and was not attempted to proof. See `reduction-audit.md` section 5.

## Base

`main` at `1e2f829ebe1905972258d2da5fcac18565fe992c`, tree
`aa02cc53d1a3c3f5abc5ad3b91c022bbb0c8d094`.
