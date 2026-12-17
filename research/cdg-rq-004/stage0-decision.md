# Stage 0 decision — CDG-RQ-004

## Decision: KILL

The formulation is well posed and the four requested items can each be answered. But every
answer lands on a known result, and no new mathematical statement survived the prior-art
attack. Under the assignment's own rule — terminate before implementation if the formulation
reduces to an existing standard problem without a new theorem or algorithm — this line stops
here.

This is a Stage 0 kill. No implementation was started, no benchmark was run, no corpus was
touched, and no existing code path was changed.

## What was delivered, and what each item turned out to be

| item | delivered? | what it actually is | new? |
|---|---|---|---|
| 1. equivalence characterization | yes, proved and machine-checked | a certificate characterization: occurrences must be fully revealed, non-occurrences need one revealed mismatch (`01-equivalence.md`, Theorem 1) | no: this is the standard certificate-complexity view of a function, in the certifying-algorithms tradition |
| 2. lower bound | partly | counting bound (tight only for literal evidence), forced-occurrence bound, independence bound (`02-lower-bound.md`, Theorems 4–6) | no: standard counting and adversary bounds; no tight bound obtained |
| 3. exact algorithm for a restricted case | yes, proved and machine-checked | a bounded-window covering DP for one phrase, `O(n · 2^L)` (`03-exact-algorithm.md`, Theorem 7) | no: standard technique for bounded-reach covering |
| 4. greedy counterexample | yes, explicit and verified | `T = aabaaaa`, `P = bbb`: greedy 3, optimum 2 (`04-greedy-counterexample.md`) | no: the classic set-cover greedy gap |

## Why KILL, in order of weight

1. **The exact optimisation is a covering problem.** For a general obligation family the
   minimum evidence is a set cover over the position sets `K(i)`, plus the forced positions.
   That is the reduction the assignment asked to look for, and it is in
   `prior-art-attack.md` section 5.
2. **The one non-reducible object is excluded.** The joint two-revision language is the only
   part that is not plain certificate complexity, because a revealed position on one revision
   can certify a position on the other (`02-lower-bound.md`, Remark 7). That object is
   alignment-aware shared evidence, which is the territory of the closed SBC line, and the
   assignment forbids reopening it. So the live part of the problem is out of scope by
   instruction, and the in-scope part is known.
3. **The formulation is language-dependent.** Change the evidence language from positions to
   grammars and the problem becomes smallest-grammar minimisation, which is NP-hard and hard
   to approximate. Change the contract from "answer queries" to "reconstruct both revisions"
   and it becomes relative compression. A research object whose difficulty is set by an
   arbitrary choice of evidence language is not a stable object.
4. **No tight lower bound was obtained.** The best proved bound and the exact optimum already
   differ on the smallest counterexample (independence bound 1, optimum 2). Item 2 was the
   place where a genuinely new theorem could have lived, and it is not there.
5. **The decoder cost constraint was never modelled.** Without a bound on the decoder's work,
   the minimum evidence is a pure information quantity, and a decoder may be arbitrarily slow.
   Adding that constraint would change the equivalence classes and the bounds, and it is not
   done here.

## New mathematical claim

**None established.** This is the honest answer, and it is the reason for the kill.

The single sentence that *would* be the claim, if it were proved, is:

> For a revision pair with a verified alignment, the minimum joint positional evidence
> sufficient for the exact span-set contract is strictly smaller than the sum of the two
> single-revision minima, and the deficit equals the number of aligned positions whose value
> the other revision determines.

That sentence is **not proved**, it is probably false as stated, and it sits in the excluded
SBC-adjacent territory. It is recorded only so that the owner can see exactly what was missing.

## The one experiment that would falsify it

Take the smallest revision pairs with a non-trivial alignment (`n <= 8`, binary alphabet, one
substitution or one insertion), enumerate every joint evidence set `(S, S')` by exhaustive
search, and compute the joint minimum. Compare it with

```
predicted = μ(T) + μ(T') - (number of aligned positions determined by the other revision).
```

If any pair has a joint minimum different from `predicted`, the sentence is false. The check is
finite, exact, and cheap: the same machinery as `checks/tiny_solver.py` with a two-revision
consistent set. It is **not** run in this pass, because running it would start the excluded
line.

## What the tiny checks support, and what they do not

`checks/run_checks.py` (output in `checks/checks-output.txt`) ran six exact checks:

| check | instances | result | supports |
|---|---:|---|---|
| C1 Theorem 1 vs exhaustive source enumeration, one phrase | 76,454 | 0 disagreements | Theorem 1 on binary sources with `n <= 6` and phrases of length `<= 3` |
| C1b same, two-phrase obligation sets | 20,475 | 0 disagreements | Theorem 1 when obligations interact |
| C2 DP vs exhaustive minimisation, no occurrence | 1,416 | 0 disagreements | Theorem 7, case R1 |
| C2b DP with forced positions vs exhaustive minimisation | 1,764 | 0 disagreements | Theorem 7, case R1' |
| C4 independence bound vs exact optimum | 8,692 | tight on 8,628, below on 64 | Theorem 6 is not tight in general, with an explicit gap |
| C3 greedy vs optimum | search to `n = 8` | witness found | Theorem 8 (the counterexample) |

**These checks do not support:**

- any lower bound beyond the counting bound (Theorems 5 and 6 are proved, not checked; C4
  only measures how often Theorem 6 is tight);
- the joint two-revision language, which is not implemented at all;
- any statement about real documents, natural language, or non-binary alphabets;
- the claim that the general covering problem is NP-hard, which is left open;
- the claim that the DP is fast. It is exact; no timing was measured.

The checks are a consistency test of the proofs on tiny inputs. They are not evidence for the
research question, and they are not a benchmark.

## What would reopen the line

Only one thing: a proved theorem about the joint language that is not a restatement of
certificate complexity and not a relabelling of relative compression. Concretely, a tight
lower bound on shared evidence that is strictly below the sum of the per-revision bounds and
that is attained by an algorithm. Without that, there is nothing here that is not already in
the literature under another name.

## What is needed from the owner

1. **Confirm the kill.** No further work on this formulation is recommended.
2. **Decide whether the joint language is in scope at all.** If it is, the owner must lift the
   SBC-adjacent exclusion, because that is the only part of the problem that is not known.
   This report does not recommend lifting it.
3. **If the line is reopened, add the decoder cost constraint first.** Without it the object is
   an information quantity, not an algorithm, and the four items collapse as they did here.
