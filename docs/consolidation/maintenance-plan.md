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
| #114 | Research priority: matched compressed-index baselines and evidence-complete retrieval | **CLOSE as retired with unmet objectives** (owner decision) | Its matched-baseline work was partly carried out in R129/R130/R147–R152 and adjudicated in PR #153, but the issue's full scope was **not** completed: the **PISA comparison** and the **answer-level validation** remain unfinished. Close only on the recorded basis that the research line is retired — never on a claim that every requested comparison succeeded. |
| #115 | Dec 3–4 CDG-only campaign: exact learned indexing and evidence retrieval | **CLOSE as completed window** | It is a coordination plan for a fixed window (Dec 3 19:10 – Dec 4 08:50 Eastern) that has passed. Its 107 comments contain the record; the issue is not a live plan. Do not delete the thread. |
| #100 | [RQ-CDG-001] Algorithm Discovery Engineer: exact column interning and full-cost benchmark | **CLOSE as not pursued** | It defines a role inside the algorithm-discovery programme, which is now ended. Closing is a decision, not a judgement that the idea was wrong. |

No issue was closed by this PR. If the owner wants these closed, that is **three** `gh issue close`
actions (the three above — **#151 stays open**), each with a one-line pointer; no code or artifact
change is implied.

---

## 2. Open pull requests (18)

All are open and unmerged at the time of writing. None was modified or closed.

| Group | PRs | Recommendation |
| --- | --- | --- |
| HECG line | #127 (non-draft), #128, #129, #139 (non-draft) | **Owner decision needed.** These are the only non-draft open PRs and may still be intended for review. Do not close as part of consolidation; either review them or close with a recorded reason. |
| Rigor / scale passes | #133, #135, #136, #137, #138 | **CLOSE as campaign-ended**, after recording that their branches stay reachable. They are bench-scale follow-ups to a discovery programme that has stopped. |
| Portfolio / codec / BM25 studies | #140, #141, #142, #143 | **CLOSE as campaign-ended**, same condition. |
| Q-EPIC line | #144, #145, #146, #147 | **Owner review, not blanket closure.** This is a distinct research line ("reconstructible proof indices", #147 draft), and terminating the general CDG discovery programme does not authorize closing it here. |
| NCRC | #148 (non-draft) | **Owner decision needed** — it proposes a twice-weekly schedule that would start new experimental work. Do not merge while discovery is stopped. |

**Totals:** of the 18 open PRs, **9** are recommended for closure (5 rigor/scale + 4
portfolio/codec/BM25) and **9** require an owner decision (HECG 4, Q-EPIC 4, NCRC 1). An earlier
draft of this table said 14 closures; that overstated it.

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
be run on demand. **Ten of the twelve** schedules recommend pause (nine acquisition/stopped-discovery
entries plus `research-originality`); **two** recommend retention (`research-evidence-audit`,
`research-claim-audit`).

### 3.2 Automatic triggers on documentation-only changes

Recommendation: **contain the triggers in a separate workflow PR**, not this one, and cover `push`,
`pull_request` and `schedule` together.

Observed attribution at this PR's head `3ba4e10`: **16 Actions runs** were associated with it and
**all 16 were recorded as `pull_request` events** (13 completed, 3 in progress). An earlier draft of
this plan attributed the runs to `push` triggers; that was wrong. It does not establish that no
`push`-triggered run occurred at another time, but removing `push` triggers alone would not have
prevented what was observed.

The required behaviour, by category:

| Category | Documentation push / PR | Code change | Manual dispatch |
| --- | --- | --- | --- |
| Essential correctness CI | retain required checks | run as appropriate | available |
| Documentation validation | run | as appropriate | available |
| Historical research experiments | do not run | only with explicit justification | retain |
| Retired discovery experiments | do not run | no automatic run | restricted |
| External data acquisition | do not run | no automatic run | requires authorization |

Constraints for that follow-up: classify all 135 workflows by trigger; inspect branch protection and
required check names **before** changing anything, because path-filtering a required check can leave
a PR permanently blocked; do not delete workflow files or remove manual reproduction entry points
when the goal is only to drop automatic runs; produce a before/after trigger inventory and verify
that a docs-only change launches nothing. Why separate: trigger changes carry operational risk that
is not reviewable alongside a documentation diff.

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
| **R1** | Declare experiment dependencies explicitly (`scipy` for the ILP path is undeclared) | **P0** | A clean environment installs the declared extra and passes `benchmark.py --validate` and the two affected unit tests with no manual install. | **DONE.** `pyproject.toml` declares `experiments = ["zstandard==0.25.0", "scipy==1.18.1"]` as a separate optional group; `dependencies` stays empty, so SciPy is not a default dependency. `tests/test_experiment_dependencies.py` fails if either requirement is dropped, unpinned, or promoted to a default, and if the SciPy pin falls below the `scipy.optimize.milp` floor of 1.9. The SciPy pin is **prospective**: the archived run did not record the SciPy version that produced it. |
| **R2** | Separate deterministic measurements from host-dependent run metadata | **P0** | Two runs on different hosts produce byte-identical measurement files; wall-clock, per-instance seconds and `cache_rebuilt` live in a clearly regenerable metadata file. | Applies to the Phase 0.1 harness (`experiments/joint-evidence/`), which the programme decision says must not be reopened without explicit authorization. Plan the pattern; apply only on authorization. |
| **R3** | Regenerate the stale `matched_format_results.json` prose and its hash references | **P1** | Regenerated summary carries the corrected `pilot_audit.cache_authentication` wording and updated hash references; numerics and CSV unchanged. | Same Phase 0.1 constraint as R2. |
| **R4** | State the estimator explicitly wherever a headline appears | **P0** | Headline headroom is labelled mean-of-instance-ratios, with pooled ratio-of-sums reported separately (12.07% synthetic arm B, 18.23% QASPER). | Documentation-only and compatible with the Phase 0.1 freeze: no artifact is rewritten, the estimator is named. **Done for the archive claims** in `research/validation/integrated-archive/` and for the README's R156 section. **Blocked for the pooled half.** The pooled figures quoted above (12.07% / 18.23%) appear in no committed artifact, and a ratio-of-sums recomputation over `experiments/joint-evidence/matched_format_rows.csv` gives **0.0029%** (arm B, budget factor 2.0, synthetic) and **0.0202%** (QASPER) instead — see §4.1. Recording either figure needs the definition and the number written into the Phase 0.1 record, which is an evidence change. |
| **R5** | Replace or clearly mark `MANIFEST.json` | P1 | The root manifest either lists current artifacts with hashes or is renamed to say it is a historical snapshot. | It is already described as historical in the README; the risk is that a reader treats it as current. |
| **R6** | Add a dependency lock for CI | P1 | CI installs from a lock file; the lock is committed and updated deliberately. | Keep `zstandard==0.25.0` as the pin unless a change is tested. |
| **R7** | Make the native-extension build hermetic | P1 | The SQLite amalgamation is pinned by version and checksum; the build fails with one actionable message when it is missing. | Do not weaken the fail-closed contract tests. |
| **R8** | Add a determinism test for scientific outputs | P1 | Re-running a recorded experiment reproduces the committed measurement fields exactly, with host metadata excluded per R2. | Start with one small round, not the archive rounds (which need corpora). |
| **R9** | One-command archive regeneration | P2 | A documented command rebuilds a round's archive from pinned blobs and verifies its totals. | **Blocked on data authorization.** Do not implement against unpinned downloads. |
| **R10** | Documentation checks in CI | P2 | Links in `docs/` resolve and a small allowlist catches re-introduced speedup claims. | Keep it cheap; do not add a docs framework. |

Recommended order: **R1, R4, R2** (they unblock clean-environment reproduction), then R6/R7/R5,
then R8, then R10, with R9 blocked on authorization.

### 4.1 Status of the four items in issue #151

Work below was done off `main` at `09a41f5` on `fix/151-declare-experiment-dependencies`.
The rule applied: a change may touch source, metadata, tests or documentation; **no file under
`experiments/**`, `research/**` or any results/artifact directory is modified**, and no recorded hash
is regenerated. The standalone `tests/` suite is the one that runs without the native extension.

| #151 item | Disposition | What was done, or what is needed |
| --- | --- | --- |
| 1. Declare and pin experiment dependencies (SciPy) | **IMPLEMENTED** | `[project.optional-dependencies] experiments = ["zstandard==0.25.0", "scipy==1.18.1"]` in `pyproject.toml`; `dependencies` stays empty. `tests/test_experiment_dependencies.py` guards the declaration: dropping either requirement, unpinning one, promoting SciPy to a default dependency, or pinning below the 1.9 `scipy.optimize.milp` floor all fail. The SciPy pin is prospective — the archived run recorded no SciPy version. |
| 2. Separate deterministic measurements from host-dependent run metadata | **BLOCKED** | The wall-clock, per-instance seconds and `cache_rebuilt` fields live in `experiments/joint-evidence/benchmark.py` and its `results.json`. Splitting them changes the Phase 0.1 harness and rewrites a committed artifact, which the programme decision prohibits without explicit authorization. Needed to proceed: written authorization to reopen the Phase 0.1 write path, then the pattern in R2 applied to the harness *and* a re-recorded `results.json` whose measurement fields are proven byte-identical across two hosts. |
| 3. Regenerate the stale `matched_format_results.json` prose | **BLOCKED** | The correction is a re-run of the matched-format pilot stage, which rewrites `matched_format_results.json` and its recorded hash references (`d2624267…`). That is an evidence-artifact edit with hash regeneration, and the numerics would need a re-run on the pinned stack to show they are unchanged. Needed: authorization plus the pinned corpus and a documented re-run; the summary prose cannot be corrected in place without invalidating the hash it is recorded under. |
| 4. State the estimator explicitly wherever a headline appears | **PARTIALLY IMPLEMENTED** | The estimator is now named in the README R156 section and the matched-format bullet, and was already named in `research-index.md` §3; no artifact was rewritten. The **pooled-figure half is BLOCKED**: the pooled values quoted in the issue (12.07% synthetic arm B, 18.23% QASPER) exist in no committed artifact. A ratio-of-sums recomputation over the committed `matched_format_rows.csv` gives **0.0029%** (arm B, budget factor 2.0, synthetic, 2,000 rows) and **0.0202%** (QASPER pilot, arm B, budget factor 2.0, 120 rows), two orders of magnitude below the mean-of-instance-ratios and not matching the quoted values. Needed: the estimator definition the issue intends, written into the Phase 0.1 record with its computed value — an evidence change — before either number may be published. |

Items 2, 3 and the pooled half of item 4 therefore keep issue #151 open. Nothing here claims they closed.

**Local recomputation behind item 4** (read-only, from the committed CSV, not a recorded artifact
figure). Filtering `experiments/joint-evidence/matched_format_rows.csv` to `arm == "B"`,
`budget_factor == "2.0"` and `sweep == "main"` over `dataset == "synthetic"` gives
mean-of-instance-ratios 10.0427% and `1 - sum(J_joint) / sum(J_conventional)` 0.0029%; the same
filter on `dataset == "qasper"`, `sweep == "pilot"` gives 16.0159% and 0.0202%. The gap is the item
itself: `H` is a per-instance ratio, so instances whose conventional objective is tiny can
contribute a large percentage, while in the pooled ratio they contribute almost nothing.

### 4.2 Verification of item 1 in a clean environment

Linux x86_64, CPython 3.12.3, fresh `python3 -m venv`, no manual install of any harness
requirement.

| Command | Result |
| --- | --- |
| `pip install -e '.[experiments]'` | exit 0; `cdg-0.2.0`, `scipy-1.18.1`, `zstandard-0.25.0`, `numpy-2.5.5` |
| `python -c "import cdg, scipy, zstandard; from scipy.optimize import milp"` | OK |
| `CDG_ALLOW_MISSING_NATIVE=1 python -m unittest discover -s tests -p 'test_*.py'` | Ran **35** tests, **OK** (includes the 6 new dependency checks) |
| `cd tests/integrated && CDG_ALLOW_MISSING_NATIVE=1 python -m unittest discover -s . -p 'test_*.py'` | Ran **177** tests, **OK (skipped=3)** |
| `python -m unittest discover -s experiments/joint-evidence -p 'test_*.py'` | Ran **72** tests, **OK** |
| `python experiments/joint-evidence/benchmark.py --validate --out-dir /tmp/cdg-smoke-out` | exit 0; validation block written to the temporary out-dir |
| Baseline without the extra: `pip install -e '.[compressed]'`, then `python -m unittest test_oracle` | `Ran 20 tests — FAILED (errors=2)`; both ILP tests raise `SolverDependencyMissing` |

No file under `experiments/**` or `research/**` changed: the SHA-256 of every JSON, CSV and SVG in
`experiments/joint-evidence/` plus `research/rounds/round-156/report.md` was identical before and
after the runs. `benchmark.py --validate` writes `results.json` in its out-dir by default, so it was
pointed at a temporary directory. The native FTS5 extension is still not built here; the bypass flag
is a local convenience, and the two fail-closed native contract tests are unaffected by this change.

---

## 5. Remaining engineering work, at a glance

| Area | State | Next action |
| --- | --- | --- |
| Correctness suites | Default native-required suite: **177 tests, 2 failures, 1 skipped** (fail-closed without the extension). `CDG_ALLOW_MISSING_NATIVE=1` bypass: **177 tests, 0 failures, 3 skipped**. Full suite with the extension built: **not re-executed during consolidation** | Do not read the bypass as native readiness; R7 is the path to a certified native run |
| Reproducibility | Partial: pinned corpora, arithmetic reconstruction, incomplete manifests; experiment dependencies are now declared (R1) | R2, R4's pooled half and R3 (blocked, §4.1), R5–R8 |
| Archives | No generated archive committed | R9, blocked on authorization |
| Workflows | 135 files, 12 schedules, **10** recommended for pause of 12 | §3 |
| Issues / PRs | 4 open issues (3 closure recommendations, #151 open); 18 open PRs (**9** closure recommendations, **9** owner decisions) | §1, §2 |
| Documentation | README claims now reconciled; consolidation set added | This PR |

Explicitly **not** in this plan: new compression or retrieval hypotheses, new benchmark campaigns,
external dataset acquisition, changes to submitted papers, or any reopening of Phase 0.1 / Phase 0.2A.
