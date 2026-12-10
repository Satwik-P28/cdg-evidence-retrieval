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
| 2 | `README.md` (What I learned) | "The next fair comparison is custom content-addressed segments against a strong incremental SQLite/FTS5 baseline…" | States that **part** of that comparison was run (R129/R130, source layer, advantage narrowed to 1.3–1.4%), that the strong incremental-SQLite comparison and the end-to-end QA evaluation were **not** completed, and that the integrated confirmation was retired unexecuted | The sentence described as future work something partly done since; the replacement must not imply the whole original experiment finished. |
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
| R30: 291,755 → 197,547 B (32.3%) | README | **Historical reported measurement, not a reproduced finding.** The arithmetic is correct against the committed results file, but the five input reports are neither committed nor hash-authenticated, so no file in this checkout can be identified as those bytes; the reproduction runner classifies the experiment as a missing artifact. It stays out of the claim ledger until the inputs are authenticated. Already says "Not novel indexing". |
| R25: 46/100 vs 33/100 at top 2 | README, dossier | Closed-world HotpotQA-derived set; the Python full-corpus reproducer is explicitly noted as not independently run. |
| R110: 224.84 → 106.00 ms decoder time | README | A self-comparison against its own previous decoder, and the same sentence says it "remained roughly four times slower than scalar varint". Not a superiority claim. |
| R52: 178 → 31 µs cached hot-trace lookup | README | An intra-implementation change with unchanged cache pages; timing is labelled as a short warm sample. |
| R120: 123 µs vs 604 µs repeated-head | README | Comparator is named, and the same sentence records that native active snapshot (60 µs) is faster. |
| R117/R121/R122 index-only storage results | README | Labelled index-only; R121 states the external index is 14.95% larger than native FTS5 and keeps native as default. |
| R156/Phase 0.1: 12.44% synthetic, 0.0042 pp co-access | README | Already reports the negative mechanism result and the unpassed falsification gate. The consolidation set now quotes the stronger matched-format arm instead (see §6). |
| "No peer-reviewed publication or claimed state-of-the-art result" | README status line | Accurate and load-bearing. |

## 3. Statements checked against the ledger and found correct

| Statement | Ledger reference |
| --- | --- |
| The broad integrated claim remains unestablished; only a narrow source-layer advantage was shown, and the prospective integrated confirmation was retired unexecuted | C1, C7; report §3; `confirmation-protocol.json` status |
| The 28.63% is a combined A→D factorial effect, 99.35% of it attributable to the index factor | C1 (index factor 99.35%, source factor 0.65%, interaction 0 B) |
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

## 5. Erratum to the merged record

The merged ledger's C11 and its recovery-contract rows state "10 stages per policy" and "20
stage-checks in R129, 90 in R130". `experiments/round-119/atomic_receipts.py` defines
`STAGES = ("source", "index", "ledger", "meta", "commit")` — five stages — and R129 runs two
policies while R130 runs nine.

| Item | Merged record | Corrected |
| --- | --- | --- |
| Stages per policy | 10 | **5**: `source`, `index`, `ledger`, `meta`, `commit` |
| R129 stage cases | 20 | **10** (2 policies × 5) |
| R130 stage cases | 90 | **45** (9 policies × 5) |
| Failure model | described in places as in-process `die()` hooks, in others as a process kill | **injected subprocess termination**: the child calls `os._exit(77)` at the named stage |

Recorded here as an erratum. The archived ledger and the round reports are **not** rewritten; the
consolidation documents carry the corrected figures, and this section is the pointer for anyone
quoting the ledger's stage count.

## 6. Corrections from the PR #154 review

Second correction round, on the same branch, after review of head `3ba4e10`. Documentation only; the
disposition stays `CLAIM NARROWED` and nothing was re-executed.

| # | Where | Correction |
| --- | --- | --- |
| 1 | `README.md`, research index, this audit, technical dossier | The 20%-threshold sentence is replaced by the approved interpretation: the broad integrated claim remains **unestablished**, the source-layer advantage was narrow, and the integrated confirmation was retired unexecuted. No text implies an authentic integrated confirmation ran. |
| 2 | `README.md`, dossier §6 | Distinguishes what R129/R130 actually compared from the original R32 proposal; the strong incremental-SQLite comparison and the answer-level evaluation are recorded as not completed. |
| 3 | Research index §2.3, handoff §2 | The 28.6285% is described as the **combined A→D factorial effect**, with 99.35% attributable to the index factor and 0.65% to the source factor — not an index-only intervention. |
| 4 | Research index §3, consolidation README | Phase 0.1 reports **matched-format arm B at budget factor 2**: **10.042701%** headroom, co-access **0.003203 pp**, **2/1,000** nonzero; native-format arm C at budget 1.25: **3.0114%** and zero. The diagnostic arm's 12.44% / 0.0042 pp is labelled as such, and headroom is identified as a modeled weighted-objective reduction. |
| 5 | Capabilities 3a/3b, index §2.5, handoff §1 | Byte-span receipts (R32: generation, digest, byte range) and whole-revision rank receipts (R119/R151: revision, digest, score, query, cutoff, ledger prefix) are separated. Neither is presented as carrying the other's fields. |
| 6 | Capabilities 3a/3b, index §2.5, handoff §1 | **Superseded by §7.** This round scoped a single "different-generation refusal" rule to both forms; the correct contracts differ (see §7 item 1). |
| 7 | Capabilities 5, index §2.5, handoff §1, this audit §5 | Recovery evidence corrected to **five** stages per policy, **10** stage cases in R129 and **45** in R130, with the failure model named as injected subprocess termination (`os._exit(77)`). Ledger erratum recorded. |
| 8 | Maintenance plan §5 | Removed "green with the native extension". Recorded: 177 tests / 2 failures / 1 skipped by default; 177 / 0 / 3 skipped under the bypass; full native suite **not re-executed**. |
| 9 | Handoff §1 | Removed the claim that exact addressability inherently costs a second copy; R30's contentless FTS5 is cited as the counter-example, with the lesson stated as avoiding duplication. |
| 10 | Maintenance plan §1, §2, §5 | #114 is "retired with unmet objectives" naming the unfinished PISA comparison and answer-level validation; three issue closures (not four) with #151 open; Q-EPIC moved to owner review; totals reconciled to **9** closures and **9** owner decisions. |
| 11 | Maintenance plan §3.1, §5 | Schedule totals reconciled to **10** pauses and **2** retentions. |
| 12 | Maintenance plan §3.2 | Trigger attribution corrected: 16 Actions runs at this PR's head, **all `pull_request` events**, not 13 `push`-triggered runs. Containment recommendation now covers `push`, `pull_request` and `schedule`, and stays in a separate PR. |
| 13 | Handoff §4 | Each transfer hypothesis now states its first evidence gate; the assumption that TraceJIT traces are repetitive is removed, and no transfer is described as observed in either project. |

## 7. Corrections from the second review of PR #154

Third correction round, on the same branch, after review of head `4771204`. Documentation only; the
disposition stays `CLAIM NARROWED` and nothing was re-executed.

| # | Where | Correction |
| --- | --- | --- |
| 1 | Capabilities 3a/3b and the note beneath the table, index §2.5, handoff §1, this audit §6 item 6 | The assertion that both receipt forms share one generation-mismatch refusal rule is **removed**. Byte-span receipts (R32) require equality between the receipt generation and the reader's manifest generation, plus source-digest and range validation (`incremental_store.read()` raises `stale receipt` on a generation or digest mismatch). Historical rank receipts (R119/R129/R151) do **not** require the current archive generation to equal the receipt cutoff: `issue()` accepts `1 <= cutoff <= n` and `replay()` re-issues the stored cutoff, so an older cutoff is replayable against a newer archive when the retained state and commitments validate — which is exactly what R129's final-archive replays and R151's post-reopen batch replays exercise. The handoff now warns against porting the strict rule onto historical receipts. |
| 2 | Research index §2.3 comparator row | The contradictory "only index rows differ" description is replaced by: same archive implementation, corpus, retrieval contract and receipt format, with **both source and index policies varied in a 2×2 factorial**. All accepted numbers and the per-factor attribution are unchanged. |
| 3 | Research index §3, consolidation README, this audit §6 item 4 | Phase 0.1's quoted result is labelled **arm B at budget factor 2**, and native-format arm C at budget 1.25 is identified as the stronger native-format control, so B is not presented as universally the strongest control. |
| 4 | Handoff §2 heading | "Evaluation practices that transferred well" renamed **"Reusable evaluation practices"**, with the intro stating that none has yet been adopted elsewhere. |
