# Documentation claims audit

Records every claim this consolidation changed or removed, and why. Authority is the merged claim
ledger at `research/validation/integrated-archive/claim-ledger.md` (PR #153, approved head
`98700b6`, tree `aee1773`). Nothing here alters an experimental artifact or a report.

The audit covers `README.md`, `docs/focus-project-description.md` and
`docs/focus-technical-dossier.md`. `docs/research-decisions.md`, `docs/methodology.md` and
`docs/provenance.md` were reviewed and left unchanged: they already carry their own limits and make
no claim contradicted by the ledger.

## 1. Removed or rewritten

| # | File | Was | Now | Why |
| --- | --- | --- | --- | --- |
| 1 | `README.md` (selected results, R32) | "**24.5 ms** vs. **475.6 ms** median update time (~**19.4x** speedup)" | Timing removed from the table; a note says update times are **not reported as a speedup**, with a pointer to this audit | Legacy-baseline speedup claim. The control rebuilds every segment, so the multiple measures the absence of incremental reuse in the baseline, not an efficiency of the design. |
| 2 | `README.md` (What I learned) | "The next fair comparison is custom content-addressed segments against a strong incremental SQLite/FTS5 baseline…" | States that the comparison was run in R129/R130 and R147–R152, that the advantage narrowed to 1.3–1.4%, and that the programme is closed | The sentence described as future work something that has since been done and adjudicated; leaving it presents a settled question as open. |
| 3 | `README.md` (top) | No mention of the integrated-archive disposition | New "Consolidated status" section with the `CLAIM NARROWED` disposition and links to this directory and the ledger | The repository's front page did not state the project's final research status or its strongest qualification. |
| 4 | `docs/focus-project-description.md` (resume bullet) | "measured **74.5% less retained storage and 19.4x faster median updates**" | "measured **74.5% less retained storage**… No speedup is claimed" | Same legacy-baseline speedup claim, in the bullet most likely to be quoted. |
| 5 | `docs/focus-project-description.md` (main description) | "median update time fell from 475.6 ms to 24.5 ms in the controlled replacement workload" | Timing sentence replaced by the baseline caveat; storage comparison retained | Keeps the defensible result and removes the speed framing. |
| 6 | `docs/focus-project-description.md` (what is not established) | "The 19.4x comparison uses a deliberately rebuild-everything control…" | "The 74.5% storage comparison uses a deliberately rebuild-everything control… and the round's update timings are not reported as a speedup" | The caveat must name the claim that is actually made. |
| 7 | `docs/focus-technical-dossier.md` (§2 evidence map) | "~19.4x median replacement update speedup" | "*Update-time observation — withdrawn as a claim*… **no speedup is reported**" | Same claim, and the dossier is the document a technical reader checks numbers against. |
| 8 | `docs/focus-technical-dossier.md` (§6) | "Most important next experiment" presented as the plan | Same plan, now prefixed with its **status**: the storage half was run and narrowed the claim; the discovery programme is closed; the retrieval/QA half was not completed | Prevents a closed programme's plan from reading as current direction. |

No other sentence in these three files was rewritten. In particular, every storage number, every
scope qualifier, the "trust boundary" paragraph, the "risks" list and the interview material are
unchanged.

## 2. Reviewed and retained, with the qualifier that protects them

| Claim | Where | Why it stays |
| --- | --- | --- |
| R32: 1,174,447 B vs 4,602,314 B (74.5% less) | README, FOCUS brief, dossier | A storage result against a control that is explicitly described as rebuilding everything, and labelled as such in all three places. |
| R30: 291,755 → 197,547 B (32.3%) | README | Measured on five local documents with 18 query comparisons; already says "Not novel indexing". |
| R25: 46/100 vs 33/100 at top 2 | README, dossier | Closed-world HotpotQA-derived set; the Python full-corpus reproducer is explicitly noted as not independently run. |
| R110: 224.84 → 106.00 ms decoder time | README | A self-comparison against its own previous decoder, and the same sentence says it "remained roughly four times slower than scalar varint". Not a superiority claim. |
| R52: 178 → 31 µs cached hot-trace lookup | README | An intra-implementation change with unchanged cache pages; timing is labelled as a short warm sample. |
| R120: 123 µs vs 604 µs repeated-head | README | Comparator is named, and the same sentence records that native active snapshot (60 µs) is faster. |
| R117/R121/R122 index-only storage results | README | Labelled index-only; R121 states the external index is 14.95% larger than native FTS5 and keeps native as default. |
| R156/Phase 0.1: 12.44% synthetic, 0.0042 pp co-access | README | Already reports the negative mechanism result and the unpassed falsification gate. |
| "No peer-reviewed publication or claimed state-of-the-art result" | README status line | Accurate and load-bearing. |

## 3. Statements checked against the ledger and found correct

| Statement | Ledger reference |
| --- | --- |
| The integrated claim did not reach 20% against the strongest matched incumbent | C1, C7; report §3 |
| Deduplication, not compression, drives the 28.63% | C1 (index factor 99.35%, interaction 0 B) |
| Source compression is a separate, real result at −32.6984% payload | C3 |
| Against strong delta controls the advantage is 1.3–1.4%, and a depth-8 chain is smaller | C7 |
| The quotient index is +1.50% larger on CLARK | C8 |
| Query latency is a mixed trade-off (+2.30% median), not a speedup | C5 |
| No independent reproduction exists | report §7; `independent-reconstruction.json` scope note |

## 4. Not changed, deliberately

- **`research/rounds/**`, `experiments/**`**: no artifact or report was edited. R32's own report still
  contains its update-time numbers; the change is to how the repository *presents* them.
- **Phase 0.1 artifacts**: untouched. Their estimator presentation (issue #151 item 4) is listed as
  pending work in the [maintenance plan](maintenance-plan.md) because applying it would edit Phase 0.1
  files, which the programme decision prohibits without explicit authorization.
- **`docs/research-decisions.md`**: dated decision log; editing it would rewrite the record rather
  than correct it.
- **`MANIFEST.json`**: flagged as a historical snapshot in the README and in the maintenance plan,
  not regenerated here.
