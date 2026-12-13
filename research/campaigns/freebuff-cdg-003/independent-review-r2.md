# Independent review of CDG-FB-003-R2 — accepted

Status: **accepted as a bounded negative result.**
Review target: `68470bfda9a8ce08adf08a4b113c5aeb44c9a20a`.
Evidence revision: `c74eb25ea167a2b351a11a9e9f3189023397a442`.
Date of record: 2026-12-13.

This file attaches the independent review to the campaign record. The reviewer
ran no tests, benchmarks or hosted CI. The measured numbers remain
author-reported. The review covers documentation and evidence reconciliation,
not execution of the original measurements.

## Verdict

> Final disposition: ACCEPT AS BOUNDED NEGATIVE RESULT at
> 68470bfda9a8ce08adf08a4b113c5aeb44c9a20a. The seven documentation blockers
> are closed. The negative result is accepted within its stated experimental
> boundaries. CDG-FB-003 is scientifically closed as a bounded negative result.
> Do not reopen this campaign merely to pursue the original performance target.

## Conclusions the review found constrained

The revised documents sufficiently constrain the scientific conclusions:

- Statistical equivalence: not established or claimed.
- Causal representation advantage: not established.
- Controlled pairing: explicitly disclaimed.
- Prospective confirmation: explicitly disclaimed.
- General feature equivalence: replaced with common-operation scope.
- Independent reproducibility: explicitly disclaimed.
- Algorithmic novelty: not established.
- General superiority: not established.

## Checks the reviewer reported

The reviewer retrieved and inspected every file, compared the revisions, checked
all twelve artifact blob identifiers, confirmed the executable benchmark bodies
are unchanged, and independently verified the bootstrap arithmetic.

> Artifact and revision integrity is verified: two commits ahead of R1, five
> ahead of the evidence revision, seven changed files, zero changed measurement
> artifacts, zero changed production files, all three benchmark executable
> bodies unchanged, and all twelve retrieved artifact blobs match the recorded
> evidence identifiers, with no counterexample witness changed. This establishes
> that the documentation repair did not modify the committed evidence; it does
> not establish the provenance or execution of the original measurements.

## Three editorial notes

The reviewer listed three minor precision points and said none blocks
acceptance:

> paired_ci.py:5-6 refers to thousands of within-block queries when the cohort
> blocks contain about 60 queries. adaptive_bench.py:9 says validation occurs
> before any timing, when strictly it occurs before query timing because store
> construction is timed separately. results.md:281 and
> reconciliation-addendum.md:225 use variants of reproduces the result, which
> should be read as similar observed outcomes from the constant control, not
> independent reproduction or demonstrated equivalence. These are precision
> issues, not defects.

All three are applied in the administrative commit that carries this file. The
docstring now says "roughly 60". Validation is placed before query timing, with
store construction timed separately. Both prose locations now describe a similar
observed outcome, not independent reproduction or demonstrated equivalence.

## Authorised register wording

The following wording is recorded in `research/campaign-register.md`:

> CDG-FB-003: Accepted bounded negative result. Status: Provisional negative
> result accepted following independent documentation and evidence
> reconciliation. Independent experimental reproduction remains outstanding.
> Evidence revision: c74eb25ea167a2b351a11a9e9f3189023397a442. Accepted
> documentation revision: 68470bfda9a8ce08adf08a4b113c5aeb44c9a20a. On the
> measured frozen BIPs cohort, CDG positional recorded active-scope phrase-count
> p50 latency of 0.0183125 ms and durable storage of 567,606 bytes. Native
> SQLite FTS5 with Zstd-compressed varint span storage recorded 0.0208125 ms and
> 588,290 bytes. The observed CDG count speedup was approximately 1.137x, with
> 3.52% lower durable storage. The stated joint target of 1.25x active-scope
> phrase-count speed and 20% lower durable storage was not achieved. Against the
> R300 gap configuration, CDG recorded approximately 1.587x faster count latency
> and 6.75% greater durable storage. This is an observed latency/storage
> trade-off, not dominance. Compact representation reduced storage in the
> evaluated configurations but increased active-scope count latency and measured
> constant-compact update costs. The selected learned policy did not demonstrate
> an advantage over the constant all-compact control under the reported
> measurement conditions. Adaptive lifecycle cost accounting remains incomplete.
> PEPS and RFCS constitute repository-disjoint, repeatedly evaluated
> out-of-family results, not untouched prospective confirmation. Bootstrap
> intervals are descriptive block-index resampling results from sequentially
> executed arms. Independent documentation review closed R1-B1 through R1-B7 and
> verified preservation of the committed measurement artifacts. This acceptance
> does not certify independent experimental reproduction, implementation
> correctness, statistical equivalence, causal representation advantage, general
> algorithmic superiority, novelty, cryptographic authentication or power-loss
> durability. The campaign is closed as a bounded negative scientific result.
> Stronger claims require separately identified evidence and a new evidence
> revision. Merge clearance is a separate engineering decision.

## Remaining open, not blocking

Independent execution of the 174 tests, an independent randomized oracle
campaign, independent verification of the 180 baseline cases, hosted CI, the
original per-query baseline timings and per-query oracle records, an untouched
prospective confirmation, controlled replicated measurements, complete adaptive
lifecycle costs, concurrent migration and power-loss behaviour, upstream corpus
provenance, and novelty with prior-art clearance. No further documentation
repair or benchmark campaign is required for this disposition.

## Closure checklist

| action | status |
|---|---|
| Record the accepted disposition in the campaign register | Done in `research/campaign-register.md`. |
| Attach this review to the campaign record | Done: this file. |
| Preserve the original evidence revision without modification | Done: every measurement artifact blob still equals its `c74eb25` blob. |
| Keep merge clearance separate from scientific closure | Recorded here and in the register; no merge was made. |

The accepted documentation revision is `68470bf`. The administrative commit
that adds this file and the editorial fixes comes after it. It changes no
measurement artifact and no production file.
