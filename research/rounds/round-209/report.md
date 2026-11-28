# R209 — Adaptive representation selection, without assuming learning

## The question

R207's `selective` arm chooses a representation per revision from measured marginal costs.
R209 asks whether that rule should be replaced by something learned, and whether anything
else in the system is worth adapting.

Two things are established before any learner is considered:

1. If the objective decomposes per revision, the per-revision argmin **is** the optimum and
   no model can beat it on that objective. Then the honest answer is "keep the rule".
2. If some quantity couples revisions, that is where learning could help. The only such
   quantity here is the checkpoint schedule.

## A. Separability

**Claim.** Under a fixed checkpoint schedule, choosing the cheapest representation for each
revision is exactly optimal for the additive archive-size objective.

**Why.** $C(r)$ depends on $r$ and on the anchor set $A(r)$, and $A(r)$ is fixed by the
schedule, not by any earlier decision. So the total is a sum of independent per-revision
terms and the minimum of the sum is the sum of the minima.

**Measurement.** `experiments/round-207/adaptive.py` brute-forces the three representations
(plus the full-storage fallback), charging pointer costs on both sides, for 60 revisions per
corpus:

| corpus | revisions checked | mismatches between rule and exhaustive minimum |
|---|---:|---:|
| AP NewsEdits | 60 | **0** |
| Flask docs | 60 | **0** |

An earlier version reported 25 and 44 mismatches; that was my comparison charging pointer
bytes on one side only, not the rule being wrong. The corrected comparison is what the
table reports, and the mistake is recorded in the round log rather than deleted.

## B. What the rule is worth

The rule dominates every fixed strategy on both corpora, and it does so by choosing
differently on different revisions rather than by picking one winner:

| corpus | always forced | always joint | always independent | **rule** |
|---|---:|---:|---:|---:|
| AP, vs fixed baseline | −0.27% | −18.67% | −11.55% | **−29.54%** |
| Flask, vs fixed baseline | 0.00% | −3.07% | −32.94% | **−34.39%** |

Choices made by the rule: AP 264 independent / 215 joint / 4 forced; Flask 181 independent /
16 joint / 2 forced. There is no single representation that is right for both corpora, which
is the empirical justification for selecting per revision at all.

## C. The one place learning could still pay: the schedule

The checkpoint schedule couples revisions: storing $r$ outright costs $F(r)+T(r)$ now and
may save bytes for the revisions that anchor on it. For documents short enough to enumerate,
every schedule is tried:

| corpus | documents | revisions each | fixed every-4th | best schedule | headroom |
|---|---:|---:|---:|---:|---:|
| AP NewsEdits | 12 | ≤ 6 | — | — | **26.05%** |
| Flask docs | 12 | ≤ 6 | — | — | **11.48%** |

These are bounds from 12 short documents, not estimates for a corpus: with ≤6 revisions the
every-fourth rule makes almost everything a checkpoint, so the comparison flatters the
optimum. The finding is directional — the schedule is where the remaining bytes are — and
the number is not transferable.

## Recommendation

**Do not introduce a learned selector.** Three reasons, in order of strength:

1. The rule is provably exact for the representation choice (0/60 mismatches, brute-forced).
   A model can only approximate it, and approximation here costs bytes.
2. The rule needs no training split, no features, and no retraining when a corpus changes;
   it recomputes from the same measured costs the archive already produces.
3. The one adaptive quantity that remains — the checkpoint schedule — is a sequential
   decision over a small horizon, where an exact search (as above) is available and a
   learned policy would need a simulator whose fidelity is itself unverified.

If scheduling is pursued, the next experiment should be a **bounded lookahead search** over
the anchor window, not a classifier: the decision variable is a position in a short
sequence, the cost is measured, and exhaustive search is feasible for the horizon that
matters (the four-anchor window).

## What must not be claimed

* That adaptive selection is novel or learned. It is an exact per-revision argmin under an
  additive cost.
* That the schedule headroom (26.1% / 11.5%) is available on real corpora. It is measured
  on 12 documents of at most six revisions.
* That ML was tried and failed. No model was trained; the point is that the objective makes
  one unnecessary, which is a stronger and cheaper result.
