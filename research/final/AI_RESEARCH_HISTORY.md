# AI_RESEARCH_HISTORY — truthful record

## What the AI system did (this sprint, R224–R232)

* Read the existing implementations (R213 archive, R214 mechanisms, R219 positions/shared/
  bench/cache/stages, R218 temporal) and the committed JSON artifacts.
* Wrote the audit script and recomputed every headline; found and reported five defects
  (doubled counters, flat blob charges, a slow loop in the control, a budget-mismatched
  sentence, a holdout that was inside every measured snapshot).
* Designed and implemented the projection format (R226) and the contract measurement (R227);
  wrote 19 tests; built and measured on two corpora; profiled (R229).
* Retrieved prior art with web search; cited primary sources with URLs; classified every
  external item as literature-only (no upstream code executed).
* Wrote the round reports and this handoff package.

## What the AI system did not do

* It did not obtain a genuinely unused corpus (no network dataset access), so no tier-4 claim
  exists.
* It did not execute PISA, FastPFor, Stream VByte, Elias-Fano implementations, or any
  external compressed-index system. No external baseline number appears anywhere.
* It did not write a native kernel; the profile showed codegen was not the bottleneck.
* It did not run append/compaction measurements for the projection format.
* It did not visually inspect figures — **no figures were generated in this sprint**. The
  poster/paper briefs specify figures to be generated from `FINAL_RESULTS.json`; they do not
  exist yet, so no visual or numeric label check has been performed.

## Human involvement (as recorded, not assumed)

Prior rounds' records describe the human author as directing the programme and reviewing
reports; nothing in this repository establishes that the human author re-ran experiments,
re-derived proofs, or reproduced any measurement independently. This document does not claim
that. Where earlier material says "verified", it means verified by the automated oracle and
tests described in `FINAL_CORRECTNESS_ARGUMENTS.md`.

## Failure modes observed in the AI's own work this sprint (kept for the record)

1. Wrong `sys.path` insertion order shadowed `bench` with an earlier round's module; fixed by
   inserting paths in reverse and verified by printing `bench.__file__`.
2. A double `unz` in the exception decoder produced a misleading zstd error; found by
   instrumenting rather than by re-reading the code.
3. The first P2 reader applied exceptions only at the final revision, which passed at K≤2 and
   failed at K=8 (249 mismatches). Caught by the parametrised test, not by inspection.
4. A holdout-disjointness claim from R219 was believed until the audit recomputed the active
   set; it was wrong.
5. The first draft of the report repeated a percentage from prose; replaced with recomputed
   values after the audit script disagreed.

## Standing caveat

All numbers in this package are from automated runs on synthetic or project corpora; none has
been reviewed by a second researcher. The negative results are the part most likely to
survive scrutiny, because they are local and mechanical.
