# R232 — final scientific synthesis

## Outcome

**D, with a component of E.** A storage/latency trade-off that is real, replicated and
measured, without dominance; and a rigorous negative explanation of why document-shared
temporal positional compression does not beat a compact positional index under realistic
memory, which is now localized to one cause rather than asserted.

## Promotion gates

| # | gate | status |
|---|---|---|
| 1 | source reconstruction exact | unchanged from the publication; not touched here |
| 2 | independent persisted decoding succeeds | yes: fresh-process `ProjIndex` on both corpora |
| 3 | term frequencies exact | yes (positions ⇒ tf) |
| 4 | positional information exact | yes: 0 diffs on AP (13,180 terms × 685 revisions via cached verify), Flask, and 4,602 adversarial checks |
| 5 | overlapping phrase counts exact | yes, incl. `a a a` |
| 6 | historical document frequencies exact | yes (df from the dictionary of active revisions; parity check in the harness) |
| 7 | historical ranking parity | yes: 0 parity mismatches on 696×2 instances×2 corpora |
| 8 | no false negatives | yes: 0 |
| 9 | no oracle leak | the projection is built from token streams only; the oracle is used after timing |
| 10 | storage includes every structure | yes (dict, ckpt, xmap, pexc, SQLite pages; no TF header for the new arms) |
| 11 | cache and memory comparisons fair | **no, not fully**: R219's flat 64/96 B charge for whole-term blobs (A2) is corrected only for the arms re-measured here; the control and the new arms are charged correctly, but earlier arm rows are not comparable |
| 12 | reconstruction bounds defined and enforced | yes for depth (2 / 8) and activation (median/max reported); not a constant bound and not claimed as one |
| 13 | strongest baselines included | yes for the compact control *with its bug fixed* and R219-E/J/A; **no faithful external compressed-index implementation** (PISA/FastPFor unavailable) |
| 14 | improvement replicates outside its development configuration | **no** for a genuinely unseen corpus; yes for a second project corpus (Flask) |
| 15 | differentiated from prior art | partially: the read shape and the contract are differentiated; the primitive is not |

Gates 11, 13, 14 and 15 are not met, so **nothing is promoted to the ACMSE paper**. The
harness corrections (A1–A5), the corrected budget attribution, and the frontier measurement
are promotion-grade and belong in the record.

## Ambitious targets

| target | result |
|---|---|
| 1: ≥15% smaller complete archive | **met**: −23.9% (AP), −30.0% (Flask) |
| 2: P95 within 20% of the feature-matched baseline | **not met**: 2.49× (AP), 2.18× (Flask) |
| 3: materially better Pareto frontier | **not met**: two-point frontier, no dominance; tail-only P99 win |
| 4: bounded positional reconstruction | **met as stated**: depth 2, activation contract measured |
| 5: exact phrases without full document reconstruction | **met at mechanism level**: phrases from projected lists, no source decode, parity 0 |
| 6: transfer to unseen histories | **not met** (tier 4 unavailable) |
| 7: measured reduction in query-relevant decoding | **met vs E** (83×/169× at 4 MiB); **not met vs control** |
| 8: credible novel contribution | **no new primitive**; a measured read-shape/contract result |

## Reviewer assessment (self-administered, skeptical)

Would survive review: the audit (R224), the corrected equal-budget comparison, the negative
result that document-level sharing shifts cost into decoding, the measurement that arm E is
dominated on both axes once its read path is fixed, and the activation-contract observation
that depth bounds do not bound work.

Would not survive: any claim of a new compression algorithm, any claim of dominance, any
claim of unseen-corpus generalization, any codec claim, any claim that the holdout was
untouched.

Permanently terminate: "shared document-level positional transform as the primary index"
(now dominated and explained); "TF headers as a unigram shortcut" (N35, 18× slower);
"adaptive per-term representation switching" (N34, 5.1 MB).

## Remaining blocker

One format change would decide the last open question: a **term-sliced document checkpoint**
(decoded offset per term inside the checkpoint, e.g. one varint directory plus a single
position stream per checkpoint, read by range). If that removes the 120-document anchor
decode, projection could plausibly land at control-level P95 while keeping 20–24% of the
archive. It is a bounded, falsifiable next experiment — and it is the only next experiment
that R226/R227 justify.
