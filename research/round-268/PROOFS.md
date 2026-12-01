# R269 — mathematical specification of the shared coordinate representation

Status: **proved on paper, exhaustively machine-checked on finite instances,
not formally verified.** Lean 4 is not installed in this environment and no
`elan`/`lake` toolchain was provisioned; §8 states what a formalization would
have to encode. Nothing below is described as formally proven.

Machine checks: `experiments/round-268/theorems.py`, raw output
`research/round-268/raw/r269-theorems.json` (40,816 decompositions, 9,578,297
property checks, 0 failures, 22.3 s, 17 MB peak RSS).

## 1. Objects

* Alphabet `Σ`. A *reference* is `A ∈ Σ^N`, a *version* is `B ∈ Σ^n`.
* A *decomposition* is a finite set `I = {(a_i, b_i, l_i)}_{i=1..F}` with
  `l_i ≥ 1`, `B[b_i : b_i+l_i] = A[a_i : a_i+l_i]` (equality as **bytes** when
  the byte contract is claimed, as normalized tokens when only the counting
  contract is claimed), `0 ≤ b_1`, `b_i + l_i ≤ b_{i+1}`, `b_F + l_F ≤ n`.
  The `b_i` are therefore pairwise disjoint and ordered; the `a_i` are
  unrestricted (reuse and reordering of reference regions are allowed).
* `Lit = [0, n) \ ⋃_i [b_i, b_i + l_i)` are the *literal* destination positions.
* `O_A(q) = {p : A[p : p+m] = q}` for a phrase `q` of `m ≥ 1` tokens, sorted.
* `rank(t) = |{p ∈ O_A(q) : p < t}|` (strictly below `t`).
* `C(q; a, l) = rank(a + l - m + 1) - rank(a)`, and `C = 0` when `l < m`.

## 2. Lemma 1 (containment)

For `p ∈ O_A(q)`: `p + m ≤ a + l ⇔ a ≤ p ≤ a + l - m`.

*Proof.* `p + m ≤ a + l ⇔ p ≤ a + l - m`; combine with `p ≥ a`. ∎

## 3. Theorem 2 (disjoint classification)

Every occurrence start `s ∈ O_B(q)` belongs to exactly one of:

* **secondary**: there is an index `i` with `b_i ≤ s` and `s + m ≤ b_i + l_i`, or
* **primary**: no such `i` exists.

*Proof.* If two distinct indices both contained `[s, s+m)`, their destination
ranges would intersect, contradicting disjointness. The classes are defined as
complements of one another for each `s`, so exactly one holds. ∎

This is the standard primary/secondary split of LZ indexing; no novelty is
claimed for the partition itself.

## 4. Theorem 3 (rank formula counts secondary occurrences)

`Σ_i C(q; a_i, l_i) = |{s ∈ O_B(q) : s is secondary}|`.

*Proof.* By Lemma 1, `C(q; a_i, l_i)` counts the reference starts `p` with
`a_i ≤ p ≤ a_i + l_i - m`. The map `p ↦ b_i + (p - a_i)` is injective on that
set and, by byte/token equality of the copy, its image is exactly
`{s ∈ [b_i, b_i + l_i - m] : s ∈ O_B(q)}`, i.e. the secondary starts inside
interval `i`. Destination ranges of distinct intervals are disjoint, so the sum
does not double count. A reference region copied twice contributes twice: the
two copies have distinct destination starts, so they are distinct occurrences,
which is the required multiplicity. ∎

## 5. Theorem 4 (signed endpoint rows)

Let `R_v = {a_i : -1}` aggregated with `{a_i + l_i - m + 1 : +1}` over the
intervals of version `v` with `l_i ≥ m`, dropping zero coefficients. Then

`f_copied(v) = Σ_{p ∈ O_A(q)} Σ_{(e,c) ∈ R_v} c · [p < e]`.

*Proof.* `Σ_i (rank(a_i+l_i-m+1) - rank(a_i)) = Σ_i Σ_p ([p < a_i+l_i-m+1] - [p < a_i])`
by the definition of rank; regroup by endpoint. ∎

**Corollary (query independence).** `R_v` depends only on `(I_v, m)`, not on
`q`. The primal and differential representations are therefore built once per
`(version, phrase length)`; only the evaluation vector `(rank(e))_{e ∈ R_v}`
depends on the query. The implementation relies on this
(`endpoint_row(intervals, m)`).

## 6. Theorem 5 (dual slab equivalence)

Let `T = sort({0, n} ∪ ⋃_v {a_i, a_i + l_i - m + 1})` with consecutive distinct
values `T_0 < … < T_S`, and slabs `[T_s, T_{s+1})`. For `x` in slab `s`, define

`G_s(v) = |{i in v : a_i ≤ x ≤ a_i + l_i - m}|`,

which is well defined because no endpoint lies strictly inside a slab. With
`n_s = |O_A(q) ∩ [T_s, T_{s+1})|`,

`Σ_s n_s G_s(v) = f_copied(v)`.

*Proof.* Each `p ∈ O_A(q)` lies in exactly one slab, so
`Σ_s n_s G_s(v) = Σ_p G_{s(p)}(v) = Σ_p |{i : a_i ≤ p ≤ a_i + l_i - m}|`,
which by Lemma 1 equals `Σ_i C(q; a_i, l_i)`. ∎

Iterating over several references adds the per-reference counts, since
occurrence sets and intervals are per reference (checked as T10).

## 7. Theorem 6 (temporal differences)

With `D_s(0) = G_s(0)` and `D_s(v) = G_s(v) - G_s(v-1)`:
`G_s(v) = Σ_{u ≤ v} D_s(u)` and
`f_copied(v) = Σ_{u ≤ v} Σ_s n_s D_s(u)`.

*Proof.* Telescoping in `ℤ`; linearity of the finite sum, then Theorem 5. ∎

`G_s` takes values in `[0, F]`, so `D_s` is bounded by `F` and by the number of
distinct vectors; nothing here requires floating point.

## 8. Theorem 7 (boundary bound) — and a correction

Let the decomposition have `S` **maximal segments** (copied and literal
together, in destination order), hence `S-1` interior boundaries. Call an
occurrence *crossing* when its window meets two segments. Then the number of
distinct crossing starts is at most `(S-1)(m-1)`.

*Proof.* A crossing window contains an interior boundary `c`; windows of length
`m` containing `c` start in `[c-m+1, c-1]`, at most `m-1` values. Union bound
over the `S-1` boundaries. ∎

**Correction to the round statement.** If `F` is read as the number of *copied*
intervals, the bound `(F-1)(m-1)` is **false**. Counterexample: `A = "aa"`,
`B = "aaaa"` with copies `(0,0,2)`, `(0,3,2)` and a literal at position 2. There
are `F = 2` copies, `m = 2`, bound 1, but two crossing starts (1 and 2); the
decomposition is valid (`B[0:2] = B[3:5] = A`). Checked as T3b. The bound is
true with `S = F_copy + F_lit = 3`, giving `2`. All subsequent statements use
`S`, the number of maximal segments.

## 9. Theorem 8 (halo completeness and cardinality)

Define `H_L = Lit ∪ ⋃_{c interior} ([c-L+1, c+L-2] ∩ [0, n))`. For every primary
occurrence of length `m ≤ L`, all its positions lie in `H_L`.

*Proof.* Let `[s, s+m)` be primary. If it meets two segments, it contains an
interior boundary `c`, and every position `p` in the window satisfies
`c-L+1 ≤ s ≤ p ≤ s+m-1 ≤ c+L-2`, so `p ∈ H_L`. If it meets one segment only,
that segment cannot be copied (that would make the occurrence secondary), so it
is literal and every position is in `Lit ⊆ H_L`. ∎

*Corollary (cardinality).* `|H_L| ≤ min(n, |Lit| + 2(L-1)(S-1))`, since each of
the `S-1` boundaries contributes at most `2(L-1)` positions.

*Filtering.* `H_L` may contain windows that are secondary; a primary count must
exclude any window wholly inside a copy (implemented in `verify_family`). A
phrase longer than the supported `L` is not answered from `H_L`; the interface
must then fall back to exact positional retrieval rather than truncate.

## 10. Theorem 9 (bounded dependency depth)

If rows are persisted as one base row plus corrections along a parent relation
of depth at most `k`, every row is reconstructed by at most `⌈(V-1)/k⌉` base
reads and one correction per step, and reconstruction is exact.

*Proof.* Immediate by induction on the telescoping chain; each correction is an
exact integer vector, so the composition is exact. ∎

## 11. Theorem 10 (normalization is not byte equality) — counterexample

Let `φ` be the CDG token normalization (case folding, punctuation splitting).
`φ(x) = φ(y)` does not imply `x = y`: `A = "Hello"`, `B = "hello"` are
token-equal and byte-different. Hence:

1. the **counting contract** (normalized token frequencies) may accept copies
   established by token equality;
2. the **byte-reconstruction contract** requires `B[b:b+l] = A[a:a+l]` as bytes,
   either verified when the copy is created or repaired by explicit literal
   overrides.

Conflating the two is what R257 identified. In this campaign every copy is
byte-verified at build time (14,658/14,658 intervals in the AP run), so the
counting and byte contracts coincide there; the general interface must keep them
separate.

## 12. Hash-consing, deduplication and authentication

`dedupe_vectors` identifies coverage vectors by exact tuple equality; this is a
representation decision, not an authentication claim. Two archives can share a
vector id and still be corrupted together. R277 must not present tuple
deduplication as integrity.

## 13. What is not proved

* No formal Lean 4 development. To formalize, one needs: `List`-based token
  sequences with decidable equality, the interval predicate, `rank` as a
  `Finset` cardinality (`Mathlib`), and the slab partition as a `Finset` of
  breakpoints. The boundary bound needs only `Finset.card` union bounds.
  `experiments/round-268/theorems.py` is the executable specification.
* Soundness of the *alignment builder* (that `build_script` emits only
  byte-equal copies) is enforced by assertion at construction, not proved.
* No complexity lower bounds; §R271 measures, it does not prove.
