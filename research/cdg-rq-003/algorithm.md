# Algorithm: alignment-aware signed boundary cancellation (SBC)

## Problem reduced to a signed multiset

Let `T` (old) and `T'` (new) be token sequences with a verified alignment: regions
`(a_i, b_i, v_i)` with `a_i < b_i`, strictly increasing, and `T[a_i:b_i] == T'[v_i:v_i+b_i-a_i]`.
Fix the maximum phrase length `L`.

For a sequence `U` of length `n`, a start `s` is **cancellable** iff some region has
`rs <= s` and `s + L <= re`. A start that is not cancellable is **affected**.

The cancellable starts of `T` and `T'` are in bijection (`s <-> v_i + s - a_i`), and the bijection
preserves every window of length `1..L` (see `correctness-proof.md`, Lemma 3). Therefore

```
C_T'(P) - C_T(P) = (affected starts of T' matching P) - (affected starts of T matching P)
```

for every phrase `P` with `1 <= |P| <= L`. The whole problem is now a signed count over affected starts.

## Construction

The affected starts are **not enumerated one by one**. They are the complement, inside `[0, n)`, of the
region interiors `[rs, re - L]`, so they form a small number `p` of maximal intervals. Every interval has
length at least `L` except the two that touch a document end.

For an interval `[a, b)` of a sequence `U`, with sign `g`:

```
valid = b - a                               # number of affected starts here
ell   = min(b + L - 1, n) - a               # slice covering every L-window (truncated at n)
X     = U[a : a + ell]                      # one slice, materialized once
Y     = X[valid:]                           # tail of at most L-1 tokens
```

`X` is stored once. The tail `Y` is stored as a **signed copy**: `+g` over `X`, `-g` over `Y`.
With that pair, the number of occurrences of `P` at valid offsets is exactly
`occ(P, X) - occ(P, Y)` (Lemma 1), so no per-context length marker, offset range or validity bit is
needed.

Blocks `(X, valid, g)` are then **cancelled before any query**: equal `(token tuple, valid)` pairs with
opposite signs are combined, and a net weight of zero is dropped. This is sound because two equal blocks
contribute the same integer to every phrase length (Lemma 4).

## Prefix aggregation across phrase lengths

All surviving blocks are concatenated, separated by one symbol `SEP` that is outside the token alphabet,
and one weight `w(e)` is attached to each position (`+g` in a slice, `-g` in its tail). A suffix
automaton is built over that string, and each state receives

```
mass(q) = sum of w(e) over all end positions e in endpos(q)
```

computed by the standard decreasing-`len` suffix-link propagation. Then a query is one walk:

```
delta(P): q = init; for c in P: q = next(q, c), fail -> 0; return mass(q)
```

`SEP` never occurs in a phrase, so no occurrence and no query walk can cross a block boundary.

## Pseudocode

```
build(T, T', regions, L):
    blocks <- []
    for (U, g) in ((T, -1), (T', +1)):
        ranges <- [(a_i, b_i)] or [(v_i, v_i + b_i - a_i)]
        for [a, b) in affected_intervals(|U|, ranges, L):
            valid <- b - a
            ell   <- min(b + L - 1, |U|) - a
            blocks.append((U[a : a + ell], valid, g))
    blocks <- cancel(blocks)                 # (tokens, valid) -> net weight; drop zeros
    sym <- []; wt <- []
    for (X, valid, w) in blocks:
        sym += X;            wt += [w]  * |X|;  sym += [SEP]; wt += [0]
        Y <- X[valid:]
        if Y: sym += Y;      wt += [-w] * |Y|;  sym += [SEP]; wt += [0]
    sam <- suffix_automaton(sym)
    propagate_mass(sam, wt)                  # decreasing len order over suffix links
    return sam

affected_intervals(n, ranges, L):
    out <- []; cur <- 0
    for (rs, re) in ranges (increasing):
        hi <- re - L                         # last cancellable start of this region
        if hi < rs: continue                 # region shorter than L: no cancellable start
        if rs > cur: out.append((cur, rs))
        cur <- max(cur, hi + 1)
    if cur < n: out.append((cur, n))
    return out

query(P):
    require 1 <= |P| <= L
    q <- init
    for c in P:
        q <- sam.next(q, c); if q is None: return 0
    return sam.mass(q)
```

## Complexity

Let `A` be the number of affected starts over both sequences, `p` the number of affected intervals,
`S` the number of symbols in the concatenated string (`SEP` excluded), and `m = |P|`.

| quantity | SBC (F) | signed prefix trie (E) | materialized dictionary (D) |
|---|---|---|---|
| materialized context tokens | `S = A + 2 * sum(tail_i)` | `A * L` | `A * L` |
| construction time | `O(S)` expected | `O(A * L)` | `O(A * L)` |
| query time | `O(m)` | `O(m)` | `O(A)` |
| space | `O(S)` | `O(A * L)` | `O(A * L)` |

**Proven bound (Lemma 5).** Every affected interval that does not touch a document end has length at
least `L`, because consecutive region interiors are separated by at least `L` (an adjacent pair of regions
leaves the gap `[re - L + 1, re)`, a gap of `g` tokens leaves `L + g`). At most two intervals touch an
end. Since `tail_i <= L - 1`:

```
S = A + 2 * sum(tail_i) <= A + 2 * (A / L) * (L - 1) + 4 * (L - 1) < 3A + 4(L - 1)
```

So `S = O(A + L)` and `S <= 3A + 4(L - 1)`. Since `A <= |T| + |T'|`, construction is linear in the
document pair even in the worst case (no equal regions: `p = 1`, `A = |T| + |T'|`, `S = O(|T| + |T'|)`).
This is the structural property that a per-context representation cannot have: it needs one entry per
affected start and `L` symbols each.

## Why this is not a signed trie and not a differential substring index

- A signed trie, a signed n-gram dictionary, and a path-compressed radix trie all need one insertion or
  comparison of an `L`-token context per affected start, and they must record a per-context length or
  offset range so that a short context is not matched by a long query. SBC does neither: it processes each
  affected interval once, in `O(valid_i + L)` symbol operations, and it encodes validity as a second
  signed copy of the interval tail.
- A relative suffix tree, a dynamic r-index, a dynamic RLZ index, and Navarro's edit-parameterized
  document-listing index all index the *whole* string (or the document collection) and answer
  count/locate/list/top-k for one revision. SBC indexes only the discrepancy support of one revision
  pair, carries a sign instead of a revision label, and answers only the difference contract. That
  restricted support is sound exactly because the contract is a difference; it is not sound for absolute
  per-revision counts, and the report says so.
- The weighted endpos propagation is textbook (Sadakane-style weighted subtree aggregation) and is
  explicitly **not** claimed.

## Limitations stated up front

- The representation answers only `1 <= |P| <= L`, as contracted. Longer phrases are rejected, not
  approximated.
- Cancellation only removes contributions that are equal for *all* supported phrase lengths. A zero
  aggregate at some node never prunes descendants, because a zero sum can hide non-zero longer phrases
  (e.g. contexts `ab`, `ac` with `+1, -1` and `abc`, `acd` with `+1, -1`). No pruning is performed
  anywhere, which is why exactness does not depend on the query set.
- Serialized bytes of an SBC automaton are not obviously smaller than a path-compressed trie; that is
  measured, not assumed (arm E2 in `baselines.py`).
