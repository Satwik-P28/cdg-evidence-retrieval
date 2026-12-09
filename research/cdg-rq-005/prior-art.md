# Prior art — CDG-RQ-005

This file lists the results that bear on `R(n) = Θ(√n)`, with the exact statement of each and
what it implies. The derivation is in `proofs.md`; the audit of what is left open is in
`reduction-audit.md`.

**Reading note.** The two decisive sources were read directly in this pass: the 2025 preprint
below, including its Lemma 1, Lemma 2 and Theorem 3.2, and the abstract and theorem statements
of the 2023 journal paper as quoted by that preprint. The 2023 lower-bound construction was
**not** read in full. That is stated again in `reduction-audit.md` section 6.

## 1. String attractors

**Kempa, Prezza, *At the roots of dictionary compression: string attractors*, STOC 2018,
pp. 827–840.** Introduces the attractor, proves that grammars, macro schemes, collage systems
and RLBWT induce attractors, and that `γ` lower-bounds those measures up to constants.

Used here for: the definition only. No sensitivity statement.

## 2. Sensitivity of repetitiveness measures

**Akagi, Funakoshi, Inenaga, *Sensitivity of string compressors and repetitiveness measures*,
Information and Computation 291, 104999 (2023), doi:10.1016/j.ic.2022.104999.** Introduces
worst-case multiplicative and additive sensitivity, gives non-trivial multiplicative bounds
for `γ`, and proves the additive lower bound

```
AS_edit(γ, n) = Ω(√n)      for edit ∈ {sub, ins, del}.
```

That statement is Theorem 3.1 of the 2025 preprint, attributed there to this paper.

**Alphabet regime of this lower bound.** The construction behind the bound uses a distinct separator character per term, so its alphabet grows with the parameter. The statement is about strings over that alphabet. It is **not** a binary statement and does not give a binary lower bound. The bound is also stated for infinitely many lengths; a bound that holds uniformly for all sufficiently large `n` is a different statement.

Used here for: the lower bound on `R_A(n)` (the same maximum over the alphabet of that construction), through the counting bound (E1). Not used as a binary lower bound.

**Note on the assignment's premise.** The assignment states the known sensitivity bound as
`γ(T') <= γ(T)(1+o(1))`. That is a *multiplicative* statement. The published multiplicative
bounds for `γ` are non-trivial constants, and the additive statement is the one that matters
for a repair count. The audit uses the additive results, not the multiplicative premise.

## 3. Tight additive sensitivity

**Fujie, Shibata, Nakashima, Inenaga, *Tight Additive Sensitivity on LZ-style Compressors and
String Attractors*, arXiv:2506.22778 (28 June 2025).** Proves

```
AS_edit(γ, n) = O(√n)      for edit ∈ {sub, ins, del},
```

which with the 2023 lower bound gives `AS_edit(γ, n) = Θ(√n)` over the alphabet regime of that
construction. The lower half is not binary.

The proof is the decisive part for this assignment, because it is **witness-preserving**:

- **Lemma 1.** There is a set `A ⊆ [1, n]` with `|A| = O(√n)` such that every substring in
  `S_1` (substrings of `T'` with an occurrence in `T` containing the edited position `i`) has
  an occurrence in `T'` containing some `p ∈ A`. The set is explicit:
  `A_1 = {⌊√n⌋, 2⌊√n⌋, ..., ⌊√n⌋²} ∪ {⌊(⌊√n⌋² + n)/2⌋}` for long substrings, and `A_2` holds
  one position per non-nested short substring, with `|A_2| <= ⌈√n⌉`.
- **Lemma 2.** For any string `T` of length `n`, there is an attractor of `T'` of size
  `γ(T) + O(√n)`. The proof starts from an **arbitrary** attractor `Γ` of `T` and concludes
  `Γ' = Γ ∪ A ∪ {i}`.

Used here for: the upper bound on `R(n)`, directly. Lemma 2 is stated for any attractor `Γ`,
not only a minimum one, and the constructed attractor contains `Γ`. That is exactly the
constraint the repair problem imposes.

## 4. Magnitude of γ

**Kociumaka, Navarro, Prezza, *Towards a definitive measure of repetitiveness*, LATIN 2020,
pp. 207–219.** `γ(T) = O(n / log n)` for every string, and this is tight up to constants.

Used here for: the comparison of magnitudes. The `√n` scale is much smaller than the largest
possible `γ`, so the repair bound is not a restatement of "the attractor is small".

## 5. Neighbouring measures, for contrast

| measure | additive sensitivity | source |
|---|---|---|
| substring complexity `δ` | `Θ(1)` | Akagi et al. 2023 |
| smallest bidirectional scheme `b` | `Θ(√n)` | Akagi et al. 2023 (lower), Fujie et al. 2025 (upper) |
| smallest attractor `γ` | `Θ(√n)` | Akagi et al. 2023 (lower), Fujie et al. 2025 (upper) |
| run-length BWT `r` | `Ω(√n)` lower bound only | Giuliani et al. 2025, as tabulated by Fujie et al. |
| LZSS, LZ-End | `Θ(n^{2/3})` | Fujie et al. 2025 |
| LZ78 | `Θ(n)` | Fujie et al. 2025 |

Used here for: showing that `√n` is the established rate for `γ`, not an artefact of one
proof.

## 6. What was not found

A search of the literature in this pass found **no** paper that states the constrained repair
quantity `r(T, T', Γ)` or the worst-case `R(n)`. The quantity appears to be unnamed.

That absence does not create a research gap, because the two bounds that determine `R(n)` are
both published, and the upper-bound construction already satisfies the constraint. Naming a
corollary is not a contribution. `reduction-audit.md` states this precisely.

## 7. What the assignment's two "elementary" observations are worth

The assignment says the union bound `|Γ| + |Γ'|` and the counting bound cannot count as the
contribution. Correct. The finding of this pass is that the union bound is **superseded** by
Lemma 2 of the 2025 paper: the repair is `|Γ| + O(√n)`, not `|Γ| + γ(T')`. With the 2023 lower
bound, that closes the target.
