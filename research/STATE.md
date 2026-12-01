# Active CDG research state

Branch `research/round-290-primary-factorization`, parent
`281acace6aa3e4af1323d29521a7b62a3fa6c5dc` (`research/consolidated-next`).
Read [the R290 report](round-290/REPORT.md) for measurements,
[the errata](round-290/ERRATA.md) for corrections, and
[the architecture contract](ARCHITECTURE.md) for what may change.

Publication `54e9ac1` is frozen; `main` `bb459f3` is untouched. Nothing here is
merged.

## Established

| Direction | Status | Evidence |
|---|---|---|
| Bounded source decoding | supported on named histories | [R242](round-242/FINAL_CLAIM_LEDGER.md); CI mutation discrepancy unresolved |
| Exact coordinate transport | storage Pareto improvement, latency tradeoff | [R253](round-253/REPORT.md), [R254](round-254/REPORT.md) |
| Exact primary/secondary counting | mathematical identity, exhaustive finite tests, real histories | [R269](round-268/PROOFS.md) + [errata](round-290/ERRATA.md), [R270](round-268/REPORT.md), R290 |
| True sparse dual execution | exact, smaller and faster than the dense R270 layout | [R290](round-290/REPORT.md) §7.1: 24 cells, 0 mismatches |
| Primary-context factorization, front-coded (arm E) | smallest exact primary representation measured | [R290](round-290/REPORT.md) §7.2: 2–4× smaller than B |
| Complete archives vs matched FTS5 | 34–57% smaller on the same revisions | [R290](round-290/REPORT.md) §7.3; semantics differ, see caveat |
| Modular residue certificates | rejected on tested workloads | [R250](round-250/REPORT.md) |
| Dual copied counts as complete retrieval | still unproven | R270 + R290; no ranking or end-to-end measurement |
| Dispatch | no reliable winner | [R272](round-268/REPORT.md) |
| Cross-length vector sharing, R256–R267, R286–R289 | **not imported** | the six supplied archives are absent from this workspace |
| R242 CI mutation discrepancy | unresolved, speculative | fixture unavailable |

## Rejected this campaign

- Selective prefix materialization (arm F, both rankings): never smaller than shared
  contexts, 0.01–0.1% larger, no reliable speed gain. Direction stopped.
- Materialized count arms (C, D): 1.9–2.7× larger than B, dominated by E.
- Dense per-vector body encoding: 66–78% of body bytes wasted. Retired.

## The single next decisive experiment

Batch sizes 1, 4, 16, 32, 64 on these same frozen histories. Every measurement so far
is single-query and resident, so the frontier claim is kernel-only; batching is the
first axis that can change the latency side of it. Run it before any new compression
idea, and extend the same run to `L=16` and to tz `r291` (whose complete-archive stage
the deadline cut). Import the six archives first if they become available; do not
substitute summaries for them.

## Standing rules

Do not edit historical reports or raw artifacts; append. Do not merge into `main` or
touch the publication branch. Do not claim novelty, ranking quality, cold-I/O
behaviour, production readiness, or verification. Untimed arms are unclassified on a
two-axis frontier. `overlap_bad > 0` is not a correctness failure (ERRATA E11).
