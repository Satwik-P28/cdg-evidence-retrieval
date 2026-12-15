# Definitions — CDG-RQ-005

All notation is fixed here. Later files use only these definitions.

## 1. Strings and substrings

`Σ` is a finite alphabet with `|Σ| >= 2`. A string `T` has length `n = |T|`. Positions are
`1..n`. `T[l..r]` is the substring from position `l` to position `r`, and `Substr(T)` is the
set of distinct non-empty substrings of `T`. An **occurrence** of `s ∈ Substr(T)` is an
interval `[l, r]` with `T[l..r] = s`.

## 2. String attractor

A set `Γ ⊆ {1, ..., n}` is a **string attractor** of `T` if every `s ∈ Substr(T)` has an
occurrence `[l, r]` with `Γ ∩ [l, r] != ∅`. The **minimum attractor size** is

```
γ(T) = min { |Γ| : Γ is a string attractor of T }.
```

`Γ` is a **minimum attractor** of `T` if `|Γ| = γ(T)`. A minimum attractor need not be unique.

## 3. Single substitution

A **substitution at position i** replaces `T[i] = a` by `b != a`, giving

```
T' = T[1..i-1] · b · T[i+1..n].
```

Then `|T'| = n` and the Hamming distance is 1. Only substitutions are considered; insertions
and deletions change `n` and are out of scope for this assignment.

## 4. Repair

Fix `T`, a substitution at `i` giving `T'`, and an attractor `Γ` of `T`. A set `A ⊆ {1, ..., n}`
is a **repair** of `Γ` for `T'` if `Γ ∪ A` is a string attractor of `T'`. The **repair number**
is

```
r(T, T', Γ) = min { |A| : Γ ∪ A is a string attractor of T' }.
```

`A` may overlap `Γ`; the count is `|A|`, and `Γ ∪ A` is the repaired attractor. The repair
**keeps** `Γ`: positions of `Γ` are never removed. That constraint is the whole difference
from the sensitivity question, which asks only for the size of some attractor of `T'`.

## 5. The target quantity

```
R(n) = max over T ∈ Σ^n, over substitutions T of T, and over minimum attractors Γ of T,
       of r(T, T', Γ).
```

`R(n)` is the worst-case minimum repair over binary strings of length `n` and all single
substitutions. The assignment's target is the statement

```
R(n) = Θ(√n).
```

**Alphabet regime.** `R(n)` is defined over binary strings. The published lower bound of Akagi, Funakoshi and Inenaga (2023) uses a construction with one distinct separator character per term, so its alphabet grows with the parameter. That construction is therefore not a binary construction, and it does not give a binary lower bound. When the lower bound is used in this record, it is used only over the alphabet of that construction. The binary lower bound was not independently established.

## 6. Elementary bounds

Two bounds hold by definition and are not contributions:

**(E1) Counting lower bound.** `r(T, T', Γ) >= max(0, γ(T') - |Γ|)`.
Proof: `Γ ∪ A` is an attractor of `T'`, so `|Γ| + |A| >= γ(T')`.

**(E2) Union upper bound.** `r(T, T', Γ) <= γ(T')`.
Proof: if `Γ'` is a minimum attractor of `T'`, then `Γ ∪ Γ'` is an attractor of `T'` of size
at most `|Γ| + |Γ'|`, so `A = Γ' \ Γ` is a repair with `|A| <= γ(T')`.

For a minimum `Γ`, `|Γ| = γ(T)`, so (E1) reads `r >= γ(T') - γ(T)` and (E2) reads
`r <= γ(T')`. The gap between them is `γ(T)`, which is the whole question.

## 7. Two quantities that are not the same

- **Additive sensitivity** `AS_edit(γ, n) = max { γ(T') - γ(T) : ed(T, T') = 1 }`. This is a
  statement about *sizes*, not about a fixed attractor.
- **Repair** `R(n)`. This is a statement about *augmenting a fixed attractor*.

(E1) links them in one direction: `R(n) >= AS_sub(γ, n)`. There is no general implication in
the other direction, because an attractor of `T'` of size `γ(T) + O(√n)` need not contain the
given `Γ`. Whether the known constructions contain `Γ` is the decisive question, and
`reduction-audit.md` answers it from the published proof.

## 8. Out of scope

- Insertions and deletions (they change `n`).
- Alphabets larger than binary, except where a cited result is stated for general `Σ`.
- Any performance measurement, any corpus, any production code.
- Any change to `research/cdg-rq-003` or `research/cdg-rq-004`.
