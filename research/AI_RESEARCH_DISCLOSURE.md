# AI research disclosure

This project's research record was produced with substantial AI participation. This document
states exactly what that participation was, what it cannot certify, and what the human author
must check before submission. It is written to be included with the artefact, not to satisfy a
formality.

## What the AI did in the R206 sprint

| activity | detail |
|---|---|
| Research design | Translated the author's eight-stage brief into an executable plan: evidence audit, new-corpus validation, native pack control, drift study, formal correctness, reproduction packaging. Chose the two new corpora and the frozen selection rule to reuse (R132's salted-cohort rule) rather than inventing a new one. |
| Implementation | Wrote `experiments/round-206/{corpus,drift,audit,figures}.py` and `tests/test_formal.py`. Reused the frozen R132 collector, R134 pack harness, R151/R159 integrated archive and R153 receipts unchanged; no frozen file was edited. |
| Execution | Cloned `django/django` (blob-filtered) and `pallets/flask`, ran four archive configurations plus three pack depths on both, and the drift study on both. Ran the adversarial tests and the audit. |
| Analysis | Computed derived percentages from raw result files, not from prose; wrote `FINAL_RESULTS.json` by re-deriving 34 published numbers and locating 8 more. |
| Verification | Ran the tests, the audit and the figure regeneration in this environment. Every number in the R206 documents comes from a JSON file produced by these commands. |
| Writing | Drafted `PUBLICATION_EVIDENCE.md`, `PAPER_CLAIM_LEDGER.md`, `FORMAL_CORRECTNESS.md`, `RELATED_WORK_MATRIX.md`, `REPRODUCE.md`, `REVIEWER_OBJECTIONS.md`, the round report, and the corrections in the manuscript draft. |

## What the AI did **not** do

* It did not invent measurements. Every R206 number is reproducible from the commands in
  `REPRODUCE.md`; byte totals are deterministic and were asserted against the manifests.
* It did not independently reproduce anything. All reruns are automated executions of the same
  code by the same tooling. They are reruns, not independent replication, and are labelled that
  way throughout.
* It could not read hosted CI log archives: `/actions/runs/<id>/logs` returns HTTP 403 without
  repository admin rights. R95/R98 aggregates are therefore **transcribed** from their committed
  reports, R194–R196 are **recomputed** from committed JSON, and no log line was treated as a
  measurement in its own right. The two tiers are labelled in `POSTER_FINAL_EVIDENCE.md` §8.
* It did not execute TimIR, WikECD, PISA, FastPFor, or xdelta3 in this sprint. Statements about
  them are restricted to earlier component reproductions (R131, R135, R140) and published sizes.
* It did not obtain IRB approval, user queries, or human relevance judgements, and no claim of
  answer correctness is made.

## Errors the AI introduced and then corrected in this sprint

Disclosed because the record is more useful with them than without:

1. A first version of the R206 harness passed the pack output directory without creating it,
   so both corpus runs aborted at the pack stage; the fix is `mkdir(parents=True)`. No result was
   recorded from the failed runs.
2. The first adversarial-test draft passed a *string* where the frozen API expects a boolean
   quotient flag, which routed a revision-index test into the quotient path. Fixed; the tests
   now pass; the suite stands at 13 tests.
3. An earlier audit revision named wrong result filenames for R136/R149/R156 and reported four
   `ERROR` rows. The filenames were corrected; the final audit reports 34 MET and 8 LOCATED.
4. `drift.py` originally read hits from the wrong nesting level of the receipt body and reported
   a `KeyError`; corrected to `body["ranking"]["hits"]`.
5. **The poster evidence-gap conclusion was wrong.** The agent checked the locally fetched
   remote-tracking refs (137 of them) instead of the remote namespace, concluded that
   `round-194`–`round-196` did not exist, and wrote that conclusion into
   `POSTER_FIGURES/README.md`, `REVIEWER_OBJECTIONS.md` and the evidence register. The branches did
   exist; after `git fetch origin '+refs/heads/*:refs/remotes/origin/*'` (150 heads) the artefacts
   were recovered and re-audited. The false statement is withdrawn as correction A15. This is the
   most serious error in the sprint: it was a claim about absence made from an incomplete listing.
6. Percentage denominators in the drift section were divided by cited occurrences instead of
   extractable spans (Flask: 213/325 = 65.54%, not 213/328). Corrected in A7 and in every table.

Each of these failed loudly, which is the intended behaviour of the harness; none produced a
number that survived into a document.

## What the human author must do before submission

1. **Read `FORMAL_CORRECTNESS.md` against the code.** Confirm each proposition matches what you
   believe the implementation does, especially P4's empirical (not proved) float equality and
   P7's failure-model scope.
2. **Check the two new corpora.** Confirm that using `django/django` and `pallets/flask`
   documentation histories, selected by the frozen salted rule, is a defensible "previously
   unused" choice for the paper, and that the licence statements are correct.
3. **Decide the abstract.** The current draft still leads with the 28.6% figure. The reviewer
   assessment recommends leading with the reconstruction bound and the index-dominance mechanism.
   That is an authorial judgement, not an AI one.
4. **Verify the claim ledger.** Every row is a permission to say something. Delete any row you
   are not prepared to defend in review; do not add rows without an artefact.
5. **Own the negatives.** Git packs are smaller; quotient indexing costs bytes on documentation;
   the planner loses more splits than it wins; joint phrase selection is refuted. These are in
   the results deliberately. Removing them would make the paper less credible, not more.
6. **Check the poster against its real evidence.** R95/R98/R194–R196 exist and are consolidated in
   `POSTER_FINAL_EVIDENCE.md`. Confirm that you are willing to present the four panels as they
   stand: capacity (positive), decode collapse (negative), bounded partitioned gain (mixed), and
   loss to the compact independent baseline (negative). The poster is defensible as an empirical
   trade-off study and not as a claim that the architecture is best.

## Disclosure statement suitable for the paper

> The implementation, experiments, analysis and drafting in this work were produced with
> substantial assistance from an AI coding agent under the direction of the authors. The authors
> specified the research questions, constraints and evaluation protocol, reviewed the code and
> results, and are responsible for all claims. All reported measurements are reproducible from
> the committed artefact; no result was generated by the AI without a corresponding committed
> output file. The AI performed no independent human replication and no external system was
> credited on the basis of AI assertion alone.
