# Proofs — CDG-RQ-005

Two corollaries are proved here. Both are corollaries of published results; neither is a new
theorem. The point of writing them out is to show that the target bound follows, and to make
the constant and the constraint explicit.

Notation follows `definitions.md`. Fix `T` of length `n`, a substitution at position `i`
giving `T'`, and an attractor `Γ` of `T`. Partition `Substr(T')` as in the cited proof:

```
S_1 = { s ∈ Substr(T') : s has an occurrence in T containing i }
S_2 = { s ∈ Substr(T') : s has an occurrence in T' containing i }
S_3 = Substr(T') \ (S_1 ∪ S_2)
```

## Lemma 1 (elementary bounds)

**(E1)** `r(T, T', Γ) >= max(0, γ(T') - |Γ|)`.
**(E2)** `r(T, T', Γ) <= γ(T')`.

Proof. (E1): `Γ ∪ A` is an attractor of `T'`, so `|Γ| + |A| >= γ(T')`. (E2): let `Γ'` be a
minimum attractor of `T'`; then `Γ ∪ Γ'` is an attractor of `T'` of size at most
`|Γ| + |Γ'|`, so `A = Γ' \ Γ` is a repair with `|A| <= |Γ'| = γ(T')`. ∎

These are the two observations the assignment rules out as contributions. They are used only
as the starting point of the audit.

## Theorem A (repair upper bound, corollary of Lemma 2 of arXiv:2506.22778)

For every `T`, every substitution at `i`, and **every** attractor `Γ` of `T` (minimum or not),

```
r(T, T', Γ) <= ⌊√n⌋ + ⌈√n⌉ + 2.
```

### Proof

By Lemma 1 of the cited paper there is a set `A ⊆ {1, ..., n}` with

```
|A| <= (⌊√n⌋ + 1) + ⌈√n⌉
```

such that every `s ∈ S_1` has an occurrence in `T'` containing some position of `A`. (The two
terms are the paper's `A_1` and `A_2`: `A_1` holds `⌊√n⌋ + 1` positions at multiples of
`⌊√n⌋` plus the midpoint, and `A_2` holds at most `⌈√n⌉` positions, one per non-nested short
substring.)

We show that `Γ ∪ A ∪ {i}` is an attractor of `T'`, by covering the three parts.

- **`S_1`.** Covered by `A`, by the choice of `A`.
- **`S_2`.** Every `s ∈ S_2` has an occurrence in `T'` containing `i`, so `{i}` stabs it.
- **`S_3`.** Let `s ∈ S_3`. Since `s ∉ S_2`, no occurrence of `s` in `T'` contains `i`. Since
  `s ∈ Substr(T')`, `s` has an occurrence in `T'`; that occurrence avoids `i`, so it is also an
  occurrence in `T`. Since `s ∉ S_1`, no occurrence of `s` in `T` contains `i`. Now `Γ` is an
  attractor of `T`, so `s` has an occurrence in `T` that contains some `p ∈ Γ`. That occurrence
  cannot contain `i`, because no occurrence of `s` in `T` does. So it is unchanged in `T'`, and
  it still contains `p`. Hence `Γ` stabs `s` in `T'`.

So `Γ ∪ A ∪ {i}` is an attractor of `T'`, and

```
r(T, T', Γ) <= |A| + 1 <= ⌊√n⌋ + ⌈√n⌉ + 2.  ∎
```

**What this theorem adds to the cited Lemma 2.** Nothing mathematically. Lemma 2 is stated for
an arbitrary attractor `Γ` and concludes `Γ' = Γ ∪ A ∪ {i}`. Theorem A only makes the constant
explicit and states the conclusion in the vocabulary of the repair problem. That is the reason
the Stage 0 decision is KILL.

**Why the constraint matters and is satisfied.** A repair must keep `Γ`. If the cited proof had
built a fresh attractor `Γ'` of `T'` with `|Γ'| <= γ(T) + O(√n)` but `Γ ⊄ Γ'`, the repair bound
would only be `|Γ| + O(√n) = γ(T) + O(√n)`, which is not `O(√n)` when `γ(T)` is large. The
proof does not do that: it starts from `Γ` and adds. So the constraint costs nothing.

## Theorem B (repair lower bound in the 2023 alphabet regime, corollary of Theorem 3.1 of arXiv:2506.22778, attributed to Akagi et al. 2023)

Write `R_A(n)` for `R(n)` taken over strings whose alphabet is the alphabet of the 2023 construction. That alphabet is **not** binary: the construction uses one distinct separator character per term, so the alphabet size grows with the parameter.

There is a constant `c > 0` such that, for infinitely many `n`,

```
R_A(n) >= c √n.
```

### Proof

By Theorem 3.1 of the cited paper (Akagi, Funakoshi, Inenaga, Inf. Comput. 291, 2023),
`AS_sub(γ, n) = Ω(√n)`. That statement concerns strings over the alphabet of the
construction. So there is `c > 0` and, for infinitely many `n`, a string `T` of length `n`
over that alphabet and a substitution giving `T'` with

```
γ(T') - γ(T) >= c √n.
```

Let `Γ` be any minimum attractor of `T`, so `|Γ| = γ(T)`. By (E1),

```
r(T, T', Γ) >= γ(T') - |Γ| = γ(T') - γ(T) >= c √n.
```

The bound holds for every minimum attractor of that `T`, so it holds for the maximum over `Γ`.
Hence `R_A(n) >= c √n` for infinitely many `n`.

This is **not** a bound on `R(n)`, which is defined over binary strings. A binary lower bound
was not established in this pass. ∎

## Corollary C (what the two theorems give, and what they do not)

For binary strings, Theorem A gives the **upper half** of the target:

```
R(n) <= ⌊√n⌋ + ⌈√n⌉ + 2 = O(√n),
```

with an explicit construction that keeps `Γ`.

Theorem B gives the lower half only over the alphabet of the 2023 construction:

```
R_A(n) >= c √n.
```

It does not give `R(n) = Ω(√n)` over binary strings. Therefore the binary statement
`R(n) = Θ(√n)` is **not** established by these two results. What is established is the binary
upper bound `R(n) = O(√n)` and the non-binary lower bound `R_A(n) = Ω(√n)`. The binary lower
bound was not independently established here.

## Remarks

1. **The constants are not optimized.** Theorem A gives about `2√n`; Theorem B gives an
   unspecified `c`. Closing the constant is a different question and is not attempted.
2. **Theorem A needs `Γ` to be an attractor of `T`.** If `Γ` is an arbitrary set, the `S_3`
   argument fails, because `Γ` may not stab `S_3` in `T`. The repair problem as defined always
   starts from an attractor, so this is not a restriction in practice.
3. **Theorem A is stronger than (E2).** (E2) gives `r <= γ(T')`, which can be `Θ(n / log n)`.
   Theorem A gives `r <= 2√n + 3` for every `T`. The improvement is the published Lemma 2.
4. **Theorem B is exactly (E1) applied to the published lower-bound family, in that family's
   alphabet.** No new argument is used, and no binary lower-bound family was constructed.
5. **Both theorems hold for insertions and deletions too**, because the cited Lemma 1 and
   Theorem 3.1 are stated for all three edit types. This assignment restricts to substitutions,
   so the restriction is not used. Theorem B is still only in the 2023 alphabet.
