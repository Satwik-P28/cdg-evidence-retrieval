# R238–R245 — execution status

The brief makes P1 conditional on P0 surviving and P2 conditional on time, and caps
pre-submission experimentation at one hour. P0 (R233, R234, R235, R236, R237) was executed
and is reported in its own rounds. This file records, per round, what was actually done, why
the rest was not, and what exactly would falsify the remaining hypotheses — so that the
deferral is auditable rather than vague.

| round | status | evidence produced |
|---|---|---|
| R238 exact compressed-domain phrase retrieval | **not executed**; design and falsification criterion below | none |
| R239 cross-layer information sharing | **partially executed**: one interaction measured (term-major anchor + shared map), rest rejected on measurement | R235, §3 |
| R240 physical storage and access optimisation | **partially executed**: the representation selector was replaced by a measured sweep; no optimiser implemented | R235, R237 |
| R241 native execution | **not executed** (no offline native codec available) | negative N54 |
| R242 multi-domain validation | **not executed** (no network dataset access in this environment) | negative N53 |
| R243 external baselines / independent oracle | **partially executed**: independent oracle yes (`verify_all`), external systems no | R235 §2, N54 |
| R244 RAG evidence retrieval | **not executed** | none |
| R245 adversarial review | **executed as a document** | `research/advancement/FINAL_REVIEWER_REPORT.md` |

## R238 — exact compressed-domain phrase retrieval

Design under test: retrieve anchor occurrences of the phrase, keep those whose complete span
survives inside unchanged regions, drop those touched by edits, search only inserted/modified
target regions, and evaluate boundary-spanning occurrences with an `m−1` halo.

What the sprint's measurements already say: the projection *can* answer this without a new
mechanism — `count_phrase` intersects three projected term lists and is exact — so R238's
value would be in avoiding the per-term projection when the phrase survives unchanged
(R235's `long_phrase` family is 6.18× the control's median, the worst family measured).
Falsification criterion: construct a phrase whose surviving span crosses an edit boundary
with an `m−1` halo; if the halo is insufficient, the "survives inside unchanged region" test
is wrong and a counterexample must be published. This is the single most valuable unexecuted
item, because R235 localises the remaining cost exactly there.

## R239 — cross-layer information sharing

Executed part: one interaction (term-major anchor store + one shared composed map per
revision) was implemented and measured and is the only change in this sprint that moved the
Pareto front. Rejected on measurement: exact-content dedup of anchors (0 duplicates on both
corpora, so no bytes to eliminate), and the R213-style persisted phrase corrections (already
falsified: correction volume, not placement, was the failure). Not attempted: tf-events +
positional checkpoints in one layout (the tf-event index alone costs 16,838 µs median,
which is more than the whole compact index), and joint source/index anchoring (the brief's own
warning applies: it was never shown to be cheaper).

Mandatory simple baseline for any future sharing claim: independent compact positional
postings + exact-content sharing + native decoding + bounded source compression. This sprint
does **not** beat that baseline on latency at equal memory, and says so.

## R240 — physical storage and access optimisation

Executed part: the representation decision was reduced to one dimension (block size `k`) and
swept with complete finalized file sizes and per-term activation, instead of an optimiser
over estimated payload costs. Not executed: greedy/swaps/beam/dynamic programming/MIP
comparisons, append costs, 1/16/64 MiB budgets. The reason is that the sweep already shows
the frontier is one-dimensional on this workload; an optimiser would have had nothing to
reorder. A future round should revisit only if multiple decision units (document family,
stable interval, content class) are combined.

## R241 — native execution

Not executed and not faked. No FastPFor / Stream VByte / PISA / CRoaring implementation is
vendored and none can be built offline in this workspace; the R224 profile attributes 1.5% of
runtime to SQLite and the rest to Python-level decoding, so a native varint decoder would
plausibly help the projection more than the control (which decodes tuples of Python ints),
but that is a prediction, not a measurement, and no claim rests on it. Recorded as N54.

## R242 — authentic multi-domain validation

Not executed. No network access to public datasets in this environment; the two corpora
available (AP, Flask docs) are the same two used throughout the programme, so no prospective
or cross-domain claim is made. The generalization report therefore reports **two domains**,
both previously examined, and classifies them at tier 3 (document-disjoint evaluation) — never
tier 4. Recorded as N53.

## R243 — strong external baselines and independent verification

Executed part: an independent oracle. `verify_all` recomputes every position list from the
token streams by a different path than the archive reader and compares 9,028,300 (term,
revision) cells on AP and 930,657 on Flask, for four layouts each, with 0 diffs; plus 20
adversarial tests (corruption of frames, rows, headers, offsets; no-future-information;
block-directory coverage; layout parity). Not executed: PISA/Lucene/xdelta3/WikECD
comparisons, which are not executable offline. The only external comparator is the project's
own compact positional control, which is internally the strongest available and is given its
best implementation (R224's fix).

## R244 — RAG evidence retrieval

Not executed: no evidence-annotated dataset is available offline, and the brief requires
authentic annotated datasets (SciFact/QASPER/HotpotQA) rather than substitutes. R196's
weak-baseline defect therefore remains open. No evidence claim is made in this sprint.

## R245 — adversarial review

Executed as `research/advancement/FINAL_REVIEWER_REPORT.md`: each contribution is evaluated
separately for originality, rigor and significance, with the top remaining objections stated
and marked resolved or unresolved on the evidence actually collected.
