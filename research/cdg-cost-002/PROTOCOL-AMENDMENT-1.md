# CDG-COST-002 — protocol amendment 1, before the first measured run

Status: **amendment, timestamped, retained.** `PROTOCOL.md` is unchanged and
still governs everything it does not amend here. That file stays frozen at
sha256 `34c2a60f95903b5b6f6b2eb07e50308386256bf478f216866bd015aa98081e8a`,
committed at `a596b8d`.

Written and committed **before** any measured cell exists. No measured run has
been executed at this commit; the run files `results/cost-r*-*.json` do not exist.

## 1. What happened

I ran the frozen §5 control set once, before the measured run, exactly as
intended. It failed, and it failed because the control's *expected value* was
mis-specified, not because the instrument is broken:

| arm | frozen expected ratio | measured median | 95% interval | frozen band | verdict |
|---|---:|---:|---|---|---|
| null (all blocks vs all blocks) | 1.0 | 1.000 | [0.9978, 1.0019] | [0.90, 1.10] | pass |
| half (all vs first half of blocks) | 0.5 | 0.806 | [0.8062, 0.8078] | [0.40, 0.62] | **fail** |
| eighth (all vs first eighth) | 0.125 | 0.480 | [0.4795, 0.4814] | [0.08, 0.18] | **fail** |

The cause is the fact `PILOT.md` records: posting records are ordered by token
id, the ids are ordered by first appearance and weighted by rank, so **the first
blocks hold the most positions and are the largest**. Decoding the first half of
the blocks of class S4 decodes about 80% of the posting bytes, and the first
eighth decodes about 48%. The frozen clause assumed a block is a unit of work of
equal size. It is not, and the control said so.

This is the control doing its job. It is also a defect in the frozen protocol: a
control whose expected value is wrong cannot pass, so the frozen §9 rule ("if any
arm fails, the decision is BLOCKED") would block a task whose instrument is fine.

## 2. What this amendment changes

Only §5 of the protocol. Nothing else changes: not the corpus, the levels, the
profiles, the pairs, the equivalence gate, the cost equation, the decision rule's
thresholds, or the caps.

### 2.1 New control set

| arm | arm A does | arm B does | expected ratio | accept band |
|---|---|---|---|---|
| `null` | decode every block | decode every block | 1.0 | [0.90, 1.10], interval must contain 1.0 |
| `unit2` | decode one fixed block payload twice | the same payload once | 0.5 | [0.40, 0.62] |
| `unit8` | decode one fixed block payload eight times | the same payload once | 0.125 | [0.08, 0.18] |
| `blocks_half` | decode every block | decode the first half of the blocks | the arms' **own measured byte ratio**, printed | within 25% relative of that byte ratio |

`unit2` and `unit8` fix the flaw at its root: both arms decode *the identical
payload*, so the only difference is the number of times the same work is done,
and the expected ratio is known by identity, not by assuming equal block sizes.
`blocks_half` keeps a control on the real object and states its expected value as
the exact byte ratio the arms actually decode, which is known by counting before
the timing starts.

Attempt 2 of this amended set ran before this file was committed and had the arms
of `unit2` and `unit8` the other way round, so it measured 2.0 and 8.0 against an
expected 0.5 and 0.125: the ratio is `arm B / arm A`, and arm A did the less work.
That attempt is kept as `results/controls-attempt-2.json`. The table above is the
corrected direction and is what the run after this commit implements; no band and
no expected value other than the arm assignment changed.

The payload for `unit2` and `unit8` is the median-size block of class S4, decoded
once as a warm-up before the pairs.

### 2.2 Amended pass condition

All four arms must pass. The resolution floor is still the null arm's 95%
interval half-width. If any amended arm fails, no crossover number is reported
and the decision is BLOCKED, as §9 says.

## 3. Why this is not a silent rewrite

* `PROTOCOL.md` is not edited. Its sha256 is unchanged.
* The failed control run is kept and reported: `results/controls-attempt-1.json`,
  with its numbers in the table above.
* This amendment is a separate commit that precedes the first measured run, and
  the measured result files carry the sha256 of `PROTOCOL.md`, so a reader can
  see which text the numbers belong to.
* The change is a correction of an expected value that was demonstrably wrong,
  not a widening of a band to make a measurement pass: the bands are the same
  numbers as before, applied to arms whose expected ratio is now known exactly.

## 4. Consequence for the claim

`blocks_half` is the arm that matters for the measured run: it shows the
instrument reports a work-proportional difference on the real object at the
byte ratio the object's own layout implies. The instrument's resolution floor
from the null arm is about 0.2% of the ratio, which is well below the differences
the report claims.
