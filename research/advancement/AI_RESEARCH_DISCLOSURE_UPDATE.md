# AI research disclosure update (R233–R245 sprint)

This supplements `research/AI_RESEARCH_DISCLOSURE.md`. It describes what an AI coding agent
did in this sprint, precisely, and does not invent human activity.

## What the AI did

* **Literature exploration.** It re-read the committed prior-art audit
  (`research/rounds/round-225/prior-art-matrix.md`) and organised it into the five-question
  matrix of R234. It did **not** retrieve new sources in this sprint and did **not** read any
  paper or repository that was not already summarised in the committed audit. Statements about
  external systems are therefore second-hand from that audit and are marked as such.
* **Experimental design.** It proposed five hypotheses (R233), ranked them, selected two, and
  wrote the falsification criteria. The selection was constrained by the brief's one-hour
  experimentation cap and by the absence of network access.
* **Software development.** It wrote `experiments/round-235/{slice.py,bench_slice.py}`,
  `experiments/round-235/tests/test_r235.py`, `experiments/round-236/{outsensitive.py,
  lengthscale.py}` and the report files. It reused the R219/R224 harness, cache, alignment and
  map code unchanged.
* **Debugging.** It found and fixed four of its own defects during the sprint: a decoder
  invariant that rejected legal multi-anchor entries; a test that passed a list of documents
  where `(doc, rev)` pairs were expected; a synthetic-corpus helper that mis-typed a
  dictionary; and the per-document block re-decode that made the first term-sliced
  implementation's zero-cache activation worse than the layout it replaced (recorded as P1 in
  the negative-results update).
* **Experimentation.** It built 10 archives, verified 4 layouts × 2 corpora against an
  independent oracle (9,028,300 and 930,657 cells), ran 16 benchmark arm/budget processes plus
  2 repeat runs, and ran two microbenchmarks. It wrote the result JSONs that the reports cite.
* **Analysis.** It computed the storage ledger, the per-family latency table, the
  storage/contract curve and the variation study. All numbers in the reports come from
  committed JSON, except where a report explicitly says a quantity is analytical.

## What the AI did not do

* No human ran any command, inspected any figure, or independently reproduced any result in
  this sprint. There was no human review of the code, the measurements or the prose beyond
  the instructions that initiated the sprint.
* No figures were generated in this sprint, so **nothing was visually inspected** — not by the
  AI (which has no image of these plots) and not by a human.
* No external system was executed, so no statement about PISA, Lucene, xdelta3, WikECD,
  FastPFor or Stream VByte is a measurement.
* No new dataset was downloaded or constructed; the two corpora are the programme's existing
  ones, and the only new corpus is the labelled synthetic length-controlled one in R236,
  which is clearly identified as synthetic in every file that uses it.
* No code or claim in `publication/acmse-2027` was modified or re-derived.

## Verification status of the AI's own claims

| kind of claim | how it can be checked by a human |
|---|---|
| byte counts | recompute `os.path.getsize` on the committed archive builders' output, or rerun `REPRODUCTION_PACKAGE/run.sh` |
| latency | rerun the benchmark; expect ±12% on P95 (measured between two runs of the same arm) |
| exactness | rerun `verify_all`; the oracle is in `slice.py` and does not share a code path with the reader |
| proofs | the four lemmas and one proposition in `FORMAL_GUARANTEES.md` are short enough to check by hand; they are counting/partition arguments, not machine-checked |
| literature | follow the URLs in `research/rounds/round-225/prior-art-matrix.md`; none was re-fetched in this sprint |

## Honesty notes the AI wants on the record

1. Two claims in the programme's earlier rounds were wrong and are corrected in R233 (§0) and
   carried into every file here: the "1.13× at equal 4 MiB" figure and the treatment of a
   document-disjoint split as unused data.
2. The sprint's own headline is a *miss* on the brief's ambitious target (N55), and the
   reports say so before they say anything positive.
3. The strongest-looking single number in the sprint (`SL1` at 0.9 kB activated per term) is
   also its worst storage point; presenting either alone would be misleading, which is why
   every table carries both columns.
