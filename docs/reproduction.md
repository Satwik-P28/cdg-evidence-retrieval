# Reproducing the committed record

**Read this first if you want to check CDG's numbers rather than read them.**

CDG's discovery programme is closed and the repository is in maintenance. The
consolidation record restates its figures from committed artifacts; independent
reproduction was never achieved. This page documents the one supported path from
a fresh clone to those numbers, what each step actually proves, and exactly which
figures cannot be reproduced without data.

It is a reproduction of **committed artifacts**, not an external replication and
not a re-run of the research. It does not rebuild an archive, re-ingest a corpus,
call a model or spend money. The scientific claims, comparators and limitations
in the [claim ledger](../research/validation/integrated-archive/claim-ledger.md)
and the [research index](consolidation/research-index.md) are unchanged by it.

---

## 1. Quick start

```bash
git clone https://github.com/Satwik-P28/cdg-evidence-retrieval.git
cd cdg-evidence-retrieval
./scripts/reproduce.sh
```

That creates `.venv-repro`, installs [`requirements-repro.lock`](../requirements-repro.lock),
runs every check whose inputs are committed, and prints an environment block, a
check table, a per-figure status table and a summary. It takes about two minutes
on a small Linux VM; the slowest parts are the R32 benchmark (~30 s) and the R156
harness regressions (~60 s).

The run is **not allowed to skip quietly**. If your machine lacks the SQLite
development headers the native tier is a hard failure, not a silent skip:

```
  [MISS-PREREQ ] integrated-native  sqlite3ext.h not found: install the SQLite
  development headers (`sudo apt-get install libsqlite3-dev` on Debian/Ubuntu)
  or set SQLITE3EXT_INCLUDE=<directory containing sqlite3ext.h>
RESULT: reproduction reported problems (exit 2).
```

Either install the headers or, if you only want the committed-artifact tiers,
say so explicitly and let the native row be reported as `BLOCKED`:

```bash
sudo apt-get install -y gcc libsqlite3-dev   # then the full run, no flag needed
./scripts/reproduce.sh --allow-missing-native
```

Exit codes: `0` every required check passed, `1` a check failed (the numbers
diverged — investigate, do not bypass), `2` a required prerequisite is missing.

---

## 2. Verified run from a clean clone

The following is the unedited output of

```bash
git clone --branch repro/clean-checkout-entry-point \
    https://github.com/Satwik-P28/cdg-evidence-retrieval.git /tmp/clean-cdg
cd /tmp/clean-cdg
./scripts/reproduce.sh --allow-missing-native --json /tmp/clean-report.json
```

at commit `add737e930be7eb5601086a5fa2f659b8b8f06c0`, on Ubuntu 24.04,
CPython 3.12.3, SQLite 3.45.1. The tool's recorded-figures table and the
per-figure notes that follow it are omitted here because §5 restates them in
full; the `--json` file contains the complete report.

```text
==> installing pinned requirements: requirements-repro.lock
==> running reproduction checks
Environment
-----------
  python                 3.12.3
  python_implementation  CPython
  platform               Linux-7.0.0-38-generic-x86_64-with-glibc2.39
  machine                x86_64
  sqlite                 3.45.1
  sqlite_fts5            True
  zstandard              0.25.0
  numpy                  2.5.5
  scipy                  1.18.1
  compiler               gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0
  sqlite3ext_h           None
  git                    add737e930be7eb5601086a5fa2f659b8b8f06c0 (clean worktree)
  lockfile               requirements-repro.lock

Checks
------
  [    PASS    ] archive-arithmetic    47/47 checks PASS; output is identical to the committed research/validation/integrated-archive/independent-reconstruction.json
  [    PASS    ] governance-self-test  3 unit tests passed (3 negative controls: bad, missing, ratio)
  [    PASS    ] strict-integrity      26 tests passed
  [    PASS    ] edit-impact-audit     68 tests passed
  [    PASS    ] joint-evidence-audit  3 audit groups passed, 0 failed; recomputed overall mean headroom 0.124375 over 6 synthetic families and 2 pilot CSVs
  [    PASS    ] round-32-benchmark    22 step records byte-identical to results.json (stored/written bytes, both arms, both modes); replace run: full rebuild 4,602,314 B vs CAS 1,174,447 B (-74.48%)
  [    PASS    ] round-32-tests        9 tests passed
  [    PASS    ] joint-evidence-tests  72 tests passed
  [ALLOWED-SKIP] integrated-native     --allow-missing-native: sqlite3ext.h not found: install the SQLite development headers (`sudo apt-get install libsqlite3-dev` on Debian/Ubuntu) or set SQLITE3EXT_INCLUDE=<directory containing sqlite3ext.h>
  [MISS-ARTIFACT] round-30-inputs       R30 records 88,679 input bytes from five Round 29 research reports, but no committed file or hash list identifies those bytes. The five committed round 24-28 reports total 63,869 B and produce different totals, so the recorded 291,755 -> 197,547 B comparison cannot be rebuilt

Summary
-------
  required checks: 8/9 passed (1 allowed skip)
  record probe:    round-30-inputs -> MISSING ARTIFACT
  figures:         19 reproduced, 5 need data, 1 missing artifact, 0 failed, 0 blocked, 1 blocked by allowed skip

RESULT: every check that can be decided from committed files passed.
```

In this container the SQLite extension header is absent, so the native tier
could not be exercised. On a machine with `gcc` and `libsqlite3-dev` the same
command without `--allow-missing-native` additionally compiles
`benchmarks/integrated/phrasecount.c` and runs `tests/integrated` (177 tests are
collected). That tier was **not** executed during this verification — this
container has no `sqlite3ext.h` — so its pass/fail result is not claimed here;
the documented system packages are what enable it.

---

## 3. What a reproduction actually requires

| Requirement | Value used and verified | Why |
| --- | --- | --- |
| OS | Linux x86_64 (Ubuntu 24.04) | Wheels exist for other platforms, but only Linux was verified. |
| Python | CPython **3.12.3** (`pyproject.toml` requires `>=3.12`) | The package metadata requires 3.12; the frozen R129 workflow historically pinned 3.11. This entry point refuses older interpreters. |
| SQLite | **3.45.1** with FTS5, as bundled with CPython | R30/R32 and `tests/integrated` need a real FTS5; the tool probes it and fails loudly if absent. |
| Third-party packages | `zstandard==0.25.0`, `numpy==2.5.5`, `scipy==1.18.1` | `zstandard` for R32 and the store; `scipy.optimize.milp` for the R156 ILP oracle (issue #151 item R1). No `libzstd` system package is needed — the wheel bundles it. |
| System packages | `gcc` and the SQLite headers (`libsqlite3-dev`) — **only** for the native tier | `scripts/build_fts_extension.sh` / `benchmarks/integrated/run.py` compile `phrasecount.c` against `sqlite3ext.h`. |
| Datasets | **None** | No corpus, model weight or external file is read or downloaded. |
| Committed artifacts | 25 result JSON files under `experiments/round-129` … `round-155`, the Phase 0.1 CSVs, the Phase 0.2A `measurements.csv`, and the five round 24–28 reports | The arithmetic and the two re-executions read only these. |
| Extension builds | `benchmarks/integrated/phrasecount.c` (vendored) | Native tier only. |
| Network | Package index for `pip install` only | No dataset or API access. |

The five round 24–28 reports that R32 pins by SHA-256 are committed as
`experiments/round-42/inputs/round24.md` … `round28.md`; the tool verifies each
hash against `experiments/round-32/results.json` before running the benchmark.

---

## 4. What the entry point runs

| Check id | Tier | What it executes | What it proves |
| --- | --- | --- | --- |
| `archive-arithmetic` | core (stdlib) | `research/validation/integrated-archive/reconstruct.py` | Recomputes all 47 recorded arithmetic checks from committed JSON and reproduces the committed `independent-reconstruction.json` byte-for-byte in its check fields. |
| `governance-self-test` | core | `research-governance/reanalyze_claim.py --self-test` | The claim auditor's own negative controls still fire (bad input, missing field, invalid ratio). |
| `strict-integrity` | core | `tests/test_strict_evidence_integrity.py` (26 tests) | The strict evidence-integrity checks reject tampered bundles. |
| `edit-impact-audit` | core | `experiments/edit-impact-audit/test_*.py` (68 tests) | Phase 0.2A result-audit and opportunity-audit arithmetic. |
| `joint-evidence-audit` | core | `experiments/joint-evidence/audit_results.py` | Fail-closed recomputation of every reported Phase 0.1 number from the committed CSV columns; exits non-zero on any corruption. |
| `round-32-benchmark` | committed-input | `experiments/round-32/benchmark.py` over the five pinned reports | Re-executes R32 and requires **all 22 step records** (stored and written bytes, both arms, both modes) to equal `results.json`. Host timings and random generations are excluded. |
| `round-32-tests` | committed-input | `experiments/round-32/test_*.py` (9 tests) | Byte-exact reconstruction, corrupted-frame rejection, stale-receipt refusal, old-reader pinning. |
| `joint-evidence-tests` | committed-input | `experiments/joint-evidence/test_*.py` (72 tests) | Phase 0.1 oracle, correction and audit regressions. |
| `integrated-native` | native | `tests/integrated` (177 tests) | Native positional FTS5 contract, overlapping-count semantics, rank parity, receipts. |
| `round-30-inputs` | record probe | inspects `experiments/round-30/contentless_all_results.json` | Reports whether R30's recorded inputs exist at all (they do not — see §6). |

The runner enforces a minimum executed-test count per suite, so a suite that
silently loses cases fails rather than passing on a smaller set. It also clears
`CDG_ALLOW_MISSING_NATIVE` before starting, so the repository's development
escape hatch cannot make a reproduction look greener than it is.

---

## 5. Per-figure status

Statuses: **REPRODUCED** (recomputed or re-executed from committed files),
**NOT REPRODUCIBLE WITHOUT DATA** (needs an external corpus, dataset or model
weights that are not committed and are out of scope), **MISSING ARTIFACT**
(the exact input is not committed and cannot be identified), **BLOCKED** (needs
a system prerequisite).

| Id | Figure | Recorded value | Status | How it is checked |
| --- | --- | --- | --- | --- |
| C1 | R151 complete archive, AP 74,364 (A→D) | 220,334,630 → 157,256,231 B (−28.63%) | REPRODUCED | `r151_reported_28_63`, `r151_total_pct` |
| C1-attr | R151 factor attribution | index −62,668,800 B (99.35%), source −409,599 B (0.65%), interaction 0 | REPRODUCED | `r151_additivity`, `r151_quotient_identical` |
| C2 | Marginal anchor selection | payload 52,029,958 → 51,804,679 B; frames 45,715 → 41,535 | REPRODUCED | `r151_payload_preserved` |
| C3 | Source payload vs compressed snapshots | 77,308,655 → 52,029,958 B (−32.6984%) | REPRODUCED | `r148_payload_reduction` |
| C4 | Byte-span receipts and reconstruction | 9 regression tests, 0 mismatches | REPRODUCED | `round-32-tests` |
| C5 | Latency and ingestion | +2.2959% median, −7.6928% p95, −3.7929% batch, −17.10% ingestion | REPRODUCED | `r153_*`, `r151_ingestion_*` |
| C6 | Complete archive vs snapshots, CPython / BIPs | −43.16% / −37.02% | REPRODUCED | `r129_cpython_snapshot`, `r129_bips_snapshot` |
| C7 | Matched controls, both histories | −1.32/−1.44 (anchor8), +1.11/+1.48 (prev8), −24.29/−19.57 (prev_budget) | REPRODUCED | six `r130_*` checks |
| C8 | Quotient index, AP and CLARK | −45.1113% AP; +1.4970% CLARK; 41,282 rows | REPRODUCED | `r152_ap_raw_reduction`, `r152_ap_rows`; CLARK restated |
| C9 | halo64 compaction | −4.89% AP; 2.20× median, 4.44× p95 | REPRODUCED | `r155_halo64_delta` |
| C10 | Git-sourced archive | 214,888,975 B, −0.1399%, max decode 32.589655 | REPRODUCED | `r142_components`, `r142_vs_cdg`, `r142_decode` |
| C12 | Manifest redundancy | 1.2900%/1.1268% CPython, 0.1638%/0.2532% BIPs, 44.4866% AP revisions | REPRODUCED | seven `manifest_*` checks |
| X1 | Cross-build accounting identity | 79,261,696 + 26,189,856 + payload = R151 total; 184,320 B policy gap | REPRODUCED | `cross_build_identity`, `unallocated_overhead`, `policy_overhead_diff` |
| X2 | Cross-round identities | 6 identities (R151≡R148, payload≡R149, rows≡R152, manifests) | REPRODUCED | six `x_*` checks |
| X3 | Unmeasured snapshot+quotient estimate | 182,743,823 B | REPRODUCED | `missing_control_transfer` (arithmetic only; still unmeasured) |
| P0.2A | Phase 0.2A pooled headrooms | 240 rows, 30,720 checks, S1 4.9993%, S4 66.5821% | REPRODUCED | `phase02_*` + 68 suite tests |
| R32 | Incremental historical storage | 1,174,447 B CAS vs 4,602,314 B full rebuild (74.5%) | REPRODUCED | full re-execution from the five pinned reports |
| R30 | Contentless source index at 512 B | 291,755 → 197,547 B (−32.3%) | **MISSING ARTIFACT** | the five Round 29 reports (88,679 B) are not committed or hashed |
| R156 | Phase 0.1 oracle | mean 12.44%; 28.48/9.80/10.62/10.92/2.37% families | REPRODUCED | fail-closed CSV audit (`audit_results.py`) |
| R156x | Phase 0.1 harness regressions | 72 tests | REPRODUCED | `experiments/joint-evidence/test_*.py` |
| NATIVE | Native FTS5 retrieval contracts | 177 tests collected | **BLOCKED** here (no `sqlite3ext.h`); not verified | `tests/integrated` |
| R25 | Multihop evidence discovery | 46/100 vs 33/100 at top 2; 84/100 vs 62/100 at top 5 | **NOT REPRODUCIBLE WITHOUT DATA** | needs the 100-question HotpotQA-derived source (OpenSPG/KAG blob `7dbdf068…`) |
| R54–R59 | Split-held-out HotpotQA rounds | R54 212 vs 168 at top 2; R59 187 vs 183, p=0.618 | **NOT REPRODUCIBLE WITHOUT DATA** | needs the official HotpotQA distractor dev corpus |
| R66–R79 | Reader, RAGTruth and NLI rounds | R68 22 vs 24, p=0.50; R72 F1 0.365; R76 F1 0.4590 | **NOT REPRODUCIBLE WITHOUT DATA** | needs upstream datasets and pinned model weights |
| R107–R125 | Posting-list and temporal index rounds | R108 130,129 vs 187,580 B (QASPER); R112 3,084,288 vs 4,915,200 B | **NOT REPRODUCIBLE WITHOUT DATA** | needs QASPER/SciFact/W3C Versions plus the native extension |
| ARCH | Rebuilding any committed archive (R129/R130/R142/R147–R155) | archive bytes, decode amplification, crash stages | **NOT REPRODUCIBLE WITHOUT DATA** | needs the authentic AP/CLARK/CPython/BIPs source trees; only the arithmetic is reproduced |

Two facts worth keeping straight:

- **Restated is not re-executed.** For C1–C12, X1–X3 and P0.2A the tool recomputes
  every percentage from the committed byte counts and confirms the committed
  reconstruction file reproduces exactly. It does **not** rebuild an archive, so
  it cannot detect a committed number that was wrong when it was produced.
- **R32 is re-executed.** Its five inputs are committed and hash-pinned, so the
  byte counts are regenerated, not restated.

---

## 6. What a reproduction still cannot cover

1. **Archive rebuilds.** No generated SQLite archive and no authentic corpus is
   committed, so the R129/R130/R142/R147–R155 byte totals are restated, not
   re-measured. `reconstruct.py` records the blockers itself (`availability.missing`):
   no corpora, no archives, no compiled extension.
2. **R30's exact inputs.** The report records five Round 29 research reports
   totalling 88,679 bytes and no hash list. The five committed round 24–28
   reports total 63,869 bytes and produce different totals, so the R30 footprint
   cannot be rebuilt from this checkout. The probe reports this as
   `MISSING ARTIFACT` rather than guessing.
3. **External datasets.** HotpotQA, RAGTruth, QASPER, SciFact and W3C Versions
   are downloaded transiently by the original workflows and never redistributed;
   acquisition is out of scope here.
4. **Model inference.** R66–R79 need pinned weights (tinyroberta-squad2,
   nli-deberta-v3-xsmall, LettuceDetect); none are committed.
5. **Timing and device behaviour.** Committed JSON holds summaries, not
   per-observation arrays; warm/cold device I/O is host-dependent. R32's host
   timings and random generation ids are deliberately excluded from comparison.
6. **Original environment metadata.** Only the current environment is recorded;
   the original CPU, OS build and Git version are not re-derivable.
7. **GitHub Actions artifacts.** Round reports cite run artifacts that a clone
   cannot reach, and nothing is fetched.
8. **Independent replication.** This is the same code, the same author and the
   same artifacts. It raises confidence that the numbers are internally
   consistent and that the committed record regenerates; it is not external
   validation of the claims.

---

## 7. Maintaining the tool

- **Reproducing an archived number must not edit it.** The checks only read
  `research/`, `experiments/` and `research-governance/`; the single write is the
  temporary reconstruction file and the optional `--json` report.
- **Changing a pin.** Update [`requirements-repro.lock`](../requirements-repro.lock)
  in one deliberate commit and re-run `./scripts/reproduce.sh`. Keep
  `zstandard==0.25.0` in step with the `compressed` extra in `pyproject.toml`.
- **Adding a check.** Add a function returning `check_result(...)` to
  `scripts/reproduce.py`, register it in `plan`, and (if it backs a figure) add
  the figure row. Set `EXPECTED_TESTS` to the recorded count so a suite that
  loses cases fails instead of passing.
- **A failing check is information.** It means a committed number, a committed
  input or the environment diverged. Fix the cause; do not add a skip. The
  `--allow-missing-native` flag exists only for machines without the SQLite
  headers, and it still prints the missing prerequisite on every run.

### Relationship to the maintenance plan

| Item | State after this work |
| --- | --- |
| R1 (declare SciPy) | SciPy is now declared and pinned in the reproduction lock. It is still absent from `pyproject.toml`'s optional extras, so the packaging fix remains open. |
| R5 (`MANIFEST.json` historical) | Unchanged; still a historical snapshot, still described as such in the README. |
| R6 (dependency lock for CI) | Satisfied for this entry point by `requirements-repro.lock`. No workflow consumes it yet. |
| R7 (hermetic native build) | Improved, not closed: the missing header now fails with one actionable message, but the amalgamation is still a system package rather than a pinned, checksummed vendored copy. |
| R8 (determinism test) | Partly satisfied: `archive-arithmetic` compares the regenerated checks against the committed file, and R32 compares all deterministic byte fields. |
| R9 (one-command archive regeneration) | Still blocked on data authorization; this tool reports it instead of pretending otherwise. |
| R10 (documentation checks) | Not addressed. |
