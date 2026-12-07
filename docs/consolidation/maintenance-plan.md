# CDG maintenance plan

Planning only. **This document changes nothing it describes.** No issue was closed, no PR was
touched, no workflow was disabled, and no dependency was added in the PR that introduced this file.
Closing or pausing anything is a decision for the owner; the inventory exists so the decision is
explicit rather than silent.

Baseline for the inventory: `main` at `acd3030` (merge of PR #153, tree `aee1773`).

---

## 1. Open issues (4)

| # | Title | Recommendation | Reason |
| --- | --- | --- | --- |
| **#151** | Reproducibility debt: pin experiment dependencies (SciPy) and separate host metadata from measurements | **RETRIEVE — highest priority** | Directly in scope for consolidation; four concrete, verifiable items (§4). |
| #114 | Research priority: matched compressed-index baselines and evidence-complete retrieval | **CLOSE as superseded** | The matched-baseline work it asks for was carried out in R129/R130/R147–R152 and adjudicated in PR #153; the final disposition and index now live in `docs/consolidation/`. Leave a closing comment pointing at the claim ledger. |
| #115 | Dec 3–4 CDG-only campaign: exact learned indexing and evidence retrieval | **CLOSE as completed window** | It is a coordination plan for a fixed window (Dec 3 19:10 – Dec 4 08:50 Eastern) that has passed. Its 107 comments contain the record; the issue is not a live plan. Do not delete the thread. |
| #100 | [RQ-CDG-001] Algorithm Discovery Engineer: exact column interning and full-cost benchmark | **CLOSE as not pursued** | It defines a role inside the algorithm-discovery programme, which is now ended. Closing is a decision, not a judgement that the idea was wrong. |

No issue was closed by this PR. If the owner wants these closed, that is four `gh issue close`
actions, each with a one-line pointer; no code or artifact change is implied.

---

## 2. Open pull requests (18)

All are open and unmerged at the time of writing. None was modified or closed.

| Group | PRs | Recommendation |
| --- | --- | --- |
| HECG line | #127 (non-draft), #128, #129, #139 (non-draft) | **Owner decision needed.** These are the only non-draft open PRs and may still be intended for review. Do not close as part of consolidation; either review them or close with a recorded reason. |
| Rigor / scale passes | #133, #135, #136, #137, #138 | **CLOSE as campaign-ended**, after recording that their branches stay reachable. They are bench-scale follow-ups to a discovery programme that has stopped. |
| Portfolio / codec / BM25 studies | #140, #141, #142, #143 | **CLOSE as campaign-ended**, same condition. |
| Q-EPIC line | #144, #145, #146, #147 | **CLOSE as campaign-ended**, same condition. Note #147 is draft and describes "reconstructible proof indices", a distinct research line unrelated to the archive claim. |
| NCRC | #148 (non-draft) | **Owner decision needed** — it proposes a twice-weekly schedule that would start new experimental work. Do not merge while discovery is stopped. |

Rule applied: **branches are preserved, PRs are closed with a reason.** Closing a PR is reversible
(reopen), deleting a branch is not; the recommendation is deliberately the reversible one.

---

## 3. Workflows (135 files, 12 scheduled)

Inventory at `main` `acd3030`: **135** workflow files, **105** triggered by push, **132** exposing
`workflow_dispatch`, **12** on a cron schedule. The count is itself a maintenance finding: the
per-round workflow set has outgrown the documentation that describes it.

### 3.1 Scheduled workflows and what to do with each

| Workflow | Schedule (UTC) | Recommendation | Reason |
| --- | --- | --- | --- |
| `bulk-corpus-ingest.yml` | `7,37 * * * *` | **PAUSE** | Downloads corpus data; acquisition is not authorized. |
| `cdg-catalog-expansion.yml` | `41 * * * *` | **PAUSE** | Acquisition of catalog data. |
| `hf-development-ingest.yml` | `13,43 * * * *` | **PAUSE** | Ingests data into a private development store. |
| `cdg-remote-catalog.yml` | `53 3 * * *` | **PAUSE** | Remote dataset catalog acquisition. |
| `cdg-remote-collection.yml` | `11 3 * * 0` | **PAUSE** | Remote history acquisition. |
| `cdg-current-research.yml` | `23 4 * * 1` | **PAUSE** | Generates new selector-discovery candidates; discovery is stopped. |
| `cdg-current-validation.yml` | `13 */3 * * *` | **PAUSE** | Validates candidates that will no longer be produced. |
| `cdg-remote-tuning.yml` | `37 4 * * 0` | **PAUSE** | Cursor tuning for a stopped programme. |
| `cdg-selector-opportunity.yml` | `47 4 * * 0` | **PAUSE** | Opportunity audit for a stopped programme. |
| `research-evidence-audit.yml` | `29 7 * * *` | **RETAIN** | Daily health audit of default-branch workflows; cheap and still useful while CI exists. |
| `research-claim-audit.yml` | `33 8 * * 2` | **RETAIN** | Independent arithmetic re-analysis of recorded results; supports the archival record. |
| `research-originality.yml` | `33 6 * * 1` | **PAUSE** | Literature surveillance for new claims; no new claims are being made. |

Pausing means disabling the schedule in the repository settings (or removing only the `schedule:`
block). It does **not** mean deleting the workflow: `workflow_dispatch` should stay so any audit can
be run on demand. Nine of twelve schedules recommend pause; three recommend retention.

### 3.2 Push-triggered historical workflows (105)

Recommendation: for the 37 workflows covering rounds 120–156 and the older per-round set, keep the
files and `workflow_dispatch`, but **drop the `push` trigger** where the workflow only re-runs a
historical experiment. Rationale: they are reproducibility entry points, not regression tests, and
re-running them on every push neither validates the change nor produces new admissible evidence.
This is a cost and clarity change, not a scientific one — the artifacts and code stay untouched.

### 3.3 Execution prerequisites

The integrated suites require a compiled FTS5 extension (`scripts/build_fts_extension.sh` with
`SQLITE3EXT_INCLUDE`). Without it, `tests/integrated` fails closed with two
`NativeFts5Contract` failures, which is intended behaviour and must not be bypassed in CI.
`CDG_ALLOW_MISSING_NATIVE=1` is a local convenience flag, not a CI setting.

---

## 4. Reproducibility work, starting with issue #151

Issue #151 records four defects from the PR #150 review. They are reproduced here because they are
the highest-value engineering work in the repository, and each has a concrete, testable definition of
done.

| ID | Work | Priority | Definition of done | Constraint |
| --- | --- | --- | --- | --- |
| **R1** | Declare experiment dependencies explicitly (`scipy` for the ILP path is undeclared) | **P0** | A clean environment installs the declared extra and passes `benchmark.py --validate` and the two affected unit tests with no manual install. | `pyproject.toml` currently declares `dependencies = []` with one optional extra (`zstandard==0.25.0`); the fix should add a separate optional group rather than making SciPy a default dependency. |
| **R2** | Separate deterministic measurements from host-dependent run metadata | **P0** | Two runs on different hosts produce byte-identical measurement files; wall-clock, per-instance seconds and `cache_rebuilt` live in a clearly regenerable metadata file. | Applies to the Phase 0.1 harness (`experiments/joint-evidence/`), which the programme decision says must not be reopened without explicit authorization. Plan the pattern; apply only on authorization. |
| **R3** | Regenerate the stale `matched_format_results.json` prose and its hash references | **P1** | Regenerated summary carries the corrected `pilot_audit.cache_authentication` wording and updated hash references; numerics and CSV unchanged. | Same Phase 0.1 constraint as R2. |
| **R4** | State the estimator explicitly wherever a headline appears | **P0** | Headline headroom is labelled mean-of-instance-ratios, with pooled ratio-of-sums reported separately (12.07% synthetic arm B, 18.23% QASPER). | Documentation-only and compatible with the Phase 0.1 freeze: no artifact is rewritten, the estimator is named. **Done for the archive claims** in `research/validation/integrated-archive/`; the Phase 0.1 write-up still needs the label. |
| **R5** | Replace or clearly mark `MANIFEST.json` | P1 | The root manifest either lists current artifacts with hashes or is renamed to say it is a historical snapshot. | It is already described as historical in the README; the risk is that a reader treats it as current. |
| **R6** | Add a dependency lock for CI | P1 | CI installs from a lock file; the lock is committed and updated deliberately. | Keep `zstandard==0.25.0` as the pin unless a change is tested. |
| **R7** | Make the native-extension build hermetic | P1 | The SQLite amalgamation is pinned by version and checksum; the build fails with one actionable message when it is missing. | Do not weaken the fail-closed contract tests. |
| **R8** | Add a determinism test for scientific outputs | P1 | Re-running a recorded experiment reproduces the committed measurement fields exactly, with host metadata excluded per R2. | Start with one small round, not the archive rounds (which need corpora). |
| **R9** | One-command archive regeneration | P2 | A documented command rebuilds a round's archive from pinned blobs and verifies its totals. | **Blocked on data authorization.** Do not implement against unpinned downloads. |
| **R10** | Documentation checks in CI | P2 | Links in `docs/` resolve and a small allowlist catches re-introduced speedup claims. | Keep it cheap; do not add a docs framework. |

Recommended order: **R1, R4, R2** (they unblock clean-environment reproduction), then R6/R7/R5,
then R8, then R10, with R9 blocked on authorization.

---

## 5. Remaining engineering work, at a glance

| Area | State | Next action |
| --- | --- | --- |
| Correctness suites | Green with the native extension; 177 tests in `tests/integrated` | Keep as the regression gate |
| Reproducibility | Partial: pinned corpora, arithmetic reconstruction, incomplete manifests and dependency declarations | R1–R8 |
| Archives | No generated archive committed | R9, blocked on authorization |
| Workflows | 135 files, 12 schedules, 9 recommended for pause | §3 |
| Issues / PRs | 4 open issues, 18 open PRs, 14 recommended for closure with reasons | §1, §2 |
| Documentation | README claims now reconciled; consolidation set added | This PR |

Explicitly **not** in this plan: new compression or retrieval hypotheses, new benchmark campaigns,
external dataset acquisition, changes to submitted papers, or any reopening of Phase 0.1 / Phase 0.2A.
