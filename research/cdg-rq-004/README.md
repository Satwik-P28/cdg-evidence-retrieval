# CDG-RQ-004 — minimum sufficient evidence representations under exact reconstruction constraints

Theory-only Stage 0. No benchmark, no corpus, no production change, no change to any existing
code path. The only code is a set of exact solvers on tiny instances.

## Decision: KILL

The formulation is well posed, and all four requested items can be answered. But each answer
lands on a known result, and no new mathematical statement survived the prior-art attack. The
one part of the problem that is not already known — shared evidence across two revisions — is
the SBC-adjacent territory the assignment excludes. `stage0-decision.md` gives the reasons.

## The question

Can we define, for a bounded instance, the minimum evidence that is sufficient to reconstruct
exact query-relevant source spans, and then characterize equivalence, prove a lower bound,
solve a meaningful restricted case exactly, and show where greedy sharing fails?

The object is not the compressed size of a document. It is the minimum evidence under a formal
query and reconstruction contract. `problem-statement.md` section 5 states the difference.

## Files

| file | what it is |
|---|---|
| `problem-statement.md` | the bounded instance, the exact contract, the three evidence languages, sufficiency, the minimum, the decoding constraints, and what is out of scope |
| `01-equivalence.md` | item 1: Theorem 1 (certificate characterization) with proof, Theorem 2 (structure of equivalence), Corollary 3 (the equivalence problem is in P), and what is missing |
| `02-lower-bound.md` | item 2: Theorem 4 (counting), Theorem 5 (forced occurrences), Theorem 6 (independence), Remark 7 (sharing breaks the separable formulation), and what is missing |
| `03-exact-algorithm.md` | item 3: Theorem 7 (exact minimum for one phrase), the windowed DP, its correctness proof and complexity, and why the general case is open |
| `04-greedy-counterexample.md` | item 4: the instance `T = aabaaaa`, `P = bbb`, greedy 3 against optimum 2, verified |
| `prior-art-attack.md` | the five named threats, the exact known result for each, whether it answers, and the verdict |
| `stage0-decision.md` | KILL, the reasons, the claim that would have been new, the falsifying experiment, and what the checks do and do not support |
| `checks/tiny_solver.py` | exact solvers: occurrence sets, Theorem 1, exhaustive minimisation, greedy, the windowed DP |
| `checks/run_checks.py` | runs the six checks and prints the report |
| `checks/checks-output.txt` | the committed output of that run |

## The four items in one line each

1. **Equivalence.** Two positional evidence sets are equivalent exactly when both are
   sufficient and they certify the same answer vector. Sufficiency has a direct test:
   every occurrence fully revealed, every non-occurrence blocked by one revealed mismatch.
2. **Lower bound.** A counting bound holds for any evidence language and is tight only for
   literal evidence. Two structural bounds hold for positional evidence. No tight bound was
   obtained for a general obligation family.
3. **Exact algorithm.** For one phrase, the minimum is the forced positions plus a
   bounded-window covering number, computable exactly in `O(n · 2^L)`.
4. **Greedy failure.** `T = aabaaaa`, `P = bbb`: greedy needs 3 positions, the optimum needs 2.

## Running the checks

```bash
cd research/cdg-rq-004/checks
python3 run_checks.py
```

The run takes a few seconds and is exact, not sampled. It prints six checks and writes nothing.
The committed output is `checks/checks-output.txt`.

## Scope and honesty

- Every number in this directory comes from a finite exhaustive check on binary instances of
  length at most 8. Nothing here says anything about real documents.
- The proofs are the contribution of this pass, and they are proofs of known-shaped results.
  The checks are a consistency test of the proofs, not evidence for the research question.
- Citations in `prior-art-attack.md` are given from working knowledge of the literature.
  Bibliographic details were not re-checked against publisher pages in this pass, and the file
  says so.
- No claim of novelty is made anywhere. The decision is KILL.
