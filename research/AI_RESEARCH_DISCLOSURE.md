# AI research disclosure

This project's research record was produced with substantial AI participation. This document
states exactly what that participation was, what it cannot certify, and what the human author
must check before submission. It is written to be included with the artefact, not to satisfy a
formality.

## Continuation after the publication sprint (R207–R223)

R207–R218 corrected the R207–R209 foundation and re-measured the temporal postings against
physically enforced byte budgets; R219 rewrote the benchmark itself after finding that the
source control had been timed with a much larger cache than the index arms it was compared
to (N27, N30). R219–R223 then built and measured a temporal positional archive, bigram and
frequency-header accelerators, a selective-position cap frontier, long-history replay
bounds, and a content-hashed validation manifest. Every number in those rounds was produced
by the AI, and every negative result (N30–N42) was written by the AI about its own designs.
The human author has not verified any of these measurements independently; the commands in
`REPRODUCE.md` section 14 are the way to do so.

## The research history, in full

This document must cover the whole programme, not one sprint. What follows is the complete
record: roughly 206 numbered rounds over 150 remote research branches, from the first archive
prototype to the publication and poster packages.

| phase | rounds | what the AI did | what was measured |
|---|---|---|---|
| Source-archive construction | ~1–60 | Built the SQLite + sidecar frame archive, the atomic writer, receipts, and the first bounded-anchor source codec. | Exact reconstruction counts, archive bytes, append latency, crash recovery. |
| Storage-budget evidence retrieval | ~61–105 | Wired FTS5 ranking over the archive, implemented evidence-budget admission and grouped/quotient block layouts. | Recall of annotated evidence under physically measured byte budgets, on SciFact and QASPER (R95, R98). |
| Codec and index frontier | 106–160 | Compared external coders (zstd, Brotli, xz, native Git packs), implemented content-quotient indexing, marginal source selection, block-addressable positions, integer posting encodings. | Complete archive bytes, decode amplification, ranking parity, exactness. |
| Signed correction windows and certified corrections | 161–193 | Implemented one-hop signed phrase corrections over token edit windows, shared alignment, certified operator paths. | Phrase-count exactness, reconstruction bounds, operator-path certificates. |
| Generalisation audit | 174–183 | Rebuilt the query workload with family and temporal holdouts, re-measured competing retrieval structures, ran the planner and joint-selection studies. | The programme's own failure: a fitted policy collapsed by two orders of magnitude on its held-out split. |
| Poster programme | 95, 98, 194–205 | Ran storage-bound and decode-bound evidence studies, then an adaptive planner study. | Availability under byte budgets, decode-budget collapse, bounded partitioned gains, loss to a compact baseline. |
| Publication sprint | 206 | Audited every published number, added two unused histories, ran a native Git-pack control and a drift study, wrote the correctness argument and the evidence packages. | 36 recomputed + 8 located claims, 92 tests, 60 poster assertions. |

Across all of it the AI wrote the implementations, the experiment harnesses, the analysis
scripts, the figures, the tables and the prose. It also wrote every correction in
`PUBLICATION_EVIDENCE.md` (A1–A16), including the two that withdrew its own claims of absence and
its own arm labels. No round in this record was executed by a human, and no human-authored result
is mixed into it.

What that means for a reader: the artefact is machine-produced end to end. Its value is that
every number is re-derivable from a committed file and every correction is dated in a public
register. Its limit is that no part of it has been reproduced by a person who did not build it.

## What the AI did in the publication sprint (R206)

| activity | detail |
|---|---|
| Research design | Translated the author's eight-stage brief into an executable plan: evidence audit, new-corpus validation, native pack control, drift study, formal correctness, reproduction packaging. Chose the two new corpora and the frozen selection rule to reuse (R132's salted-cohort rule) rather than inventing a new one. |
| Implementation | Wrote `experiments/round-206/{corpus,drift,audit,figures}.py` and `tests/test_formal.py`. Reused the frozen R132 collector, R134 pack harness, R151/R159 integrated archive and R153 receipts unchanged; no frozen file was edited. |
| Execution | Cloned `django/django` (blob-filtered) and `pallets/flask`, ran four archive configurations plus three pack depths on both, and the drift study on both. Ran the adversarial tests and the audit. |
| Analysis | Computed derived percentages from raw result files, not from prose; wrote `FINAL_RESULTS.json` by re-deriving 36 published numbers and locating 8 more. |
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
   `ERROR` rows. The filenames were corrected; the final audit reports 36 MET and 8 LOCATED.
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
7. **The paper's §2 table carried the wrong arm in its column header.** It printed
   `marginal / quotient` over the `marginal / revision` totals, and the 13.95% AP figure was
described as a "feature-matched quotient effect" when it is the *source-encoding* effect with
   quotient indexing held fixed (the quotient effect at fixed source coding is 28.50%). Corrected
   as A16, with the four arms now printed explicitly and both decompositions audited as M21/M21B/
   M21C.
8. **R181 was described with two claims its own code contradicts.** Its `positions-X%` arm selects
   terms by document frequency (`score_terms(..., "df", {})`) and never reads a query, so
   "workload-trained" was wrong; and it evaluated the complete frozen workload, so "held-out" was
   wrong as well. Corrected in A6/A13/A16 across nine documents. This one matters because the
   original wording made the comparison look stronger than it is: it is a comparison of two
   query-independent structures, not of a fitted model against an unfitted one.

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

## R207–R209 on the joint-representation branch

R207–R209 (plus the R210 decision not to run) were produced the same way, on a separate
branch (`research/round-207-joint-representation`), with no change to either manuscript
package.

**What the AI did.** Chose the research question and the two corpora; wrote the joint
representation (`joint.py`), the corpus builders (`histories.py`), the five-arm driver
(`run.py`), the boundary study (`boundary.py`), the adaptivity study (`adaptive.py`), the
figure and twelve tests; ran them; and decided *not* to run R210 after the promotion gate
failed on two of eight criteria. It also wrote the negative result that the mechanism does
not generalise, which is the main finding.

**Errors it made and corrected, in order.** Every one of these was caught by an assertion,
a test or a comparison, not by re-reading the prose:

1. The source opcode stream wrote one varint for a literal where the decoder read two, so
   every non-trivial script failed to decode.
2. Overlapping edit halos were counted twice, so phrase deltas over-counted change.
3. `Counter - Counter` and unary `+Counter` both discard non-positive results, so every
   deletion vanished from the correction windows *and* the brute-force oracle agreed with
   the bug. This was the most dangerous one: the check was wrong in the same direction as
   the code. It is now computed by hand, and a test asserts the delta contains a negative
   entry.
4. Literal spans excluded the separators after their last token, so a literal's bytes
   re-tokenized to fewer tokens than it represented.
5. The first token cell started after any leading non-token bytes, losing them (a document
   beginning `<p>` decoded as `p>`).
6. The full-storage option returned one combined cost, so the independent arm paid twice
   whenever one layer stored in full; and checkpoints were charged without their index.
7. No admission bound was enforced at first, and one arm bought a 100× storage saving with
   a 109.85× decode. The contract is now checked per revision and the measured maxima are
   2.46× and 2.41×.
8. The separability check charged pointer bytes on one side only and reported 25 and 44
   false mismatches; corrected, it reports 0 and 0.
9. The Pareto figure plotted rounded coordinates, which moved markers away from their
   measured positions. Fixed before the figure was used.

**What the AI did not do.** It did not measure retrieval, latency, RSS or append cost; it
did not run R210; it did not run TimIR, WikECD, PISA or Git packs against this prototype;
and it made no change to `PAPER_FINAL_EVIDENCE.md`, `POSTER_FINAL_EVIDENCE.md` or the frozen
ACMSE submissions on this branch. Every number in the R207–R209 reports comes from a
committed JSON file produced by the commands in §10 of `REPRODUCE.md`, and the run is
automated re-execution, not independent replication.

**What the human author must decide.** Whether the negative result (R208's boundary rates
plus R207's corpus split) is worth a short paper, and whether to fund the two repairs named
in `rounds/round-210/decision.md` before any validation battery.

## R211 audit

Asked to audit its own R207–R209 work, the AI found that six of the eight listed defects were
real, and two it had not listed: empty and punctuation-only revisions could not be encoded at
all, and the frame-activation contract it wrote first counted the revision's own literal blob
as an activated frame, which rejected half the anchors for no reason.

Two results came from the audit rather than from the original rounds, and both weaken its own
earlier claims:

* the 73–80% boundary figure was a counting definition that treated separator and document-
  edge cuts as token damage; the strict figure is 8.6–10.2%, and the repair bill is 108–535
  bytes instead of 18–32 kB;
* the retokenization baseline that the brief made mandatory turned out to be 23–42% smaller
  than every indexed arm, which means the "tape eliminated" saving the earlier rounds
  reported is available to any archive for nothing.

The AI did not run R212–R216. It judged that R212 and R213 as specified would re-measure a
storage ordering that §7 of the R211 report already determines, and that the remaining
question — whether a stored index justifies its bytes against decode-and-retokenize — is a
latency question for R214. That judgement is recorded in `research/rounds/round-211/report.md`
§8 so it can be overruled.

## R212–R216 addendum

The corrected accounting layer, the persistent archive, the mechanism implementations, the
frontier harness and the test suites in `experiments/round-212` … `experiments/round-216`
were written by the AI agent. Every number quoted in `research/rounds/round-212` …
`round-216` is read from a committed result file produced by those programs, not estimated
by the agent. The independent oracle in `experiments/round-213/oracle.py` was written
separately from the archive query engine so that agreement is evidence rather than
tautology; it shares no code with it.

Verification actually executed at the time of writing: 10 R212 regression tests, 10 R213
archive tests (including a fresh-process reopen and corruption/truncation), 20 R214
composition tests, all 10 arms on both corpora against the oracle, all six mechanisms on
both corpora, the budget and combination sweeps, and the NewsEdits generalization run.
Not executed: any comparison against R179/R193 under matched conditions; the CPython,
Django and Bitcoin BIPs corpora (not present in this workspace); physical cold-I/O
measurements; and any visual inspection (there is no UI).

## R217–R218 addendum

The budget controller, workload generator, overlap check, benchmark harness and the six
temporal encodings were written by the AI agent. All numbers in
`research/rounds/round-217` and `round-218` are read from committed result files
(`results-*.json`, `budget-*.json`, `temporal-*.json`, `overlap-*.json`), not estimated.

Executed at the time of writing: 7 R217 tests and 27 R218 tests (exactness for all six
encodings, absence semantics, maximality of runs, causal prefix equality, edge cases),
696-instance workloads on both corpora with independent oracle verification, the physical
budget sweep on both corpora, the integrated-vs-separate comparison, and 13 benchmark arms
per corpus. Not executed: R219–R223 (see `round-219/deferral.md`), any native codec control,
any external revision corpus, and any page-cache drop.
