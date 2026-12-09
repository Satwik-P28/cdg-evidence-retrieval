# Correctness proof outline for SBC

Notation. `T` old sequence, `T'` new sequence, lengths `n = |T|`, `n' = |T'|`. Verified alignment
regions `(a_i, b_i, v_i)`, `1 <= i <= r`, strictly increasing, token-identical. Maximum phrase length `L`.
`C_U(P) = |{s : 0 <= s <= |U| - |P|, U[s:s+|P|] = P}|` (overlapping occurrences).
`occ(P, X)` counts starts `d` with `0 <= d <= |X| - |P|` and `X[d:d+|P|] = P`.

## Lemma 1 (tail-pair identity)

Let `X` be a token block, `v` an integer with `0 <= v <= |X|`, `P` a phrase with `m = |P|`. Then

```
|{d : 0 <= d < v, d + m <= |X|, X[d:d+m] = P}| = occ(P, X) - occ(P, X[v:])
```

Proof. `occ(P, X) = |{d : 0 <= d <= |X| - m, X[d:d+m] = P}|`. For `Y = X[v:]` with length
`|X| - v`, `occ(P, Y) = |{e : 0 <= e <= |X| - v - m, Y[e:e+m] = P}|`, and `Y[e:e+m] = X[v+e:v+e+m]`, so
this set is in bijection (`d = v + e`) with `{d : v <= d <= |X| - m, X[d:d+m] = P}`. Subtracting the two
sets of start positions gives exactly `{d : 0 <= d < v, d <= |X| - m}`. The condition `d + m <= |X|` is
implied by `d <= |X| - m`, so the left-hand side above is that set. QED.

Consequence: validity of the offset range is encoded by a subtraction, with no per-context marker.
Empty `X[v:]` for `v = |X|` contributes zero, so the formula also holds when the tail is empty.

## Lemma 2 (interval coverage and no double counting)

Let `I_1, ..., I_p` be the maximal intervals of affected starts of `U` (complement of the region
interiors `[rs, min(re, n) - L]`). Then:

(a) the `I_j` are disjoint and their union is exactly the affected starts of `U`;
(b) for interval `[a, b)`, the valid offsets are exactly `d in [0, b - a)`, each corresponding to the
unique affected start `a + d`;
(c) for every affected start `s` and every `m <= L` with `s + m <= n`, the window `[s, s+m)` lies inside
the slice `X = U[a : min(b + L - 1, n)]`, so `X[d:d+m] = U[s:s+m]`;
(d) no window of a valid offset is counted twice.

Proof. (a) by construction of `affected_intervals`: it emits `[cursor, rs)` before each interior and
`[cursor, n)` at the end, where `cursor` is the first start after the previous interior; interiors are
disjoint and increasing. (b) `d` ranges over `[0, b - a)` and `a + d` ranges over `[a, b)`, a bijection.
(c) `s <= b - 1`, `m <= L`, so `s + m <= b - 1 + L = a + (b - a) + L - 1`. Also `s + m <= n`. Hence
`s + m <= min(a + ell, n) = a + ell`, i.e. the window ends inside the slice, and it starts at `a + d` with
`d < b - a`. (d) each start belongs to exactly one interval by (a). QED.

## Lemma 3 (alignment cancellation is a window-preserving bijection)

Define `cancel_T = {s : exists i, a_i <= s, s + L <= b_i}` and analogously `cancel_T'` with
`v_i <= s'`, `s' + L <= v_i + (b_i - a_i)`. The map `s -> s' = v_i + (s - a_i)` for the (unique) region
containing `s` is a bijection `cancel_T -> cancel_T'`, and for every `m <= L`:

```
T[s:s+m] = T'[s':s'+m]
```

Proof. Uniqueness of the region: regions are disjoint and increasing. Well-definedness: `s + L <= b_i`
gives `s' + L = v_i + s - a_i + L <= v_i + b_i - a_i`, so `s'` is cancellable in `T'`; and
`v_i <= s'` follows from `a_i <= s`. Token equality: for `0 <= j < m <= L`, `s + j < s + L <= b_i`, so
`s + j` is inside region `i`, and the alignment guarantees
`T[s+j] = T'[v_i + (s + j) - a_i] = T'[s' + j]`. Injectivity: the inverse map `s' -> a_i + (s' - v_i)` is
defined on `cancel_T'` and is its inverse on cancellable starts. The same argument gives the inverse
direction, so the map is a bijection and both sides are cancellable. QED.

Consequence: the cancellable part of `C_T(P)` and of `C_T'(P)` are equal term by term for every `m <= L`.

## Lemma 4 (cancellation of equal blocks is sound)

If blocks `(X, v, +1)` and `(X, v, -1)` are combined into weight zero and dropped, the answer changes by
`+1 * (valid counts in X) - 1 * (valid counts in X) = 0` for every phrase length. Combining `k` equal
blocks with signs summing to `w` and keeping multiplicity `|w|` likewise changes nothing, since the
contribution of a block depends only on `(X, v)` and the sign. QED.

Note the exactness is not affected by *failing* to cancel, only by over-cancelling; the rule is therefore
restricted to exact equality of both the token tuple and `v`.

## Lemma 5 (linear size of the block set)

> Correction B4. The frozen version of this lemma said every interior affected interval has length at
> least `L`, and derived `p_mid <= A / L`. That is wrong by one: two regions that touch leave an
> interior interval of `L - 1` starts. The lemma is repaired below, and the standard bound
> `S <= 3A + 4(L - 1)` survives. The bound is a **representation-size** bound, not a bound on
> construction time.

Every affected interval that touches neither document end has length at least `L - 1`.

Proof. Take two consecutive regions with interiors `[rs_i, min(re_i,n) - L]` and
`[rs_{i+1}, min(re_{i+1},n) - L]`, where `rs`/`re` are the region bounds in this sequence's own
coordinates. The affected interval emitted between them is `[c, rs_{i+1})` where
`c <= min(re_i,n) - L + 1`, because the cursor is never advanced past `re_i - L + 1`. Hence its length
is at least `rs_{i+1} - (re_i - L + 1) = L - 1 + (rs_{i+1} - re_i) >= L - 1`, because regions are
sorted and disjoint, so `rs_{i+1} >= re_i`. Equality is attained when two regions touch (`rs_{i+1} =
re_i`): the starts `re_i - L + 1 .. re_i - 1` are `L - 1` starts whose windows cross the boundary, and
they are all affected. Only the head interval `[0, rs_1)` and the tail interval
`[min(re_r,n) - L + 1, n)` can be shorter. QED.

Therefore, for `L >= 2`, with `tail_i <= L - 1` and `p_mid <= A / (L - 1)`:

```
S = A + 2 * sum_i tail_i <= A + 2 * p_mid * (L - 1) + 2 * 2 * (L - 1) <= 3A + 4(L - 1)
```

The `p_mid * (L - 1)` term is at most `A`. The two end intervals contribute at most `L - 1` tail
symbols each, doubled by the signed tail pair, which is the `4(L - 1)`. For `L = 1` every tail is
empty, so `S = A` and the bound holds trivially. Note the inequality is now `<=`, not `<`, because the
`L - 1` case attains the middle term exactly.

What this does **not** say: it does not bound construction time. The build also pays the alignment
verification, the raw per-interval slice copies, the hashing and sorting of the cancellation table, and
the automaton construction over `S + 2q` symbols including separators. `algorithm.md` states those
separately, and the symbol counter in `sbc.py` measures none of them.

## Theorem (exactness)

For every phrase `P` with `1 <= |P| <= L`, the SBC structure returns `C_T'(P) - C_T(P)`.

Proof. Write `C_T(P) = C_T^c(P) + C_T^a(P)`, splitting starts into cancellable and affected. By Lemma 3,
`C_T^c(P) = C_T'^c(P)`. Hence the target equals `C_T'^a(P) - C_T^a(P)`.

Now unfold the structure. Let the surviving blocks be `B_1..B_q` with slices `X_j`, validity `v_j`,
weights `w_j`, and let `sym` be the concatenation with `SEP` between blocks. Since `SEP` is outside the
token alphabet, and structural symbols are only compared against phrase symbols, every occurrence of `P`
in `sym` lies entirely inside one block part, so

```
occ(P, sym) = sum_j (occ(P, X_j) + occ(P, X_j[v_j:]))
```

For the query state `q` reached by reading `P` from the initial state, `mass(q) = sum_{e in endpos(q)} w(e)`.
Each `e in endpos(q)` is an occurrence end of `P` inside `sym`, and the weight at `e` is `+w_j` in the `X_j`
part and `-w_j` in the tail part. Therefore

```
mass(q) = sum_j w_j * (occ(P, X_j) - occ(P, X_j[v_j:])) = sum_j w_j * (valid occurrences in X_j)
```

by Lemma 1. By Lemma 2 the valid occurrences of the blocks of `T` are exactly the affected starts of `T`
matching `P`, with weight `-1`, and those of `T'` are exactly the affected starts of `T'` matching `P`,
with weight `+1` (block weights are preserved by Lemma 4). Hence
`mass(q) = C_T'^a(P) - C_T^a(P) = C_T'(P) - C_T(P)`. QED.

## Boundary cases, each covered by the lemmas

- **Insertion at position 0 / deletion at the last token.** The affected set includes the truncated head or
  tail interval; `ell` is clipped at `n`, so all valid windows still fit (Lemma 2c).
- **Start beyond `n - L`.** Such a start has a truncated context. It is never cancellable (it fails
  `s + L <= b_i`), so it is affected. Its window fits in the slice by Lemma 2c, and shorter queries
  `m <= n - s` are counted while longer ones are excluded automatically, because the occurrence must fit
  inside `X`. No special case is needed.
- **Empty revision.** `n = 0` gives no regions on that side, `affected_intervals` returns `[]`, and the
  other side contributes its whole affected set. The result is `C_T'(P) - 0`.
- **Identical revisions.** The single region is the whole document, so all starts with `s + L <= n` cancel;
  the tail starts (truncated contexts) remain on both sides with opposite signs and equal `(tokens, valid)`
  keys, so Lemma 4 removes them and every answer is zero.
- **Full replacement.** No regions, so `p = 1` per side, `A = n + n'`, and the structure is the full signed
  window dictionary. Exact, and `S <= 3(n + n')` by Lemma 5.
- **Overlapping edit neighbourhoods.** Intervals absorb overlapping neighbourhoods by construction
  (Lemma 2a); a start cannot be in two intervals, so no window is counted twice.
- **Moved content.** Blocks do not depend on positional correspondence, only on text equality and sign, so a
  move is handled by the affected sets of both sequences, and equal text on both sides cancels through
  Lemma 4 when the whole slice and its validity agree.
- **Zero-count queries and longer-than-document phrases.** A failed walk returns `0`; a phrase longer than
  the slice cannot be found in it.
- **Composition.** For three revisions with exact alignments,
  `C_{T3}(P) - C_{T1}(P) = (C_{T2}(P) - C_{T1}(P)) + (C_{T3}(P) - C_{T2}(P))` holds pointwise, and the
  block lists add (concatenate then cancel). This identity is a consequence of subtraction and is **not**
  claimed as a novelty; it is tested only as a consistency property of the implementation.

## What is proved and what is only tested

Proved above: exactness for every verified alignment (maximal or not), every `1 <= |P| <= L`, and
every document length including zero; and the linear **representation-size** bound of the repaired
Lemma 5. Not proved: asymptotic speed claims (measured in Stage 2), total construction-time claims (the
recorded counter does not measure them), and serialized-size claims (measured, with formats and shared
dependencies disclosed). The size bound says nothing about the per-symbol constant that decides the
amortized cost, and that constant is what failed G6. Exactness does not depend on the
query distribution: no pruning, no aggregate-based elimination, and no assumption about the queried phrases
is used anywhere.
