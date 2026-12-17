# Item 3 — an exact optimisation algorithm for a restricted structural case

Status: **delivered for one phrase, with a proof and a machine check.** The technique is a
bounded-window dynamic program, which is standard. The general obligation family is a covering
problem and is **not** solved; that is stated in section 5.

## 1. The restricted case R1'

One phrase `P` with `m = |P| <= L`, any number of occurrences, one source `T` of length `n`.
The obligation family is `Q = {(P)}`.

This case is meaningful: it is the "certify the exact span set of one phrase" obligation, and
it already contains both the forcing condition and the blocking condition of Theorem 1.

## 2. Theorem 7 (exact minimum for R1')

Let

```
U      = ∪_{s ∈ Occ(P,T)} [s, s+m)          (forced positions, Theorem 5)
N      = [0, n-m] \ Occ(P,T)                (starts that need blocking)
B      = { s ∈ N : exists i ∈ U with s <= i < s+m and T[i] != P[i-s] }   (already blocked)
κ      = min { |X| : X ⊆ [0,n) \ U and every s ∈ N \ B is blocked by X }
```

where "`s` is blocked by `X`" means some `i ∈ X` has `s <= i < s+m` and `T[i] != P[i-s]`.
Then

```
μ(𝓛_pos, T, Q) = |U| + κ.
```

### Proof

**Lower bound.** Let `S` be sufficient. By Theorem 1(a), `U ⊆ S`. Write `S = U ∪ X` with
`X` disjoint from `U`. For every `s ∈ N \ B`, condition (b) needs a revealed mismatch; `U`
provides none by definition of `B`, so `X` must provide one. Hence `X` is a feasible choice
for `κ`, so `|X| >= κ` and `|S| >= |U| + κ`.

**Upper bound.** Let `X*` achieve `κ` and set `S = U ∪ X*`. Condition (a) holds because
`U ⊆ S`. Condition (b): for `s ∈ B` the witness is in `U`; for `s ∈ N \ B` the witness is in
`X*`; and `N` is exactly the set of non-occurrence starts. So `S` is sufficient by Theorem 1,
and `|S| = |U| + κ`. ∎

## 3. Computing κ exactly: the windowed dynamic program

Scan positions left to right. At the start of step `i`, the **active window** is the set of
starts `[i-m+1, i-1]`. The state is the subset of the active window that is already blocked.
The state is enough because of the following observation.

**Observation.** Position `i'` can block start `s` only if `s >= i'-m+1`. So a start
`s = i-m+1` can be blocked only by positions `i' <= i`. Once the scan passes position `i`,
start `i-m+1` can never be blocked again, and it must be blocked by then if it is in `N \ B`.

**Transition at step `i`.** From state `W` (blocked starts in `[i-m+1, i-1]`):

- *skip* `i`: the new blocked set is `W ∪ (B ∩ [i-m+1, i])`;
- *take* `i` (only if `i ∉ U`): the new blocked set is
  `W ∪ (B ∩ [i-m+1, i]) ∪ { s ∈ [i-m+1, i] ∩ N : T[i] != P[i-s] }`, at cost `+1`.

Then require `i-m+1 ∈ N \ B` to be blocked if `i-m+1` is a start, and drop starts below
`i-m+2` from the state.

**Correctness.** Every subset `X ⊆ [0,n) \ U` corresponds to a unique sequence of take/skip
decisions, and the DP explores all of them. The DP rejects exactly the sequences that leave
some `s ∈ N \ B` unblocked, because such an `s` is checked at step `s+m-1` and never again.
The DP minimises the number of takes, which is `|X|`. So the DP returns `κ`. ∎

**Complexity.** At most `2^m` states per position and `n` positions, so `O(n * 2^m)` time and
`O(2^m)` space. For a fixed phrase-length bound `L` this is linear in `n`; the exponential
factor is in `L`, not in `n`.

**Machine check.** `checks/run_checks.py` compares the DP against exhaustive minimisation over
all subsets on 1,416 instances with no occurrence and 1,764 instances with occurrences
allowed, for `n <= 7` and `m <= 3`, with zero disagreements. The check is exact and finite; it
does not prove the theorem, and the proof above is what carries it.

## 4. Why this is not a new algorithm

The DP is the standard exact method for covering a line with sets of bounded reach: the state
records which of the last `m` items are still uncovered, and the scan is left to right. The
same shape appears in interval covering, in bounded-lookahead parsing, and in the dynamic
programs for shortest common superstring with a bounded window. Nothing here is a new
technique, and `stage0-decision.md` counts that against the campaign.

What the theorem does add is the *reduction*: the evidence problem for one phrase is exactly
this covering problem, with the forced positions of Theorem 5 separated out. That reduction is
correct and checkable, but it is a reduction to a known problem, not a new problem.

## 5. The general case is not solved

For `q` phrases the state would have to record, for each phrase, which of its last `m_i` starts
are blocked. The state space becomes `2^{Σ m_i}`, which is exponential in the total phrase
length and not usable. And the underlying optimisation is a covering problem:

```
minimise |X|  subject to  every (P,s) with s ∉ Occ(P,T) is blocked by some i ∈ X,
```

with one set `K(i) = { (P,s) : s <= i < s+|P|, T[i] != P[i-s] }` per position. That is a set
cover with structured sets.

Two things are **not** claimed here:

- that this cover is NP-hard. The sets `K(i)` are translates of mismatch sets, which is a
  restricted family, and no reduction is proved. It is an open question in this report.
- that a polynomial algorithm exists. None is exhibited.

So item 3 is delivered for one phrase and is open for a general obligation family. That is the
honest boundary of this Stage 0 pass.
