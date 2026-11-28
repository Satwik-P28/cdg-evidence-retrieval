# Reviewer objections

Written as a skeptical database-systems and IR reviewer reading the manuscript after the R184
sprint. Scores are for the current evidence, not for the intended system.

| dimension | assessment |
|---|---|
| Originality | **moderate-low as an algorithm, moderate as a system.** Every component is prior art; the measured combination (bounded reconstruction + active-snapshot exact ranking + receipts, jointly accounted) is the contribution. The paper says this itself. |
| Technical soundness | **moderate-high.** Seven propositions in `FORMAL_CORRECTNESS.md`, each tied to code and to an executed adversarial test; the one place where equivalence is empirical (float-level BM25) is labelled empirical. |
| Experimental rigour | **moderate.** Two new real histories, matched schemas, native pack control, deterministic byte totals, exact verification. Weakness: one execution per arm, one runner, warm cache, descriptive timings. |
| Baseline fairness | **improved, still incomplete.** Git packs are now a genuinely matched control on unseen data and they *win* storage; TimIR and WikECD remain component/byte comparisons, not complete systems. |
| Generalisability | **weak-to-moderate.** Four technical corpora (two new), two news corpora. No crossover text type, no non-English corpus. |
| Reproducibility | **moderate-high for automation, low for independence.** Deterministic byte totals, pinned commits, manifests, committed JSON, one-command audit and figures. No human reproduction. |
| Significance | **moderate.** The useful part is the negative/limiting result: source compression cannot fix an index-dominated archive, and storage-optimal coders trade away worst-case reconstruction. |
| Clarity of contribution | **high** in the ledger and evidence register; the manuscript abstract still leads with the largest percentage rather than the mechanism and should lead with the bound. |

## The five strongest remaining objections

### 1. "The complete archive barely improves, and a stock tool beats you."

*Status: partially resolved; scope reduced.*

R173 measured 0.26% complete-archive saving against the matched native positional baseline, and
R184 shows native Git packs are 9.80–27.18% smaller than the bounded policy on two corpora it had
never seen. This cannot be argued away.

What the revision does: stops claiming archive superiority, states the Git result in the abstract
and in `RELATED_WORK_MATRIX.md`, and re-centres the claim on the reconstruction bound (≤2.33×
worst case versus 2.81–25.54× for packs) and on the index-dominance mechanism. A reviewer may
still say "then the contribution is small", and that is a fair reading of the evidence.

### 2. "Source-only savings are presented as archive savings."

*Status: resolved as a wording defect, demonstrated as a mechanism.*

R136's 55.90% is source-SQLite only; the complete-archive saving on the same corpus is 28.60%
(R138) / 28.63% (R151). R184 makes the mechanism explicit: on Django docs the marginal payload is
1,018,506 B while the FTS index is 5,361,664 B, so halving the payload cannot halve the archive.
Every percentage in the register now names its object.

### 3. "The queries are not real, and 'retrieval accuracy' is asserted without labels."

*Status: partially resolved; limitation stated.*

Every workload in this programme is source-derived: lexical probes selected from the corpus
vocabulary, or headlines turned into phrases. `PAPER_CLAIM_LEDGER.md` D5 forbids describing them
as observed user queries, and A5 forbids claiming answer correctness. R184's drift study at least
uses genuine commit ancestry and genuine historical rankings, but the *queries* remain synthetic.
A reviewer who wants a human-query evaluation will not be satisfied by this paper.

### 4. "Correctness is asserted by counting repeated checks."

*Status: resolved.*

`FORMAL_CORRECTNESS.md` separates what is proved (reconstruction, admission bounds, active-set
statistics, quotient multiplicity, receipt tamper detection, atomic visibility) from what is
verified empirically (float-level BM25 equality). `test_formal.py` supplies eleven adversarial
cases, including the ones a reviewer would ask for: identical contents, Unicode normalisation,
ties, corrupted frames, stale receipts, interrupted transactions. The register no longer presents
168,746 readbacks as sampling evidence (A2).

### 5. "Nothing here was independently reproduced; the CI numbers are unverifiable."

*Status: partially resolved; irreducible in this sprint.*

The sprint re-ran the architecture end to end on new data with new manifests, in a clean
virtualenv, and committed the raw JSON. That is a **rerun**, not an independent reproduction.
CI artefacts remain unreadable from this environment, so CI numbers are quoted and never
re-derived. The paper must not call any of this "independent replication" (A1).

## Objections that were fixed without expanding scope

* The abstract now leads with the mechanism (index dominance + bounded reconstruction) rather
  than the largest percentage.
* "Independent runner replication" (R132 §4.8) becomes "runner re-execution".
* The 25% saving claim is confined to the index region everywhere.
* The claim that the trained policy dominates the frontier is withdrawn; the pair filter beats it
  on held-out phrase queries at matched storage.
* The planner (R182) and joint selection (R183) are reported as negative or mixed results rather
  than as wins.
* Quotient indexing is reported as a *cost* on documentation histories instead of a general win.

## Objections that cannot be fixed without new research (explicitly out of scope)

* A complete-system comparison against TimIR, WikECD or a commercial temporal index.
* Human-query workloads with relevance judgements.
* Cold-cache, device-level IO, or power-loss durability.
* A crossover text type (legal, medical, non-English) or a transfer test of a *fitted* policy.
* Any claim that the archive reduces answer errors or hallucinations.

## Poster-specific blocker

The poster's stated primary evidence (R95, R98, **R194–R196**) does not exist as committed
experiments: there is no `experiments/round-194`, `round-195` or `round-196`, and no result JSON
for R95/R98. `research/POSTER_FIGURES/README.md` records this. The poster cannot cite those
rounds until they are executed; the only poster figure in this repo is generated from R184 and is
labelled as paper evidence reused, not poster evidence.

## Recommendation

Publishable as a carefully bounded systems-and-measurement paper whose contribution is the
joint accounting and the reconstruction bound, provided the abstract leads with the bound, the
Git and quotient negatives stay in the results, and the query-provenance caveat stays in the
limitations. Not publishable as a paper claiming compression or latency superiority.
