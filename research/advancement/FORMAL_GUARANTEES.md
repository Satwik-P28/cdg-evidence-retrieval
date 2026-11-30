# Formal guarantees, assumptions and counterexamples

Everything below is either (i) a construction invariant with a short proof, (ii) a
conditional statement with its assumptions named, or (iii) a finite measurement. Nothing is
claimed as a theorem on the strength of experiments.

## Definitions

Let `T_d,s` be the token-id sequence of document `d` at revision `s`, `pos(t, d, s)` the
ascending list of positions of term `t` in `T_d,s`, `K` the checkpoint stride,
`b(s) = s − (s mod K)` the anchor of `s`, and for `s > b` let `step_i` be the alignment
between `T_{d,i−1}` and `T_{d,i}` restricted to equal blocks. Define

* `M_{b→s} = compose(step_{b+1}, …, step_s)`, a monotone interval list `(a_i, n_i, c_i)`
  meaning "parent positions `[a_i, a_i+n_i)` map to child positions starting at `c_i`",
* `img(M, P) = { c_i + (p − a_i) : p ∈ P, a_i ≤ p < a_i + n_i }`,
* `exc(t, d, s) = pos(t,d,s) \ img(M_{b(s)→s}, pos(t,d,b(s)))`.

## Lemma 1 (interval map soundness)

**Statement.** If every `step_i` is derived from a `difflib` opcode sequence, then every
`step_i` (and therefore every composition) is strictly monotone in the parent coordinate,
has strictly disjoint child ranges, and `img` is injective on parent positions.

**Proof.** A `difflib` opcode sequence partitions the parent and the child into
non-overlapping segments; the equal blocks are the segments tagged `equal`, so their parent
intervals are disjoint and ascending, and their child intervals are disjoint and ascending
(they are consecutive slices of the child). `compose` (R224 `compose`) walks `m1` in order
and splits at `m2`'s boundaries, so the result inherits both properties. Injectivity follows
because each parent position lies in at most one interval and the offset is constant within
an interval. ∎

This is a construction guarantee, not a research contribution.

## Lemma 2 (exact projection)

**Statement.** For any `s`, `t`, `d`:
`pos(t,d,s) = img(M_{b(s)→s}, pos(t,d,b(s))) ⊎ exc(t,d,s)` as sets, and the reconstruction in
§3 of the algorithm specification returns that set sorted and duplicate-free.

**Proof.** `exc` is defined as the set difference, so the union is `pos(t,d,s)` by
construction. The image is a set of distinct positions (Lemma 1), and the stored exceptions
are exactly the complement, so the two are disjoint: the union is `⊎`. The image is ascending
because `M` is monotone in the parent coordinate *and* in the child coordinate (disjoint
child ranges in ascending order), so iterating `pos(t,d,b(s))` in ascending order yields
ascending child positions; `merge_sorted` of two ascending lists is ascending and
duplicate-free. ∎

**Consequence and honest scope.** Lemma 2 is exact *because* the exceptions are stored, i.e.
the compression is total-but-uninformative: any failure of the alignment becomes exception
bytes, never an error. The measurable question is therefore never exactness but the size of
`exc`, which is 144,108 positions on AP against 92,465 anchor positions — 61% overhead over
the anchor set, and the reason the archive is 19% and not 60% smaller than the control.

## Lemma 3 (non-monotone reuse is safe)

**Statement.** If a fragment is copied to a second location (non-monotone reuse), the copy is
not in `img`, is stored in `exc`, and Lemma 2 still holds.

**Proof.** `difflib` would represent the copy as an `insert` (or as an `equal` block only for
one of the two occurrences); positions in an inserted region have no parent image, so they
are not in `img`, and `exc` captures them by definition. Lemma 2 needs only disjointness and
ascendingness, which hold. ∎

Test: `test_nonmonotone_reuse_becomes_an_exception` (R224) and the duplicated-fragment case
in R235's synthetic corpus.

## Lemma 4 (block partitioning preserves exactness)

**Statement.** For any block size `k`, `SL` returns exactly the same positions as `PB` on the
same corpus and checkpoint stride.

**Proof.** The block layout is a permutation of the same `(term, doc, base) → positions`
mapping into containers; the decode is a bijection onto that mapping, and the query path
after the anchor read is identical code. `test_layouts_return_identical_positions` checks the
mapping on the synthetic corpus for every (term, revision), and `verify_all` checks each
layout independently against the token-stream oracle on both real corpora (9,028,300 and
930,657 cells, 0 diffs). ∎

## Proposition 5 (conditional complexity) — conditional on the alignment assumption

**Statement.** One term query over `n` keys costs `O(a log I + a + e + o)` time and
`O(F + I)` space, where `a` is the number of anchor occurrences over the requested keys,
`I` the maximum interval count of any map used, `e` the exception positions, `o` the output
size, and `F` the size of one frame. It does not depend on `|T_d,s|`.

**Proof sketch.** The per-key work is: one bisection per anchor occurrence into a cached
`starts` array (`O(log I)`), one linear merge (`O(a_k + e_k)`), and no other traversal of
the document. The frame read is `O(F)` compressed bytes. Summing over keys gives the bound.
∎

**Assumptions.** (i) the alignment is monotone with disjoint equal blocks (Lemma 1);
(ii) the map and its `starts` are available from the cache or are paid once per key;
(iii) exceptions are sorted at build time (they are). If (ii) is dropped the term costs
`O(n·F)` — which is exactly what the zero-cache measurements show for `PB` (169 kB × 1 frame
per document) and why R235 memoises blocks per term call.

**Empirical support, not proof.** Length-controlled test: `a = 2`, `o = 3`, `e = 1`,
`L ∈ {100, 1e3, 1e4, 1e5}` → 4.57, 4.74, 4.83, 4.84 µs (1.06× for 1000× length). This is one
corpus of four documents; it supports the statement and does not establish it.

## Proposition 6 (source reconstruction contract) — inherited, not re-proven here

The source archive's dependency chain is depth-bounded and replay-bounded per the R184/R219
contracts; this sprint does not modify it and does not re-derive its bounds. The projection
adds a *second* dependency edge (anchor → map → term list) whose depth is 2 and whose replay
length is ≤ 1 at `K = 8`; these are counted by the reader and reported in R237.

## Termination and acyclicity

The dependency graph of the archive is a DAG with edges revision → anchor (strictly earlier
sequel index), revision → step maps (strictly earlier), term list → block (same term id), and
no edge ever points from a revision to a later one. Depth is therefore finite and bounded by
`1 + (number of composed steps)`, which at `K = 8` is 1 for `SL`/`PB` (single composed map)
and `K−1` for the R224 `P2` replay layout. The prefix-equality test
(`test_no_future_information`) is the empirical check that no later revision influences an
earlier answer: an archive built from a two-revision prefix answers identically to the full
archive for those two revisions.

## Counterexamples and failure modes (measured or constructed)

| situation | behaviour | evidence |
|---|---|---|
| empty anchor list | image is empty, map is not read; answer = exceptions only | correct by construction; `test_every_layout_is_exact` |
| non-monotone reuse | copy is an exception | R224 test; R235 synthetic corpus |
| corrupt/truncated frame | `ValueError`, never a wrong answer | `test_corrupt_block_is_rejected`, `test_corrupt_document_anchor_is_rejected` |
| duplicate anchor entry | rejected at decode | `test_block_rejects_duplicate_anchor_and_unsorted_positions` |
| position past the recorded width (`SC`) | build raises | `enc_doc_anchor` |
| term id outside any built block | block exists but is empty for that term → `{}`; directory-coverage test asserts every block's terms are in `[blk·k, blk·k+k)` | `test_block_directory_covers_every_term_...` |
| one anchor list decoded twice per evidence call | possible if the caller drops the memo; the contract then degrades to `O(n·F)` | measured in R235 §5 pre-fix value (1.17 MB per term) |

## What is *not* guaranteed

* No bound on `e` in terms of edit distance: the exception volume is measured, not bounded.
* No sublinear guarantee in the number of requested keys: a phrase over the whole active set
  is `O(n)` anchors.
* No optimality or approximation guarantee for the choice of `k` (it is swept).
* No claim that the bound holds for a different tokenizer, alignment algorithm or checkpoint
  stride without re-measurement.
