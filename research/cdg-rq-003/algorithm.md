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
`q` the number of blocks that survive cancellation, `S` the number of symbols in the concatenated
string (`SEP` excluded), `V` the total length of the verified equal regions, and `m = |P|`.

Correction B4: the earlier version of this section gave one row for "construction time: `O(S)`
expected" and concluded that construction is linear in the document pair. That conflated two different
quantities: the **size of the representation** and the **time to build it**. They are separated below.

| quantity | SBC (F) | signed prefix trie (E) | materialized dictionary (D) |
|---|---|---|---|
| representation size (symbols) | `S = A + 2 * sum(tail_i)` | `A * L` | `A * L` |
| query time | `O(m)` | `O(m)` | `O(A)` |
| space of the built structure | `O(S)` | `O(A * L)` | `O(A * L)` |

**Proven size bound (repaired Lemma 5).** Every affected interval that does not touch a document end
has length at least `L - 1`, not `L`: two regions that touch leave the `L - 1` starts
`[re - L + 1, re)`, whose windows cross the boundary. With `p_mid <= A / (L - 1)` and
`tail_i <= L - 1`, for `L >= 2`:

```
S = A + 2 * sum(tail_i) <= A + 2 * p_mid * (L - 1) + 4 * (L - 1) <= 3A + 4(L - 1)
```

So `S = O(A + L)` and `S <= 3A + 4(L - 1)`. Since `A <= |T| + |T'|`, the **representation** is
`O(|T| + |T'| + L)`, including the worst case with no equal regions (`p = 1`, `A = |T| + |T'|`). This is
the structural property a per-context representation cannot have: it needs one entry per affected start
and `L` symbols each.

**Construction time is a different quantity, and it is not `O(S)`.** The build performs, in order:

| step | cost | counted by `sbc.py`'s symbol counter? |
|---|---|---|
| alignment re-verification of every region | `Theta(V)` token comparisons | no |
| raw slice copy per interval, `tuple(sequence[start:start+ell])` | `Theta(sum_i ell_i)`, and `sum_i ell_i <= A + p(L-1)` | no |
| hashing the raw blocks into the cancellation table | expected `Theta(sum_i ell_i)` | no |
| sorting the surviving blocks | `O(q log q * ell_max)` symbol comparisons in the worst case, where `ell_max` is the longest surviving block | no |
| concatenation of `S` symbols plus two separators per block | `Theta(S + 2q)` | yes, for the surviving part only |
| suffix-automaton construction | expected `Theta(S + 2q)` | no |
| weighted mass propagation | `Theta(S + 2q)` | no |
| serialization, inside the timed constructor | `Theta(states + transitions)` writes, plus `O(sum_s d_s log d_s)` to sort each state's transitions | no |

Two corrections to the earlier version of this table (correction C2):

- **The sort cost is not bounded by `L`.** A surviving block is one interval slice, and its length
  is `ell = min(stop + L - 1, n) - start`, which grows with the length of the affected interval, not
  with the supported query length. Only the *query* is bounded by `L`. So the tuple-comparison cost
  is `O(q log q * ell_max)`, and `ell_max` can be `Theta(n)`.
- **Serialization is part of the timed constructor.** `sbc.py` builds the automaton and calls
  `encode()` in the last two statements of `__init__`, and `encode()` sorts the transitions of every
  state. That step was missing from the earlier table.

So the build cost is the **sum of the components above**, with `ell_max`, `q`, `S` and the automaton
size as parameters. It is not a single `Theta` in `S`, and the proof of Lemma 5 bounds only `S`. A
per-context arm pays `Theta(A * L)` instead. The comparison is a real asymptotic difference in the
number of context symbols touched; it is **not** a proof of linear end-to-end construction time, and
this campaign does not claim one.

## Provisional originality: how the mechanism differs

- A signed trie, a signed n-gram dictionary, and a path-compressed radix trie all need one insertion or
  comparison of an `L`-token context per affected start, and they must record a per-context length or
  offset range so that a short context is not matched by a long query. SBC does neither: it processes each
  affected interval once, in `O(valid_i + L)` symbol operations, and it encodes validity as a second
  signed copy of the interval tail.
- **This distinction is provisional, not a proven novelty claim.** It rests on Stage 0 finding no
  published contract for exact bounded-length phrase-count differences over a signed discrepancy region
  (`prior-art.md`). Absence of a matching publication is not proof of algorithmic novelty. Each part of
  the mechanism is known: the alignment complement, subtractive counting of valid offsets, and weighted
  suffix-link aggregation are all prior art. What is not attributed to prior work here is the
  combination and the restricted signed support, and that is the most this document asserts.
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
