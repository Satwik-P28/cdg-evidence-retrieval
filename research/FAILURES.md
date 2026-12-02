# Failures and rejected mechanisms

Every entry is preserved as measured; nothing here was rewritten to make the
narrative cleaner.

## F1 — Residue certificates (R247–R250)

Modular positional certificates bound phrase frequencies soundly but are 13–14%
larger than exact postings under one codec on every tested layout, and slower.
Status: rejected. Modulus tuning is not a research priority.

## F2 — Temporal certificate comparison (R249)

The original comparison gave independent snapshots no compression while sparse
and XOR corrections received DEFLATE. Re-evaluated under one codec in R251, the
savings survive but shrink; the defect is recorded in
`research/round-249/` and re-presented in `research/round-268/REPORT.md` §2.2.

## F3 — R242 negative controls (R242, re-audited R268)

The declared control mutates frame byte 4, which is always malformed on the
committed evidence (954/954). It therefore never tests the interesting class.
A stratified sweep shows that 26% (and 49% under random flips) of single-byte
mutations produce *valid* frames that decode to *different* source bytes; the
codec does not detect them because no content checksum is written. The 196/200
CI result remains unexplained (hypothesis: inert flips). `research/round-268/REPORT.md` §2.1.

## F4 — `(F-1)(m-1)` boundary bound as stated (R269)

False when `F` counts copied intervals; counterexample `A = "aa"`,
`B = "aaaa"`, copies `(0,0,2)`,`(0,3,2)`, `m = 2`. Corrected to `S = number of
maximal segments`. The corollary `|H_L| <= min(n, |Lit| + 2(L-1)(S-1))` was
checked under the corrected reading.

## F5 — Halo primary kernel as the retrieval path (R255, re-measured R270)

The halo is 11.5% larger than the literal region and the boundary-scan kernel is
5–13× slower than the copied-count kernels on AP. Count-only transport through
boundary scans is not competitive on its own; the copied kernels must carry the
query and the halo must serve only uncopied material.

## F6 — Bounded differential rows as a default (R260, reproduced R271)

In the `fragmented-shift` regime `K_delta = 135 > K_row = 128`: differential
correction can exceed the cost of full rows. No blanket preference is justified;
the choice must be measured per history.

## F7 — Analytical dispatch (R272)

Median regret is 1.0 but the tail is 5× at p95 and 33× at max, at 2–40 µs per
query. The measurement scale is below the resolution at which the selector's
estimates matter, and only `touched`/`visited` carry query information. Recorded
as a null result, not as a tuned selector.

## F8 — Persistent coverage-vector tree (R267, inherited)

Larger compressed plans and ~2× enumeration time. Not revisited in this
campaign; no new evidence motivates it.

## F9 — Selective prefix materialization (R290)

Both rankings (`frequency`, `benefit_per_byte`) are 0.01–0.1% larger than shared
contexts in every cell and 0.87–1.75× the median query time, on CPython and tz. The
selected prefixes are built from the dev half of the query plan and gain nothing on
the held-out half. Cheaper bytes and cheaper queries do not follow from materializing
"hot" contexts at a fixed budget. Direction stopped.

## F10 — Materialized counts are dominated (R290)

The independent and shared materialized-count arms (C, D) are 1.9–2.7× larger than
shared contexts and never smaller, at 0.0011–0.023 ms per query. That speed is real
but the front-coded array (E) is both faster and 50–70% smaller than D, so C and D
are dominated on both axes. Their byte-identical payloads also confirm that "shared"
changes access structure, not content.

## F11 — Dense per-vector body encoding (R270, retired R290)

The R270 body stores `V` entries per vector, zeros included, wasting 66–78% of body
bytes and multiplying `V − nnz` times per visited vector. Retired in favour of the
sparse `nz_pos`/`nz_val` layout. This is the concrete content of erratum E5: the
kernel that was reported as sparse was dense.

## F12 — `highlight()` cannot count overlapping phrase instances (R292)

FTS5 marks *token ranges* for `highlight()`/`snippet()`, so instances that overlap
or abut merge into one marked region. On a periodic phrase with ten instances three
tokens apart, `highlight()` returns one marker. Presence is unaffected (628/628).
Exact counts therefore come from a positional structure or a source scan, never from
marker counting. Pin: `test_highlight_merges_overlapping_instances`.

## F13 — The token-id FTS5 control is unresolved (R292)

The fixed-width base-36 token-id index agrees with the oracle at `m = 1` only and
disagrees for every multi-token phrase. Since pretokenized direct text is already
faithful, the control is unused and its failure is recorded undiagnosed rather than
explained away.

## F14 — R292 was cut by its deadline before the decisive comparison (R292)

The R292 handoff archive and the six historical packages were absent, so Phases 1,
5 and 9 could not run. Within the 90-minute budget the corrected baseline, the
executable archive, the four primary arms and the gate suite completed; the
positional-baseline latency, batch timing on more than one history, and the full
six-history archive matrix did not. Recorded as incomplete, not as negative.

## F15 — `highlight()` cannot count overlapping instances (R292, closed by R302)

`highlight()` merges overlapping instance ranges, so five consecutive `a` tokens
yield one marker for `"a a"` instead of four. The contentful control is retained
unchanged and the defect is pinned by a gate. The native `xInstCount` control
supersedes it: 628/628 exact counts.

## F16 — Token-ID control joined a prejoined string (R292, closed by R302)

`TokenIds.encode_doc` returned one space-joined string and `FtsControl` joined it
again, inserting a space between every character. Passing token sequences and
joining exactly once makes the control exact at every length; `NativeFts` rejects
a prejoined string so the defect cannot silently return.

## F17 — Independent per-record source frames are larger than the bundle (R307)

4,008,765 B vs 2,995,442 B (+33.8%) on Europe: record-level independence loses
cross-revision sharing. Recorded as a negative; the shared-dictionary and bounded
delta stores are the candidates that actually beat the bundle.

## F18 — R293–R299 packages absent, nothing integrated (R308)

Only `research/round-290/292/300` exist in the workspace and in Git history. No
graph-constrained or spectral representation was integrated and no number from
those rounds is reproduced from prose. The baseline repair proceeded
independently, as required.


## Reconciliation note

The R294-R300 integration branch is now present in this tree; the R308 package-absence finding described the earlier workspace, not this branch. R294 negative and positive results remain in [its report](round-294/REPORT.md). The full earlier failure registry is preserved under reconciliation/.
