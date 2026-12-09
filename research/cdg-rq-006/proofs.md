# Proofs — CDG-RQ-006

Notation follows `definitions.md`. Fix generations `g`, `g+1` with a single-document
replacement, and two unchanged documents `d1`, `d2` with lengths `λ1`, `λ2` and term
frequencies `f_{t1}`, `f_{t2}`. Write `C_i = C_{d_i}(g) = c1 + c2 λ_i / Λ_g`.

## Lemma 1 (exact pairwise score difference)

For any generation,

```
s_g(d1) - s_g(d2) = Σ_t w_g(t) * (k1+1) * ( f_{t1} C_2 - f_{t2} C_1 )
                    / ( (f_{t1} + C_1) (f_{t2} + C_2) ).
```

Proof. Expand one term of the score:

```
(k1+1) f_{t1}/(f_{t1}+C_1) - (k1+1) f_{t2}/(f_{t2}+C_2)
= (k1+1) [ f_{t1}(f_{t2}+C_2) - f_{t2}(f_{t1}+C_1) ] / ((f_{t1}+C_1)(f_{t2}+C_2))
= (k1+1) ( f_{t1} C_2 - f_{t2} C_1 ) / ((f_{t1}+C_1)(f_{t2}+C_2)).
```

Both denominators are positive because `f >= 0` and `C_i > 0`. Sum over `t ∈ Q` with the
weights `w_g(t)`. ∎

Define the **pair form**

```
G_t(Λ) = f_{t1} C_2 - f_{t2} C_1 = c1 (f_{t1} - f_{t2}) + (c2/Λ) ( f_{t1} λ2 - f_{t2} λ1 ).
```

`G_t` is affine in `1/Λ`.

## Lemma 2 (one-term: IDF cancels exactly)

Let `Q = {t}` with `w_g(t) > 0`. Then for any two unchanged documents,

```
d1 ≺_g d2  ⟺  ( B_t(d1) > B_t(d2) )  or  ( B_t(d1) = B_t(d2) and id(d1) < id(d2) ),
```

where `B_t(d) = (k1+1) f_td/(f_td + C_d(g))` depends on `g` only through `Λ_g`.

Proof. `s_g(d) = w_g(t) B_t(d)` with the same positive factor for every document. Multiplying
every score by a positive constant does not change the order or the tie set. ∎

**Consequence.** For a one-term query, the ranking of the unchanged documents is a function of
`(f_td, len_d)` and `Λ_g` only. It does not depend on `df_t`, on `N`, or on the IDF value,
except that the value must be positive. The mutation affects the ranking only through the
change in average length.

## Lemma 3 (one-term: at most one reversal per pair)

For fixed documents, `G_t(Λ) = c1(f_{t1}-f_{t2}) + (c2/Λ)(f_{t1}λ2 - f_{t2}λ1)` is affine in
`u = 1/Λ`. There are three cases.

1. **Identically zero.** `G_t ≡ 0` exactly when `f_{t1} = f_{t2}` and `λ1 = λ2`, or when both
   counts are zero. Then the two documents have the same key for every `Λ`, so their order is
   the id order in every generation and the pair never reverses.
2. **Constant nonzero sign.** If `f_{t1} = f_{t2}` with `λ1 != λ2`, then
   `G_t = (c2/Λ) f (λ2 - λ1)`, which has one sign for all `Λ > 0` and no zero. If
   `f_{t1}λ2 = f_{t2}λ1` with `f_{t1} != f_{t2}`, then `G_t = c1(f_{t1}-f_{t2})` is a nonzero
   constant. In both cases the pair never reverses.
3. **Unique critical value.** Otherwise `G_t` has exactly one zero,

```
Λ* = - c2 (f_{t1} λ2 - f_{t2} λ1) / ( c1 (f_{t1} - f_{t2}) ) = -3 (f_{t1} λ2 - f_{t2} λ1)/(f_{t1}-f_{t2}),
```

   because `c2/c1 = 0.9/0.3 = 3`. If `Λ* <= 0` the zero is outside the positive range and the
   pair never reverses. If `Λ* > 0`, the pair is reversed between `g` and `g+1` exactly when
   the order predicate of Lemma 2 differs at `Λ_g` and `Λ_{g+1}`. If neither endpoint is a
   tie, this is exactly

```
Λ* lies strictly between Λ_g and Λ_{g+1}.
```

   If an endpoint is a tie, the id tie-break decides that endpoint, and a reversal occurs only
   when the strict order at the other endpoint disagrees with the id order.

Proof. `G_t` affine in `1/Λ` has at most one zero; away from the zero its sign is constant.
Lemma 2 turns the sign of `G_t` into the order of the pair. ∎

So, for one-term queries, a pair reverses at most once over any monotone path of `Λ`, and the
reversed pairs in one step are a set of pairs with a common critical value in an interval. This
is the defining structure of kinetic sorting of keys with one crossing per pair.

## Lemma 4 (two terms: exact linear condition)

Let `Q = {a, b}`. Define

```
V_t(Λ) = (k1+1) ( f_{t1} C_2 - f_{t2} C_1 ) / ( (f_{t1}+C_1)(f_{t2}+C_2) ),   V = (V_a, V_b).
```

Then `s_g(d1) - s_g(d2) = w_g(a) V_a(Λ_g) + w_g(b) V_b(Λ_g) = <w_g, V(Λ_g)>`, and the pair is
reversed between `g` and `g+1` exactly when

```
<w_g, V(Λ_g)>  and  <w_{g+1}, V(Λ_{g+1})>  have strictly opposite signs,
```

with the tie case decided by the id rule.

**Fixed average length.** If the replacement does not change `Λ` (`len(d+) = len(d*)`), then
`V` is the same in both generations, and the condition is linear in the weight vector at fixed
`V`: the reversed pairs are exactly those whose `V` lies in the open double wedge

```
{ V : <w_g, V> * <w_{g+1}, V> < 0 }.
```

The boundary of that wedge is the pair of lines through the origin perpendicular to `w_g` and
to `w_{g+1}`. It is not one line. This case is exact, not a superset, and it is strictly
sharper than the interval bound of `definitions.md` section 5, which gives only a necessary
condition.

**When `Λ` also changes.** Then `V(Λ_g)` and `V(Λ_{g+1})` are different vectors, and the
condition is the two-endpoint sign test above, not a half-plane test on a fixed point set. The
planar projection-order picture (allowable sequences) applies only to the fixed-length case.
No reduction to projection order is claimed for the general case.

Proof. Lemma 1 with two terms; `V_t` is the coefficient of `w(t)` in the difference. ∎

## Theorem 5 (the trivial bound is attained for infinitely many N)

For every `N >= 8` with `N ≡ 0 (mod 4)` there is a generation pair with one single-document
replacement and `I(g, g+1) = C(N-1, 2)`. Consequently `max I = C(N-1,2)` for each such `N`, so
the maximum is `Theta(N^2)` along infinitely many `N`, and no uniform `o(N^2)` bound on `I`
holds under the frozen contract. Exact attainability for every `N` is not established here.

Upper bound. There are `N-1` unchanged documents, so at most `C(N-1,2)` unordered pairs. ∎

Lower bound, construction. Let `k = 3N/4`. The unchanged documents are `d_f` for
`f = N+1, ..., 2N-1`, with

```
len(d_f) = 2f - k,      f_a(d_f) = f,      f_b(d_f) = 0,      f_c(d_f) = f - k,
```

realized as a string of length `2f-k` with `f` copies of `a` and `f-k` copies of a third token
`c`. The filler is `c`, not `b`, so the declared `f_b = 0` is correct. The vocabulary here is
`{a, b, c}`. It is not the binary vocabulary of the frozen falsification experiment, and the
construction does not use that experiment. Note `f-k >= N/4 + 1 > 0` and `len >= f` because
`f >= N+1 > 3N/4 = k`.

For two such documents, `f1 λ2 - f2 λ1 = -k (f1 - f2)`, so

```
G_a(Λ) = (f1 - f2) ( c1 - c2 k / Λ ),
```

which vanishes at `Λ* = c2 k / c1 = 3k = 9N/4`. All pairs have the same critical value.
Moreover every curve `B_a(d_f, ·)` passes through the single point `(Λ*, B0)` with
`B0 = 2.2/(1 + 0.8/N)`, because at `Λ = 3k` the denominator is
`f + c1 + c2(2f-k)/(3k) = f(1 + 0.8/N)`.

Now add a document of length `1` that contains `a` and no `b` or `c` (for example the string
`a`), and replace it by a document of length `9N/4 + 1` (all `a`s). Then

```
Λ_g     = ( (N-1) * (9N/4) + 1 ) / N            = 9N/4 - 9/4 + 1/N  <  Λ*,
Λ_{g+1} = ( (N-1) * (9N/4) + 9N/4 + 1 ) / N     = 9N/4 + 1/N        >  Λ*.
```

A replacement of length `3N/4 + 1` would give `9N/4 - 3/2 + 1/N`, which stays below `Λ*` and
would not reverse any pair. The length must be `9N/4 + 1`.

`df_a = N`, `df_b = 0` and `df_c = N-1` in both generations (every document contains `a`; the
removed and the new document contain neither `b` nor `c`), so `w` is unchanged and Lemma 2
applies. Every pair of unchanged documents has its unique critical value strictly inside
`(Λ_g, Λ_{g+1})`, so by Lemma 3 every pair reverses. That is `C(N-1,2)` reversals. ∎

## Remarks

1. **Theorem 5 is a pencil degeneracy.** All `B` curves pass through one point, so all
   `C(N-1,2)` crossings coincide. In kinetic-sorting language this is the standard extremal
   instance, and Abam and de Berg already prove that the trivial total number of crossings is
   tight. That is a statement about the number of crossings in their model. Their maintenance
   lower bounds are model-dependent, so no runtime bound for BM25 is claimed.
2. **The bound is the trivial one.** `C(N-1,2) <= C(N,2)`, and the assignment states that the
   trivial bound is not a contribution. Theorem 5 shows attainability for infinitely many `N`
   (multiples of four), not a new bound and not attainability for every `N`.
3. **No IDF change is used in Theorem 5.** The construction keeps `df` fixed. It therefore
   shows that the "coupling" of IDF changes is not needed to reach the worst case.
4. **The two-term worst case is also the trivial bound.** A two-term query on a collection in
   which no document contains the second term has `B_b(d) = 0` for every document, so its
   scores equal the one-term scores. Hence the one-term construction of Theorem 5 is also a
   two-term instance with `C(N-1,2)` reversals, and `max I = C(N-1,2)` for two-term queries
   along the same infinitely many `N`.
   What was **not** constructed is a two-term instance in which both terms genuinely
   contribute and all pairs reverse. That variant is not needed for the bound.
5. **Ties.** Every statement above is written with the deterministic id tie-break, so equality
   of scores is handled explicitly rather than ignored.
