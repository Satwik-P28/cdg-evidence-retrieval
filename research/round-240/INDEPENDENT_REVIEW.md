# R240 unsigned review

**Status: unsigned, unaffiliated reviewer not available.** This is an adversarial
assessment written by the same agent that ran the experiments. It is not an external
review, it carries no signature, affiliation or identity, and it must not be cited as
independent review. Human reproduction status is **PENDING**
(`raw/extraction-test.json` → `human_reproduction_status`).

The purpose of this file is the opposite of a victory lap: it lists what a skeptical
systems researcher would attack first, and what this round can and cannot answer.

## Would I accept the central claim as stated?

The manuscript claims storage reduction at a bounded reconstruction budget, with exact
source reconstruction and exact historical ranking. On every corpus measured in this round
that exercises the policy (cpython, bips, flaskdocs, rustbook, numpydocs, pgsqldocs) the numbers hold up under independent re-derivation: same archive
conventions, same frozen policy, exact readback, exact scores, receipts replay. I would
accept **that** claim for those corpora.

I would **not** accept a general claim that CDG's source coding is competitive with the
state of the art, and R240 is the reason:

1. **Chunk-level deduplication dominates on redundant corpora.** `cdc-gear` keeps
   192,593 B on flaskdocs at worst-case decoded ratio 1.0, against CDG's 641,979 B at
   2.15. On bips it is 543,694 B at 1.0 against CDG's 568,414 B at 2.07. A reviewer who
   knows CDC will ask why document-level deltas are the right primitive at all, and the
   paper currently has no answer beyond "it bounds decode work", which CDC does not
   need.
2. **Git packs beat CDG on payload on every corpus** (602,797 / 476,888 / 240,207 B at
   depth 50). The defence is that packs are offline and reach 4.3–11.9× decode. That is
   a real distinction, but it is a *distinction*, not a win, and the paper must not
   describe the pack comparison as favourable.
3. **A naive adjacent-diff composition beats CDG on storage on every WikECD corpus and
   partition** at 15–104× decoded work. Again: frontier, not win.

## The WikECD comparison is weaker than it looks

All 42 configurations of `wikecd==0.1.1` — including the corrected-planner cells added
this round — collapse to a literal-only store. The 1.84–11.93× ratio is therefore
"CDG versus a store that never deltas", which is a measurement of the published
implementation, not of the algorithm's potential. The round says this in three places;
a reviewer will still read the headline number as a competitive win unless the paper
states the literal-only fact in the same sentence. It must.

## Correctness: where I do not trust the artifact

* The frozen comparator accepts `NaN` (`rank_replay.verify`). No committed number is
  affected — no recorded score is non-finite — but the verifier is not sound.
* The receipt's `prefix_sha256` cannot be reproduced from the specification, so an
  outside implementer cannot check it. Either specify the chain or stop calling it a
  cross-implementation commitment.
* The independent reference agrees on 44/44 comparisons over one fixture. That is one
  fixture. It does not establish the contract's completeness, and the `prefix` gap is
  proof that the contract is incomplete.
* Deletion, rename, non-first-parent merges and concurrency are unsupported and
  untested. The paper should say so where it describes the archive, not only in a
  limitations paragraph.

## Experiments I would demand before acceptance

1. A CDC arm with a reconstruction budget (chunk-level, not document-level) on the same
   corpora. If it wins at equal decode, CDG's primitive is wrong and the paper needs to
   say why it still matters (e.g. ranking-coupled selection).
2. A second architecture and a second distribution, actually executed. R240 has neither.
3. TimIR's full service, or an explicit statement that the comparison is component-level
   only. R240 compiled it and recounted 576 committed comparisons; it did not run the
   service.
4. A human reproduction by someone outside the project, with their own report.
5. At least one corpus chosen by a person who has not seen any result. R240's three
   prospective corpora were chosen by the agent under a frozen rule — better than
   post-hoc selection, but not independent.

## What this round genuinely improves

* Prospective generalization on three unused histories: 31.5–34.9% complete-archive
  reduction at ≤2.5× decode, exact reconstruction and exact ranking, no tuning.
* An exhaustive optimum on small histories: greedy equals the optimum on 65/65 cpython
  documents for every cell, and is at most 2.59% off on one flask document. That is a
  positive result for the policy and it is bounded honestly (small documents only).
* A non-finite-value defect found by adversarial control rather than by inspection.
* A reproducible fresh-directory build: the extension and the fixture are byte-identical.

## Verdict I would give as a reviewer

Major revision. The mechanism is real and the accounting is honest; the positioning
against CDC and against offline packfiles is not yet defensible, one verifier predicate
is unsound, one receipt field is unspecified, and the strongest baselines have still not
been executed as full systems.
