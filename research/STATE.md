# Active CDG research state

Branch `research/round-302-310-competitive`, created at
`0e7686d78c13c123d53e3a7bca4ecf035266199d`
(`research/round-300-baseline-strengthening`). Publication `54e9ac1` is frozen;
`main` `bb459f3` is untouched. Nothing is merged.

Read [the R302–R310 report](round-302/REPORT.md) for the repaired baselines, the
matched six-cohort comparison, the historical ranking fixture and the bounded
source store; [R292](round-292/REPORT.md) and
[the R292 correction](round-292/CORRECTION.md) for the archive and the FTS5
defect; [R290](round-290/REPORT.md) for the sparse/primary measurements.
[R300](round-300/REPORT.md) audit entries F13 and the SQL caveat are now closed
by R302/R303.

## Reconciliation

This branch has both R294-R300 and R302-R310 histories as parents. The source files and artifacts are imported, not rerun. The former FTS5 report and raw files are retained at both their original paths (required by R302) and the distinct R292-FTS5 paths. R294 source and campaign results are retained separately. R294 state, failure ledger and conflicting experiment records are preserved in reconciliation/r294/. The previous missing-package finding no longer describes repository availability. Cross-branch scientific integration and benchmark reproduction are still outstanding.

## Established after R302–R310

| Direction | Status | Evidence |
|---|---|---|
| Native FTS5 exact phrase counts | **works, exact** | contentless `detail=full` + `xInstCount`; 628/628 R292 queries + 120-query extension, all lengths 1–16, tokens split 0 |
| Token-ID FTS5 control | **fixed** | R292 joined a prejoined string; token sequences joined once give 628/628 exact |
| Tuned positional baseline | **0.384 ms** median on 61 frozen Europe queries | gap cursor, byte-equal body, 5 paired reps; SQLite self-join re-run at 487 ms (1 rep, historical) |
| Gap cursor tail | implementation artefact | adaptive dense bitsets: 0.339 ms median, p95 2.65 vs 17.87 ms |
| Matched complete archive | **12.6–22.5 % smaller and 2.0–4.4× faster than tuned positional** | six cohorts, byte-identical source + catalog sections, 0 wrong |
| vs native exact FTS5 | **1.7–3.2× smaller, faster median in all six cohorts** | same matched accounting; FTS5 needs no separate lexicon, CDG is count-only |
| CDG D | **nondominated** | 7–12 % larger than G, 1.2–1.8× faster; never classified as dominated |
| Historical ranking | **exact as-of ranking** | 3 documents, 192 dated revisions, 9 cutoffs, document and version workloads, independent oracle, 0 wrong |
| Bounded source store | **shared dictionary −52.1 %, 172× fewer read bytes**; bounded delta −82.5 %, depth ≤ 7 | Europe, 64 records, identical bytes; every excerpt exact |
| Independent per-record frames | **negative** | +33.8 % over the R292 bundle: loses cross-revision sharing |
| Git packfile | external reference only | 255,553 B but whole-pack read and external process |
| R293–R299 integration | **code and artifacts imported; scientific integration pending** | no new measurements claimed |

## Rejected or corrected this round

- The 7,000× latency improvement: it was SQL execution overhead. Against a tuned
  cursor the exact-count advantage is 5.0× median / 2.4× p95 on Europe.
- `highlight()` as an occurrence counter: merges overlapping instances; retained
  unchanged with a pinning test.
- R292's `single_cutoff`/`complete_corpus` ranking domains: contained every
  revision and were not as-of retrieval; replaced by the dated fixture.
- R292's `sources()` as bounded access: it decompresses the whole section and all
  inner frames; the measured replacement is the shared-dictionary/bounded-delta
  store.
- Translation-normalized positional shapes (R301), modular residue certificates,
  persistent coverage-vector trees, universal endpoint plans, selective prefix
  materialization, kinetic differential sequence coding, graph basis selection:
  retired, not revisited.
- "Adaptive bitsets are archive storage": no, they are derived resident cache and
  are reported separately.

## Next decisive experiments

1. **Wire the shared-dictionary source store into `Archive.sources()`** and
   re-measure the complete archive bytes, since sources dominate every cohort
   (Europe: 2.99 of 3.41 MB). The storage win is larger than any primary-arm
   difference measured so far.
2. Measure partial-range excerpt projection (byte-range reads inside a record)
   rather than whole-revision excerpts.
3. Run the full 1,2,3,4,8,16 matrix and batch sizes 1/4/16/32/64 on the six
   cohorts; this round used 1,2,4,8 and `per_bucket=2` for the cohort matrix.
4. Test the R293–R299 graph-constrained representation **only if** its packages
   appear; it must beat signed spectra and the R292 count structure on the
   repaired baselines, not on its own control.

## Standing rules

Do not edit historical reports or raw artifacts; append. Do not merge into `main`
or touch the publication branch. Do not claim novelty, ranking quality, cold-I/O
behaviour, production readiness, or verification. Untimed arms are unclassified on
latency. A count-only representation is not functionally identical to a positional
index.
