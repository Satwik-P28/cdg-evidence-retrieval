# Final algorithm specification

Scope: the representation and execution paths actually implemented and measured in
R235/R236, with the constants used. Everything here is implemented in
`experiments/round-235/slice.py`; nothing here is aspirational unless it says so.

## 1. Stored representation

An archive is a SQLite file with the following objects. `K` = checkpoint stride (8 in every
measurement).

| object | key | payload | notes |
|---|---|---|---|
| `dict` | term id | token bytes, df | vocabulary mapping; 13,180 terms / 93,687 B on AP |
| `docs` | doc id | last revision index | |
| `xmap` | (doc, revision) | zstd of `enc_map`: `n, child_len, (Δa, Δb, n_i)*` | one composed monotone interval map per non-anchor revision; 550 rows / 22,828 B on AP |
| `pexc` | term id | zstd of `enc_exc`: per (doc, revision) the absolute positions with no anchor image | term-major; 8,338 rows / 382,669 B |
| `anc` | block id | zstd of `enc_block`: per term `Δterm, n_entries, (Δdoc, base, n_pos, Δpos*)` | **new in R235**; block id = `term // k`; 805 rows / 222,774 B at k=16 |
| `ckpt` | (doc, base) | zstd of `encode_vector` (term-major deltas per document) | only for layout `PB`, the R224 shape |
| `canchor` | (doc, base) | header `(n, (term, offset, count)*)` + raw 2/4-byte LE positions | only for layout `SC` |

Anchor revisions are the revisions with `seq % K == 0`. There is no term directory: the
block of a term is `term // k`, which is why the layout has no per-term offset table. For
`SC` the in-row directory is the price of true byte-slice random access.

Invariants (checked at build and at decode):

1. `xmap` intervals are strictly monotone in the parent coordinate and their child ranges
   are disjoint and inside `child_len`.
2. Block entries are `(doc, base)`-ascending; positions inside an entry are strictly
   ascending; a block's terms are within `[blk·k, blk·k + k)`.
3. `SC` offsets are contiguous from the end of the header and `header_end + Σ width·count`
   equals the row length.
4. Every revision of a document is stored; a document's revisions are contiguous from 0.
5. Nothing in the archive depends on a revision later than the one it describes
   (asserted by the prefix-equality test).

## 2. Build

```
tokenise every revision -> ids[(doc,seq)]            (difflib-based alignment, monotone)
by_rev  = positions by (doc, rev)
xf      = step maps between consecutive revisions
for each document, ascending revision:
    if seq % K == 0:  anchor(seq); composed = identity(len(ids))
    else:
        composed = compose(composed, step(seq))       # anchor -> seq in one map
        write xmap[(doc,seq)] = enc_map(composed)
        for term, positions in by_rev[(doc,seq)]:
            add = positions outside the composed cover
            if add: pexc[term][doc][seq] = add
group anchors by term, sort entries by (doc, base)
for blk in range(ceil(|V| / k)):
    groups = [(t, entries[t]) for t in block if entries[t]]
    write anc[blk] = zstd(enc_block(groups))
```

Cost: one alignment pass per consecutive revision pair, one composition per revision, one
coverage test per (term, revision). Measured build time on AP (685 revisions, 120 docs,
13,180 terms): about 8 s per archive, plus about 17 s for a full 9,028,300-cell
verification.

## 3. Query execution

```
positions(term t, keys {(doc, rev)}):
    tid = dict[t]; if absent -> {}
    exc = decode(pexc[tid])                     # 1 frame, ~46 B mean
    memo = {}
    for (doc, seq) in keys:
        base = seq - seq % K
        a = anchor_positions(tid, doc, base, memo)
            PB:        decode(ckpt[doc,base])[tid]        # whole document vector
            SL:        decode(anc[tid//k])[tid][doc][base]  # one block, memoised per call
            SC:        slice(canchor[doc,base], tid)         # raw row, one list
        if seq == base:
            out[(doc,seq)] = a
        elif a:                                  # empty anchor => empty image, no map read
            (iv, starts) = decode(xmap[doc,seq])
            pos = image(starts, iv, a)           # one bisection per anchor occurrence
            pos = merge_sorted(pos, exc.get(doc,{}).get(seq, []))
            out[(doc,seq)] = pos
    return out
```

Phrase counting is the intersection of the projected term lists, unchanged from R224:
`count_phrase(ids, keys)` counts positions `p` with `p+i+1` present in list `i+1` for every
`i`, so overlapping occurrences are counted (a phrase can overlap itself).

Complexity per term: `O(a log I + a + e + o)` where `a` = anchor occurrences over the
requested keys, `I` = intervals in the maps used, `e` = exception positions, `o` = output.
Memory: one frame plus one map per distinct (doc, revision), all charged to the shared
byte-bounded LRU.

Cache keys and charges (unchanged from R219 where the object type existed):

| object | key | charge |
|---|---|---|
| anchor block (`SL`) | `("sblk", blk)` | `64 + 8·positions + 72·lists` |
| raw anchor row (`SC`) | `("scanch", doc, base)` | `64 + len(row)` |
| document vector (`PB`) | `("pckpt", doc, base)` | `K_charge_vector` |
| map | `("pmap", doc, seq)` | `64 + 16·intervals` |
| exceptions | `("pexc", term)` | `64 + 8·positions` |

## 4. Parameters and how they were fixed

* `K = 8`: R219/R224's choice, retained so the comparison isolates the anchor layout.
* `k` (terms per frame) was **swept, not tuned**: 1, 4, 16, 64. `k=16` minimises latency at
  4 MiB; `k=64` minimises bytes; `k=1` maximises isolation. The sweep is the result, not a
  parameter search on the evaluation set — it is reported in full, including the losing
  points.
* Nothing else is configurable.

## 5. Explicitly out of scope in this specification

* No native codec, no SIMD, no rank/select structure for the map (`bisect` over a list).
* No admission algorithm: the choice of `k` is made offline from the measured curve, not
  certified per dependency at construction time (R237 §3).
* No phrase-level correction path (R238), no cross-layer sharing beyond the map (R239), no
  optimiser over decision units (R240).
* No append/compaction path was added; the archive is built in one pass, and the existing
  R137/R145 transactional append applies only to the non-projection archives.
