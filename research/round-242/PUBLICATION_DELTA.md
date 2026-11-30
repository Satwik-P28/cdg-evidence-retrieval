# PUBLICATION_DELTA.md — R242

Proposed changes to `research/paper/manuscript-v0.34.md`. The publication branch
(`acmse-2027` @ `54e9ac14`) is frozen and was not modified. The text below is written in
the manuscript's single-author academic voice and is meant to be applied by its author.
No claim of conference formatting compliance is made; the AI-use disclosure is retained
unchanged.

## 1. Abstract

**Replace** the sentence that presents content-defined chunking as dominating the source
policy, and the sentence that makes the retrieval index the universal binding
constraint, with:

> Under one byte accounting, the bounded-anchor source policy retains 5.0–12.4% of the
> source region on three documentation corpora and 3.3% on a new encyclopedic family,
> against 10.2–15.9% for individually addressable content-defined chunking. Native Git
> packfiles are smaller still, but require 10.4–23.3× worst-case decode at chain depths
> of 9–18, outside the 2.5× pointwise budget this paper evaluates. Whether the source
> payload or the retrieval index is the binding constraint depends on the corpus and is
> reported per corpus rather than asserted generally.

## 2. §4.10 (native packfiles)

**Replace** the R240 decode figures (4.3–11.9×) with the instruction-level measurement:
17.4× / 10.4× / 23.3× on cpython / bips / flaskdocs at depths 11 / 9 / 18, and note that
the earlier figures came from `verify-pack`'s delta-representation size rather than the
reconstructed length. Add: "the causal segmented layout is larger than the source policy
at every segment size measured."

## 3. §4.11 (source coding)

**Replace** the CDC comparison with the corrected accounting: one independently
addressable frame per chunk, directories charged, every revision reconstructed from the
serialized image. Report 1,601,381 / 1,483,801 / 1,133,574 B (10.23 / 13.72 / 15.93%)
and the whole-store control at 4,084–68,042× decompressor output. Keep the CDG numbers
779,812 / 607,847 / 879,533 B and the decode bound 2.04–2.32×.

**Replace** the WikECD sentence with: "WikECD 0.1.1 plans partitions from revision
lengths alone; its value is positive only when a revision changes length by more than
half, and its default time budget is expressed in squared revision counts while costs
are in bytes. For steady-size article histories it therefore selects no deltas, and the
comparison in this section is against a literal-only store, not against a differential
coder."

## 4. §4.16 (TimIR)

**Replace** any phrasing that suggests the service was reproduced with:

> The comparison reproduces the pinned TimIR SQL and Lucene scoring path at the
> component level: 288/288 exact rankings at each cutoff on two corpora. The Spring
> service itself was not started; the pinned backend requires JDK 11, MariaDB and
> MonetDB, which were unavailable in the measurement environment. The service stores no
> verbatim source copy and computes no content digest; its result commitment covers
> ordered result names only.

## 5. §5 (method and scope)

**Insert**, after the corpus description:

> The evaluation covers English technical documentation, a news-derived corpus and a
> new eight-article Wikipedia holdout. It does not cover legal, regulatory or scientific
> manuscript histories. The holdout favours the source policy on seven of eight
> articles; on the eighth, addressable chunking is 2.4× smaller.

**Insert** in the threats-to-validity paragraph:

> Timings are single-run descriptive measurements on one host with a warm page cache.
> They are not a benchmark, no speedup is claimed, and no cold-device statement is made.
> The archive has no deletion, rename, merge-parent-set or out-of-order ingestion API;
> those operations are rejected or structurally impossible and are documented as
> unsupported rather than silently approximated. An unaffiliated human reproduction has
> not been performed.

## 6. Data and code availability

**Insert**: "The R242 protocol, raw results, corrected tables, independent reference and
fail-closed verifier are in `research/round-242/`; the verifier classifies every result
file and exits non-zero on a missing, altered or unclassified result."

## 7. What is deliberately not changed

* The commitment construction, receipt format and ranking procedure are unchanged; only
  their specification is now stated exactly.
* The bounded-anchor policy and its budgets are unchanged; no parameter was retuned on
  the holdout.
* The AI-use disclosure is retained exactly as published.
* No formatting, length or venue-compliance claim is added.
