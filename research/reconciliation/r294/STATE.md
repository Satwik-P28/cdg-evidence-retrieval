# Active CDG research state

Branch `research/round-292-baseline-audit`, created at
`f380ef158fe36ed5c3aa105f50207558e1926e11`
(`research/round-290-primary-factorization`), rebased onto the remote branch tip
`8e2575c`, whose 26-line handoff summary is preserved verbatim as
[round-292/HANDOFF.md](round-292/HANDOFF.md). The handoff package bytes were never
in Git and are absent from this machine.

Read [the R292 report](round-292/REPORT.md) for the corrected baseline, the
executable archive and the measured comparison, [the FTS5 correction](round-292/CORRECTION.md)
for what R291 got wrong, [R290](round-290/REPORT.md) for the sparse and primary
measurements that still stand, [the R290 errata](round-290/ERRATA.md), and
[the architecture contract](ARCHITECTURE.md).

Publication `54e9ac1` is frozen; `main` `bb459f3` is untouched. Nothing is merged.

## Established after R292

| Direction | Status | Evidence |
|---|---|---|
| Bounded source decoding | supported on named histories | [R242](round-242/FINAL_CLAIM_LEDGER.md); CI mutation discrepancy unresolved |
| Exact coordinate transport | storage Pareto improvement, latency tradeoff | [R253](round-253/REPORT.md), [R254](round-254/REPORT.md) |
| Exact primary/secondary counting | mathematical identity, exhaustive finite tests, real histories | [R269](round-268/PROOFS.md) + errata, [R270](round-268/REPORT.md), R290, R292 |
| True sparse dual execution | exact, smaller and faster than the dense layout | [R290](round-290/REPORT.md); R292 re-verified through serialized plans |
| Front-coded arm E | **not** the smallest exact primary structure at L=8 | R292 §4: africa L=8 G 124,242 / GD 124,482 / E 142,753 / D 256,321 B; at L=4 D is smallest (67,722 B) |
| Grouped sparse multiplicities | exact, 13–27% smaller than arm E at L=8 | R292 §4, two histories; no batched-kernel timing yet |
| Grouped temporal (second-difference) contexts | rejected | R292 §4: within 0.2% of plain gaps in both directions. Direction stopped |
| FTS5 phrase semantics vs the project tokenizer | **agree** on all six frozen histories | R292: 628/628 presence, `tokens_split_or_dropped = 0`; R291's disagreement was a reference-row mapping defect |
| Complete archives vs matched FTS5 | 2.3–2.6× smaller than source + contentless FTS5 | R292 §6, two cells |
| Complete archives vs source + gap postings | 34% smaller **and** ~7,000× faster on `tz europe` | R292 §6: 3.41 MB / 0.056 ms vs 5.14 MB / 391.4 ms; positional arm is an untuned SQLite join |
| Cross-length vector sharing (R286–R289) | **not imported** | handoff archive absent from this workspace |
| R242 CI mutation discrepancy | unresolved, speculative | fixture unavailable |

## Rejected or corrected this round

- The R291 FTS5 baseline: reference row folded into the version domain. Artifact
  preserved, correction published.
- Exact counts from `highlight()` for overlapping instances: impossible, it marks
  ranges. Presence is unaffected.
- Selective prefix materialization (arm F, R290): still rejected.
- "Materialized arm D is dominated": wrong on storage here and already wrong on
  latency; it stays a legitimate baseline.
- Token-id encoding: agrees only at m=1; unresolved, unused.

## The single next decisive experiment

**Rebuild the positional baseline as a tuned gap-list cursor** (pure-Python
intersection over decoded postings, no SQL) and time it on the same 61 frozen
queries, then finish the africa and cpython cells the deadline cut. The SQL
positional join measured 391.4 ms/query against the archive's 0.0559 ms; until a
cursor implementation is measured, the 7,000× gap cannot be attributed to the
representation rather than to SQL. Import the R292 handoff and the six historical
packages first if they appear; do not substitute summaries.

## Standing rules

Do not edit historical reports or raw artifacts; append. Do not merge into `main`
or touch the publication branch. Do not claim novelty, ranking quality, cold-I/O
behaviour, production readiness, or verification. Untimed arms are unclassified on
a two-axis frontier. `overlap_bad > 0` is not a correctness failure (R290 E11).
