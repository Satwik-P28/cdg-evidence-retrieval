# R230 — joint optimisation and combinations

Status: **combination F measured (the simple optimised architecture); A–E deferred with cause.**

## The measured frontier (AP, complete archive vs 4 MiB P95)

| configuration | complete B | P95 µs | dominated by |
|---|---:|---:|---|
| pos_compact_fast (= F: independent compact positions, no sharing) | 2,682,880 | **1,833** | nothing on latency |
| proj-P (A-like: shared map + term-major exceptions, depth 1) | 2,142,208 | 4,561 | pos_compact on P95, proj on bytes |
| proj-P2 (B-like: shared map + per-step replay, term-major) | 2,039,808 | 12,064 | proj-P on both |
| pos-E8 (R219) | 2,179,072 | 771,241 | proj-P on both |
| pos-J8 (R219) | 2,895,872 | 27,551 | pos_compact on both |
| pos-A (R219, effectively uncached at 4 MiB — see R224 A2) | 2,961,408 | 22,852 | pos_compact on both |

The exact Pareto set is {pos_compact_fast, proj-P}. proj-P2 is dominated by proj-P (storing
the same exceptions term-major but replaying step maps costs 9% more bytes *and* 2.6× the
P95). E8 is dominated by proj-P on both axes, which is the direct answer to R219's
"storage-only" verdict: it was the *read path*, not the representation, that was hopeless.

At P99 the frontier flips between P95 and P99 (proj-P 5,816 vs control 6,127), so the
frontier is not a single crossing; it is a crossing in the tail only.

## Combinations A–E: why not built

* **A** (temporal TF events + projection + blocks) and **E** (events + selective
  materialization + native intersection): the projection's storage win comes from sharing
  the alignment; R218's temporal events remove positions entirely, so combining them means
  either two positional sources or dropping to TF-only, which cannot answer phrases without
  source verification (N31). No exact-phrase configuration of A was available in the time
  box.
* **B** (shared transforms + term exceptions + bounded checkpoints): this *is* P2, and it is
  dominated.
* **C** (adjacency rejection + local phrase projection + bounded source fallback): R179/R193
  rejection was already measured to not transfer to new phrases (N33 in R219's numbering;
  R223's selective-coverage result). Not re-run.
* **D** (content sharing + stable-segment positions + TF headers): the TF-header mechanism
  was measured in R219 to be 18× slower than reading positions (22,274 vs 1,212 µs) at
  +22.7% bytes, and content sharing is source-side, not positional. No exact configuration.
* **G** (bounded source + bounded index + transactional receipts): the source side of G is
  already the publication's R151/R153 mechanism; the index side is R227's contract. The
  combination is a systems claim that needs the full 6-arm resource battery (R231's
  workload at 1/16/64 MiB), which did not fit the budget.

## Optimisation method

No learner. The selection among the measured configurations is a two-objective dominance
test over measured `(complete bytes, P95 at 4 MiB)`, and the greedy marginal selection
already exists in R222's frontier. A facility-location formulation would be re-deriving
`frontier.py` with a different solver on 685 revisions; not a research contribution.
