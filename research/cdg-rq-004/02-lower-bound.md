# Item 2 — lower bounds on the retained information

Status: **partly delivered.** Three bounds are proved: a counting bound that holds for every
evidence language, a forced-occurrence bound, and an independence bound. A bound that matches
the exact optimum for a general obligation family is **not** delivered, and no bound at all is
delivered for the joint two-revision language. That gap is the reason for the Stage 0 kill.

## 1. Theorem 4 (counting bound, any evidence language)

Fix the instance and a decoder `D`. Let

```
N = | { α_U : U ∈ Σ^n } |
```

be the number of answer vectors that some source of length `n` realizes. Then for every
sufficient `E`,

```
|E| >= ceil( log2 N ).
```

### Proof

`D` is deterministic, so `D(E)` is one answer vector. Sufficiency requires `D(E) = α_T`. Two
sources with different answer vectors therefore need different evidence objects, and there are
`N` distinct vectors. A string of `b` bits has at most `2^b` values, so `2^{|E|} >= N`. ∎

**Tightness.** In `𝓛_lit` the bound is attained: index the `N` realizable answer vectors and
let `E` be the index. So the counting bound is the exact answer for the literal language, and
it is useless for `𝓛_pos`, where the evidence must be a partial source.

**Weakness.** `N <= 2^{q(n+1)}`, so the bound is at most `q(n+1)` bits and usually far less.
It says nothing about which positions must be revealed.

## 2. Theorem 5 (forced-occurrence bound)

For positional evidence,

```
μ(𝓛_pos, T, Q) >= | U |,     U = ∪_{P ∈ Q} ∪_{s ∈ Occ(P,T)} [s, s+|P|).
```

### Proof

By Theorem 1(a), every position of every occurrence must be revealed. `U` is exactly the set
of such positions. ∎

### Corollary 5.1 (the contract can force full materialization)

Let `Q = {(a^m)}` and `T = a^n` with `m <= n`. Then `Occ(a^m, T) = [0, n-m]`, so
`U = [0, n)`, and `μ = n`. The evidence is the whole source.

This is not a defect of the formulation; it is the honest answer. If the obligation is "the
exact span set of `a^m` in `a^n`", then every position participates in an occurrence and every
position must be checked. A representation that stores less cannot be exact.

### Corollary 5.2 (a case where the independence bound is tight)

Let `Q = {(a^{m-1} b)}` and `T = a^n` with `m <= n`. Then `μ = n - m + 1`.

Proof. `P = a^{m-1} b` does not occur in `a^n`. A position `i` blocks start `s` iff
`T[i] != P[i-s]`; since `T[i] = a` and `P[j] = b` only at `j = m-1`, position `i` blocks
exactly the start `s = i - m + 1`. So each position blocks exactly one start, each start is
blocked by exactly one position, and the minimum is the number of starts, `n - m + 1`. ∎

## 3. Theorem 6 (independence bound)

Let `W` be a set of non-occurrence windows `(P, s)` with `P ∈ Q` and `s ∉ Occ(P, T)`, such
that **no position blocks two windows of `W`**:

```
for every i:  | { (P,s) ∈ W : s <= i < s+|P| and T[i] != P[i-s] } | <= 1.
```

Then `μ(𝓛_pos, T, Q) >= |W|`.

### Proof

By Theorem 1(b), each window of `W` needs a revealed position that mismatches it. By the
hypothesis, no revealed position can serve two windows of `W`. Distinct windows therefore
need distinct revealed positions. ∎

**How to use it.** The bound is only as good as the set `W` one can exhibit. Corollary 5.2 is
the case where `W` is all windows and the bound is exact. In general the bound is not tight,
because a position can block several windows and the optimum then exploits that.

## 4. What a tight bound would have to look like

The exact optimum for one phrase is a covering number (`03-exact-algorithm.md`, Theorem 7).
For a general `Q` the optimum is the optimum of a covering problem whose sets are

```
K(i) = { (P,s) : P ∈ Q, s <= i < s+|P|, T[i] != P[i-s] },
```

one set per position. So the exact optimum is the minimum set cover of the non-occurrence
windows by the `K(i)`, plus the forced positions of Theorem 5. A tight lower bound would have
to be a lower bound on that covering number that is computable without solving the cover.

Nothing in this report provides one. The counting bound ignores the window structure, the
forced bound ignores blocking, and the independence bound is tight only when the windows are
pairwise unshareable.

## 5. What is missing, stated precisely

1. **No tight lower bound for general `Q`.** The independence bound is not tight in general.
   On the 8,692 tiny instances checked by `checks/run_checks.py` (check C4) it equals the
   optimum on 8,628 and is strictly below it on 64. The smallest gap found is

   ```
   T = a a a a a a,  P = b a b b        (n = 6, m = 4, starts 0..2)
   independence bound = 1,  exact optimum = 2
   ```

   The bound is 1 because every pair of starts is blocked by some common position. The optimum
   is 2 because no single position blocks all three starts: position 2 blocks `{0,2}`,
   position 3 blocks `{0,1}`, position 4 blocks `{1,2}`. So the best proved bound is already
   one short of the optimum on a six-token instance, and nothing in this report bounds that
   gap in general.
2. **No lower bound for `𝓛_joint`.** Not even the analogue of Theorem 5 is proved, because a
   revealed position on one revision can certify a position on the other.
3. **No bound that accounts for a decoder cost budget.** All three bounds are information
   bounds. They say nothing about the cost of decoding, which is the quantity a practical
   system would care about.

## 6. Remark 7 (sharing breaks the separable formulation)

Take two revisions with `T = T'` and the joint language `𝓛_joint`. The joint minimum equals
the single-revision minimum `μ`, while the sum of the two single-revision minima is `2μ`.
Whenever `μ > 0`,

```
μ(𝓛_joint, T, T', Q) = μ  <  2μ = μ(𝓛_pos, T, Q) + μ(𝓛_pos, T', Q).
```

So a "sum of per-revision bounds" is **not** a valid lower bound for the joint language, and
the separable formulation is false. The joint language is the only non-trivial object in this
problem family, and it is exactly the object this Stage 0 pass does not solve.

This remark is one line of proof and it is the most useful negative result in the file: it
tells the owner that any future lower bound must be proved on the joint object directly, and
that the per-revision bounds of Theorems 4 to 6 cannot be added up.
