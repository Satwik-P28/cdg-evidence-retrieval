# R236 — query-output-sensitive occurrence projection

Hypothesis H3 (R233): projecting one term's occurrences at one revision costs

    O(a log I + a + e + o)

in the anchor occurrence count `a`, the number of intervals `I` in the composed map, the
exception count `e` and the output count `o` — and **not** in the document length `L`.

This round does three things: it states the algorithm and its bound precisely, it validates
the bound on the real corpus, and it validates the *independence from `L`* with a
length-controlled construction where `a` and `o` are held fixed while `L` grows 1000×.

## 1. The projection, exactly

For a term `t`, an anchor revision `b` and a target revision `s > b`:

```
map(b→s)      = compose of step maps, a strictly monotone interval list [(a_i, n_i, c_i)]
                sorted by a_i, with child ranges [c_i, c_i+n_i) disjoint
anchor(t, b)  = the stored anchor list of t at b            (a = |anchor|)
exc(t, s)     = absolute positions of t in revisions with no anchor image (e = |exc|)

for p in anchor(t,b):                       # a iterations
    j = bisect_right(starts, p) - 1          # O(log I)
    if a_j <= p < a_j + n_j:
        out.append(c_j + (p - a_j))
out = merge_sorted(out, exc(t,s))            # O(a + e)
return out                                   # o = |out|, o <= a + e
```

Three things follow directly and are **not** claims about document length:

1. No token of the target document is read. The only document-dependent quantities are the
   stored anchor list and the stored map.
2. `I` enters only through the bisection. When a map is cached, its `starts` array is
   precomputed once, so the per-occurrence cost is a bisection over a cached list.
3. Deleted anchor occurrences cost one bisection and produce nothing, so a term whose
   occurrences were all deleted is `O(a log I)` with `o = 0` — output-sensitive in the
   degenerate direction too.

The bound is conditional on the alignment assumption (equal blocks are disjoint and
order-preserving), which is what makes the image a sorted set of distinct positions and
makes `merge_sorted` legal. Under non-monotone reuse the duplicated occurrences simply do
not appear in the image and are stored as exceptions, which keeps exactness and moves the
cost into `e` (§4 of `FORMAL_GUARANTEES.md`).

## 2. Validation on the real corpus

`experiments/round-236/outsensitive.py`, AP, layout `SL16`, one term with a long anchor
list, one cell per document at its deepest revision, 60 repetitions per cell, warm cache so
the timed region is the projection and not the frame or map decode. 120 cells.

| quantity | value |
|---|---|
| Spearman(time, `L`) | 0.758 |
| Spearman(time, `a + e`) | 0.732 |
| Spearman(time, `I`) | 0.053 |
| median length, longest vs shortest decile | 4.98× |
| µs per returned occurrence, short-document decile | 0.449 |
| µs per returned occurrence, long-document decile | 0.186 |
| per-call time, median / min / max | 10.48 µs / 5.37 µs / 37.02 µs |

The correlation with `L` is high, and it is **not** evidence against the bound: in a real
corpus `a` grows with `L` (a longer document contains more occurrences of the same term),
so `L` and `a` are confounded and the correlation with `a + e` is the same size. The
discriminating statistic is the per-occurrence cost, which *falls* by 2.4× from the
short-document decile to the long-document decile — the fixed per-call overhead is being
amortised, not a per-token scan. `I` is uncorrelated with time, as the bisection predicts.

This test cannot settle the question, so the next one is constructed to.

## 3. Length-controlled test: fixed occurrences, 1000× the document

`experiments/round-236/lengthscale.py`. Every document contains the probe term exactly
twice near the start, is padded to 100 / 1,000 / 10,000 / 100,000 tokens from a fixed
50-word vocabulary, and has exactly two revisions with a single replacement near the *end*
(so the map has few intervals and the anchor count is 2 in every cell).

| `L` | `a` | `o` | median µs | IQR µs |
|---|---|---|---|---|
| 100 | 2 | 3 | 4.57 | 4.54–4.63 |
| 1,000 | 2 | 3 | 4.74 | 4.71–4.80 |
| 10,000 | 2 | 3 | 4.83 | 4.78–4.89 |
| 100,000 | 2 | 3 | 4.84 | 4.81–4.89 |

`L` grows 1000×, time grows 1.06×. The projection is output-sensitive in the stated
parameters and independent of document length on this construction.

Two honest qualifications:

* 4.8 µs at 100,000 tokens is *reader-call* time (block and map cached). It is not the
  end-to-end query cost; that is in the R235 report.
* The test is synthetic and adversarial in construction, which is what isolates the
  asymptotic claim; it is not a dataset result and is not counted as generalization
  evidence.

## 4. What this does *not* deliver

The brief also asks for shared projection geometry across the terms of one phrase
(one map traversal for all terms), and for interval trees / rank-select alternatives. Those
were **specified but not implemented**, and the R235 per-family measurement says exactly
why they matter: the residual latency gap to the compact control is concentrated in
multi-term queries (`long_phrase`: 6.18× the control's median, against 1.66× for unigrams).
Each term independently re-descends the same map; sharing that traversal across the terms of
one phrase is the concrete next optimisation (recorded as the first item in
`FUTURE_PUBLICATION_BRIEF.md`), and it is not claimed here.

## 5. Verdict

H3 is **supported as a conditional complexity statement and empirically for `L`-independence**,
and it explains, rather than hides, the R235 residual: the projection's cost is linear in the
occurrences it must produce (`a + e`), and a compact positional index does not pay that
linear cost at query time because it stored the output in advance. The projection trades
query-time work for persistent bytes. That is the trade-off the sprint establishes.
