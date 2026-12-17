# Item 4 — where greedy sharing fails against the optimum

Status: **delivered as an explicit, machine-verified instance (Theorem 8).** The phenomenon is
the classic greedy gap for set cover, so this is a counterexample in the new setting, not a new
theorem.

## 1. The instance

Alphabet `Σ = {a, b}`, source `T = a a b a a a a` (`n = 7`), phrase `P = b b b` (`m = 3`),
`L = 3`, obligation family `Q = {(P)}`. The phrase does not occur in `T`, so the obligation is
"certify that the span set is empty".

A position `i` **blocks** a start `s` iff `s <= i < s+3` and `T[i] != P[i-s]`. Because every
symbol of `P` is `b`, a position with `T[i] = a` blocks every start in its window, and a
position with `T[i] = b` blocks nothing.

| position | token | blocks |
|---|---|---|
| 0 | a | {0} |
| 1 | a | {0, 1} |
| 2 | b | {} |
| 3 | a | {1, 2, 3} |
| 4 | a | {2, 3, 4} |
| 5 | a | {3, 4} |
| 6 | a | {4} |

The starts are `0..4`. A sufficient evidence set must block all five (Theorem 1(b)).

## 2. Greedy

Greedy reveals, at each step, the position that blocks the most still-unblocked starts; ties go
to the smallest index.

| step | uncovered | best positions | choice | newly blocked |
|---|---|---|---|---|
| 1 | {0,1,2,3,4} | 3 and 4, each 3 starts | 3 | {1,2,3} |
| 2 | {0,4} | 0, 1, 4, 5, 6, each 1 start | 0 | {0} |
| 3 | {4} | 4, 5, 6, each 1 start | 4 | {4} |

Greedy result: `{0, 3, 4}`, size **3**.

## 3. Optimum

`{1, 4}`: position 1 blocks `{0,1}` and position 4 blocks `{2,3,4}`. Together they block all
five starts. Size **2**.

No single position blocks all five (the maximum is 3), so 2 is optimal.

## 4. Verification

Both sets were checked by both sufficiency tests of `01-equivalence.md`:

```
greedy   positions [0, 3, 4] size 3 sufficient(char)=True sufficient(enum)=True
optimum  positions [1, 4] size 2 sufficient(char)=True sufficient(enum)=True
```

`sufficient(char)` is Theorem 1 checked directly; `sufficient(enum)` enumerates every source
consistent with the revealed positions and compares answer vectors. The two agree, and the
optimum was found by exhaustive search over all `2^7` subsets. The witness was found by
exhaustive search over all binary sources of length at most 8 and all phrases of length 2 to 4;
it is the smallest instance with `greedy > optimum`.

## 5. Why greedy fails here

Greedy takes the position that covers the middle three starts, because that is locally best.
The optimum takes two positions that each cover one end plus part of the middle. The locally
best choice destroys the chance to cover both ends with two positions, so greedy needs a third
position for the remaining end.

This is the standard set-cover gap: greedy can be worse than the optimum by a factor
`Θ(log n)` (Chvátal 1979; Johnson 1974; Lovász 1975). The instance above shows a factor of
1.5. Nothing about the query-evidence setting changes the mechanism.

## 6. What this does and does not establish

- It establishes that a natural greedy sharing rule is not optimal for the minimum-evidence
  problem, with a concrete witness. That is what item 4 asked for.
- It does **not** establish a new approximation lower bound, a new greedy analysis, or a new
  hardness result. The gap is inherited from set cover.
- It also says something about the proved lower bounds: for this instance the independence
  bound of `02-lower-bound.md` gives 2, which equals the optimum, so the bound is tight here.
  It is not tight in general: `02-lower-bound.md` section 5 gives a six-token instance where
  the bound is 1 and the optimum is 2.
