# Theorem attempts — CDG-RQ-005

The assignment lists four deliverables. Each was attempted. This file records what was tried
and what came out. The proofs are in `proofs.md`; the audit is in `reduction-audit.md`.

## T1 — Prior-art implication theorem

**Task.** Determine the strongest bound on constrained repair that follows from existing
additive and multiplicative string-attractor sensitivity results, with the real derivation.

**Attempted.** Two routes.

*Route 1, multiplicative.* The assignment's premise is `γ(T') <= γ(T)(1+o(1))`. Taken at face
value this gives `γ(T') - γ(T) = o(γ(T))`, which through the counting bound gives only
`r >= -o(γ(T))`, i.e. nothing. Through the union bound it gives `r <= γ(T') = γ(T)(1+o(1))`,
which is not `O(√n)` when `γ` is large. So the multiplicative route does not reach the target.
It is also not the strongest published statement: the published multiplicative bounds for `γ`
are non-trivial constants, and the additive results are sharper for this purpose.

*Route 2, additive.* The published additive results are `AS_sub(γ, n) = Ω(√n)` (2023) and
`AS_sub(γ, n) = O(√n)` (2025). The upper-bound proof is witness-preserving: it starts from an
arbitrary attractor `Γ` and returns `Γ ∪ A ∪ {i}`. So the strongest implied bound is

```
r(T, T', Γ) <= ⌊√n⌋ + ⌈√n⌉ + 2      for every attractor Γ of T,
```

and, with the lower bound in the 2023 alphabet, `R_A(n) = Θ(√n)`. The binary `Θ` does not
follow from these results.

**Outcome.** Derived, and it reduces to known results. The derivation is Theorem A and
Theorem B of `proofs.md`. The strongest implied bound is `|Γ| + O(√n)`, which for a minimum
`Γ` is `γ(T) + O(√n)`; the binary upper bound `R(n) = O(√n)` follows. The lower bound follows
only in the alphabet regime of the 2023 construction, so `R(n) = Θ(√n)` over binary strings
does not follow. No new lemma was needed.

## T2 — Constructive augmentation theorem

**Task.** Derive an explicit repair construction with a meaningful worst-case bound, or show
that the known construction already supplies it.

**Attempted.** Wrote the construction out from Lemma 1 and checked that it repairs an arbitrary
`Γ`.

The construction is explicit:

- `A_1 = {⌊√n⌋, 2⌊√n⌋, ..., ⌊√n⌋²} ∪ {⌊(⌊√n⌋² + n)/2⌋}`, which stabs every substring of
  length at least `1 + ⌈√n⌉` that passes through the edit position;
- `A_2`, one position per non-nested short substring (length at most `⌈√n⌉`) that passes
  through the edit position, with `|A_2| <= ⌈√n⌉`;
- the edit position `i` itself, which stabs every substring that has an occurrence through `i`
  in `T'`.

The repaired attractor is `Γ ∪ A_1 ∪ A_2 ∪ {i}`, of size at most
`|Γ| + ⌊√n⌋ + ⌈√n⌉ + 2`.

**Outcome.** The known construction already supplies the bound. No new construction was
derived, and none is needed. The only thing added here is the explicit constant and the
statement in repair vocabulary.

## T3 — Extremal separation

**Task.** Construct an infinite family where the number of added witnesses is asymptotically
greater than the increase in minimum attractor size, i.e. `r(T, T', Γ) = ω(γ(T') - γ(T))`.

**Attempted.** Three families were analysed.

1. `T = a^n`, `Γ = {p}`, substitution at `i`. Then `r = 1` (add `i`) and `γ(T') - γ(T) = 0`.
   The ratio is `1/0`, which is not an asymptotic separation; it is the degenerate case where
   the attractor size does not move.
2. The 2023 `Ω(√n)` additive-sensitivity family. There `γ(T') - γ(T) = Ω(√n)` and
   `r = Θ(γ(T') - γ(T))`, so the ratio is bounded. Not a separation.
3. A hypothetical family with `γ(T') - γ(T) = 1` and `r = ω(1)`. The bounds force
   `γ(T') >= r`, so this needs `γ(T) = Ω(r)`; the edit must leave `γ` almost unchanged while
   the fixed `Γ` is badly aligned with `T'`. No construction was found.

**Outcome.** Not established. No infinite family was constructed. The structural reason is
that `γ' - γ <= r <= γ'`, so a separation needs `γ' - γ = o(γ')`, and no family with that
property and a badly aligned `Γ` was found in this pass.

The question is also moot for the assignment: the separation was to be pursued only if the
target bound is false, and it is true.

## T4 — Tightness or algorithmic gap

**Task.** Identify a matching lower bound, a sharper parameter-dependent bound, or a genuinely
new computational improvement not obtained from general hitting set.

**Attempted.**

*Matching lower bound.* `R_A(n) >= c√n` follows from the 2023 family plus the counting bound
(Theorem B), and matches Theorem A up to constants. This is a known lower bound, not a new
one. It holds only over the alphabet of the 2023 construction, so it is not a binary matching
lower bound.

*Parameter-dependent bound.* The published bound is in `n` only. Two immediate bounds bracket
a parameterized version: `r <= γ(T) + O(√n)` and `r <= 2√n + 3`. A bound of the form
`r <= f(γ(T), n)` that beats both for some range of `γ` is not stated in the cited results.
It was **not** attempted to proof here, and no candidate lemma was found. This is the only
unresolved item with mathematical content (U2 in the audit).

*Algorithmic improvement.* The repair problem is exactly minimum hitting set with preselected
elements: universe `Substr(T')`, sets `W(P) = ∪{[l, r] : T'[l..r] = P}`, and `Γ ∪ A` is an
attractor iff `A` hits every `W(P)` not already hit by `Γ`. The minimum-attractor problem is
the same hitting set without preselection. So there is no new algorithm and no new hardness
result: it is the same NP-hard problem with a constraint. This is kill condition 3.

**Outcome.** No gap. The lower bound is known, the parameterized refinement is not the target
and was not proved, and the algorithm is the known hitting set.

## Why the attempt stopped

The assignment's first kill condition is met: the existing sensitivity proof preserves the
original witness set and gives the bound. Once that is checked, T1 and T2 are corollaries, T3
is moot, and T4 is the definition. Continuing would mean working on U2 (the parameterized
bound), which is not the assignment's target and which the assignment does not authorize as a
substitute.

## What would have been needed for PASS

One of: a tight repair bound with a prior-art distinction (impossible here, the bound is
published); an infinite separation family with a rigorous repair lower bound (not found, and
moot); a parameterized theorem stronger than the applicable known results (U2, not attempted to
proof); or a formal impossibility result (none: the problem is decidable and the bound is
known). None was obtained.
