# FINAL_CORRECTNESS_ARGUMENTS

## Definitions

For a document with token sequences `T_s` per revision `s = 0..L`, the oracle position list
of term `t` at revision `s` is `P(t,s) = {p : T_s[p] = t}`, sorted.

An *alignment* of `(T_{s-1}, T_s)` is the difflib opcode list; its equal blocks
`(i1, j1, n)` satisfy `T_{s-1}[i1+k] = T_s[j1+k]` for `0 ≤ k < n`, the blocks are disjoint,
and both `i1` and `j1` are strictly increasing across blocks (monotone, order preserving).

A *step map* is `M_s = {(i1, n, j1)}`; its image is
`M(p) = j1 + (p − i1)` if some block contains `p`, else undefined.

A *composed map* `M_{a→s}` is `M_s ∘ … ∘ M_{a+1}` restricted to anchor coordinates.

## Lemma 1 (survival)

If `M(p) = q` then `T_{s-1}[p] = T_s[q]`, because `q` lies inside the equal block that
contains `p`. Therefore projecting a term's anchor occurrences never changes the term.

## Lemma 2 (image is a subset, and injective)

For any `S ⊆ P(t, a)`, `{M_{a→s}(p) : p ∈ S, defined} ⊆ P(t, s)`: apply Lemma 1 once per
step. Injectivity follows from strict monotonicity of block starts: distinct anchor
positions map to distinct child positions, so no occurrence is double counted.

## Lemma 3 (exactness by complement)

Define `C_{a→s} = ⋃ { [j1, j1+n) }` over the composed blocks — the child positions covered
by surviving anchor tokens. Then

`P(t, s) = image(M_{a→s}, P(t, a)) ⊎ {q ∈ P(t, s) : q ∉ C_{a→s}}`

where `⊎` is a disjoint union: the left side is exactly the surviving occurrences (Lemmas 1–2)
and the right side is, by definition, every occurrence that no surviving anchor token covers.
The union is disjoint because the right side is the complement of the cover. This is the
implementation: `image(map, anchor_list) ∪ uncovered(cover, child_list)`.

## Lemma 4 (sequential form)

For the per-step variant, `P(t, s) = M_s(P(t, s−1)) ⊎ {q ∈ P(t, s) : q ∈ inserted ranges_s}`,
applying the step inductively. The implementation applies exceptions at every intermediate
step, not only the last; omitting the intermediate application is a real bug the test
`test_projection_exact[8-P2]` catches (249 mismatches before the fix).

## Composition

`compose(M1, M2)` splits `M1`'s intervals at `M2`'s boundaries. Where `M2` has a deletion,
the corresponding anchor positions are dropped; where `M2` inserts, those child positions are
not in the composition's cover and become exceptions. Verified against sequential replay on
every `synth.adversarial_pairs()` case plus 40 random three-revision sequences (`cases > 200`
assertion).

## Assumptions and their violation

1. **Monotone alignment.** Non-monotone reuse (the same fragment copied to two child places)
   cannot be represented by an interval map. It is handled *exactly* by treating the second
   copy as an insertion — the cover does not include it, so it is an exception. Test:
   `test_nonmonotone_reuse_becomes_an_exception`.
2. **Contiguous revisions.** `build` raises on a document whose revision ids are not
   `0..L`; no silent gap handling.
3. **Integer safety.** All offsets are non-negative varints; a wrap is impossible in CPython
   integers, and malformed input is rejected (below) rather than wrapped.

## Rejection of corrupted metadata (tested)

* Map decode raises `ValueError` on: overlapping anchor intervals, an interval past the
  declared child length, trailing bytes, truncation.
* Exception decode raises `ValueError` on: non-ascending positions, truncation.
* A zstd frame that is truncated or corrupt is converted to `ValueError` rather than leaking
  a backend exception.
* `test_corrupt_alignment_metadata_is_rejected` and
  `test_truncated_exception_record_is_rejected` overwrite a stored blob in the archive and
  assert the read fails instead of returning a wrong list.

## Empirical verification boundary

* Adversarial corpus: 4,602 (term, revision) checks, 0 diffs, 0 unsorted, both arms, K ∈ {1,2,8}.
* AP: all 13,180 terms × 685 revisions through the cached verifier, 0 diffs.
* Flask: same procedure, 0 diffs.
* Phrase counts: 696 instances × 2 corpora, parity 0, false negatives 0.
* Not verified: non-monotone alignment produced by a *different* matcher (only difflib was
  used); documents with revision gaps (rejected at build); append behaviour of the projection
  format (unmeasured).
