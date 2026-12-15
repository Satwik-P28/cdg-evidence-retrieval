# Definitions — CDG-RQ-006

All notation is fixed here. Later files use only these definitions.

## 1. Archive generations

An **archive generation** `g` is a finite document set `D_g` with `N = |D_g|` documents. Each
document `d` has a length `len_d >= 1` (token count) and a term frequency `f_td >= 0` for each
vocabulary term `t`. The **average length** is

```
Λ_g = (1/N) * Σ_{d ∈ D_g} len_d.
```

The **document frequency** of `t` is `df_t(g) = #{ d ∈ D_g : f_td >= 1 }`.

A **single-document replacement** removes one document `d*` from `D_g` and adds one document
`d+`, giving `D_{g+1}` with `|D_{g+1}| = N`. No other document changes. The documents in
`D_g ∩ D_{g+1}` are the **unchanged documents**; there are `N - 1` of them and their `len_d`
and `f_td` are the same in both generations.

## 2. Frozen scoring convention

For a query `Q` (a set of one or two distinct terms) the score of document `d` in generation
`g` is

```
s_g(d) = Σ_{t ∈ Q} w_g(t) * (k1+1) * f_td / ( f_td + k1 * (1 - b + b * len_d / Λ_g) )
```

with `k1 = 1.2`, `b = 0.75`. Write

```
c1 = k1 * (1 - b) = 0.3,    c2 = k1 * b = 0.9,
C_d(g) = c1 + c2 * len_d / Λ_g.
```

Then `s_g(d) = Σ_t w_g(t) * (k1+1) * f_td / (f_td + C_d(g))`. For a single term `t` define

```
B_t(d) = (k1+1) * f_td / (f_td + C_d(g)).
```

`B_t(d)` depends on the generation only through `Λ_g`. This is the structural fact the whole
record rests on.

**IDF.** `w_g(t)` is the clamped logarithmic IDF of the repository's FTS5-compatible
convention (scorer string `sqlite-fts5-unicode61-one-column-unweighted-bm25-prefix-k1=1.2-b=.75`):

```
w_g(t) = max( log( (N - df_t(g) + 0.5) / (df_t(g) + 0.5) ), 1e-6 ).
```

So `w_g(t) > 0` always. No upper clamp is used. If the lower clamp were a different positive
constant, every statement below still holds; only the value `1e-6` would change. If the clamp
were exactly `0`, the cancellation lemma of `proofs.md` would fail for the clamped term; that
case is excluded by the FTS5 convention and is recorded as a limit.

## 3. Ranking and tie-breaking

Documents are ordered by **score descending**. Ties are broken by **document id ascending**
(deterministic). Write `d1 ≺_g d2` when `d1` comes before `d2` in generation `g`:

```
d1 ≺_g d2  ⟺  ( s_g(d1) > s_g(d2) )  or  ( s_g(d1) = s_g(d2) and id(d1) < id(d2) ).
```

## 4. The target quantity

For unchanged documents `d1, d2`, call the pair **reversed** between `g` and `g+1` when
`d1 ≺_g d2` and `d2 ≺_{g+1} d1`, or the reverse. Define

```
I(g, g+1) = number of unordered pairs of unchanged documents that are reversed.
```

The trivial bound is `I(g, g+1) <= C(N-1, 2)`. The assignment's target is a tight,
nontrivial bound on `I(g, g+1)`, or a necessary-and-sufficient transition characterization
strictly stronger than independent score intervals.

## 5. Independent score intervals

The **interval bound** for a generation step is: if `|s_{g+1}(d) - s_g(d)| <= δ_d` for every
unchanged `d`, then a reversed pair must satisfy
`|s_g(d1) - s_g(d2)| <= δ_{d1} + δ_{d2}`. This is a necessary condition only, so it returns a
**superset** of the reversed pairs. It is the standard score-bound device used by WAND and
MaxScore. `reduction-audit.md` compares every exact condition in this record against it.

## 6. Out of scope

- Queries with three or more terms; queries with repeated terms; phrase and prefix queries.
- Insertion or deletion (which change `N`), and multi-document replacement.
- Changed document identities; only the replaced pair leaves the pair count.
- Any timing measurement, external corpus, or production change.
- Any reopening of SBC, attractor repair or minimum evidence representation research
  (CDG-RQ-003, RQ-004, RQ-005).
