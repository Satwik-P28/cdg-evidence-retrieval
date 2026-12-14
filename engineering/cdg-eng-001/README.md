# CDG-ENG-001 — End-to-end evidence integrity and algorithmic gap identification

Stage 0 only: a contract, an implementation audit, one newly tested
cross-component invariant, and a negative algorithmic-gap audit.

- **Status:** Stage 0 complete; corrected after review round 1 (B1–B5) and
  review round 2 (two independent audits, revised matrix). No production file is
  changed. No repair, no Stage 1, no benchmark, no new research question. Both
  corrections are documentation only: no code, schema, test or execution change.
- **Review response:** `review-response.md` maps round 1 findings to their
  corrections; `independent-audit-findings.md` records the round 2 audit findings
  with attribution and reconciliation.
- **Proposed work:** `proposed-assignments.md` lists ENG-002 to ENG-007 as
  proposals only. None is dispatched.
- **Tested code:** `main` at `90edf144b9af7b9520c526653d242e2874b9ec7e`,
  tree `22a09875a6af8d1736862274156822ca5978b9f0`.
- **This branch adds:** `engineering/cdg-eng-001/` only.
- **Budget:** about 1.1 CPU-minutes of new execution, 0.00 spend, no corpus, no
  dataset, no paid resource.

## 1. The question

For a committed archive generation, can CDG guarantee that every returned
evidence span belongs to the requested generation and revision; corresponds
exactly to the original source bytes; remains independently verifiable after
subsequent archive mutations; and cannot silently become incorrect after a
failure inside the declared fault model?

## 2. Result

Bounded evidence classifications, not universal proofs. Operation classes:
**C0** normal operation through the supported APIs; **C1** inconsistent metadata
without recomputed commitments (in scope); **C2** coordinated malicious rewrite
(out of scope).

**Only E5 is fully verified.** The matrix reports what the system does, including
its limits.

| Guarantee | Classification |
| --- | --- |
| E1 committed generation immutability | PARTIAL — revision records are not committed (V2) |
| E2 byte-exact source reconstruction | PARTIAL — digest contract holds; revision binding is a read-time check |
| E3 bounded decoding of independently compressed frames | PARTIAL — one mode, one frame size, internal counters |
| E4 oracle-equivalent lexical counts and byte spans | PARTIAL — a source-only rebind is refused on read; a frame swap and a normalisation-equal rebind are accepted (V2) |
| E5 historical receipt replay after subsequent commits | **VERIFIED** — ENG-002 binds issuance to the selected generation's vocabulary (V1 repaired) |
| E6 atomic publication under the interruption model | PARTIAL — five-stage injection absent; lock ordering an inspected risk |
| E7 detection of source, index and manifest corruption | PARTIAL — revision-record binding is checked, not committed (V2) |
| E8 clean-checkout reproduction | PARTIAL — no clean-checkout evidence retained |

Defects and limitations, recorded and not repaired:

- **V1 / OD-5 (E5 repaired — VERIFIED)** — annotation, 2026-12-13, on top of
  `7b89694`: `_issue_receipt` writes the selected generation's vocabulary-prefix
  digest, which is the digest `verify_receipt` compares against, so a receipt
  issued for a historical generation verifies (ENG-002, merged at `000b276`).
  Before the repair it wrote the engine's current vocabulary digest; such a
  receipt was issued successfully and then failed its own verification, and
  `verify_all_receipts()` failed on that record. This needed no corruption and no
  manifest edit. Mechanism confirmed at source; the case now runs as
  `engineering/cdg-eng-002/test_pinned_receipt_vocabulary.py::test_case_r_historical_receipt_issued_after_vocabulary_growth_verifies`.
- **V2 / OD-1 (E1, E4, E7)** — no commitment covers revision records, document
  `reference` metadata or record order. Under C1 an edit that points a revision at
  another committed source is refused on the first read of that revision
  (`CorruptionError`, before a span is served), and a receipt issued before the
  edit rejects it. The check compares the record with itself, so two edits pass and
  are recorded as accepted limits: one that points the record at another revision's
  existing source, frame and token count, which then serves that revision's span;
  and one that names a source equal to the original after NFKC and casefold, which
  serves the new bytes. Both are pinned as accepted behaviour in
  `test_revision_source_binding.py::AcceptedRebindCase`. Class B: a hash over
  canonical records, applied incompletely. Annotation, 2026-12-14, on top of
  `5ce9de3`: the round-2 text said an ordinary query returns spans that no longer
  slice the bytes `source_bytes` returns for a rebinding. That is true only of the
  two accepted cases above; the source-only case is refused by the read-time check
  that CDG-REP-001 added.
- **OD-2** — the five-stage crash injection cited in
  `docs/consolidation/engineering-capabilities.md` belongs to the round-119/129/130
  implementations, not to `cdg/engine.py`. Class C: missing test harness.
- **OD-3** — the receipt log has no independent expected tail: a deleted suffix
  of valid records leaves an internally consistent chain. A committed head would
  need its own publication contract for receipts issued between commits.
- **V3 / OD-6** — the writer lock is acquired after the manifest is loaded.
  Inspected risk, not a demonstrated defect.
- **V4 / OD-7** — a partial receipt tail after an interruption costs the log's
  verifiability. Availability, not integrity; no recovery semantics are declared.
- **OD-8** — malformed metadata is rejected through inconsistent paths.

**No algorithmic gap was found.** No new algorithm is proposed, and no claim of
novelty, performance, security or semantic truth is made.

## 3. Artifacts

| File | Content |
| --- | --- |
| `protocol.json` | frozen contract, budget, exclusions, commands, stop criteria, decision |
| `integrity-contract.md` | objects, invariants E1–E8, the selected invariant CV-1 |
| `fault-model.md` | supported failures F1–F13, trust assumptions T1–T5, exclusions |
| `guarantee-matrix.json` | the eight classifications, the recorded violations V1–V4, and the three format identities |
| `evidence-audit.md` | implementation and test references, coverage decision, executed commands, evidence retention, limits |
| `algorithmic-gap-audit.md` | OD-1…OD-8 classes, reduction attempts, expanded repair scope |
| `decision.md` | disposition, stop criteria, why there is no algorithmic contribution, next action |
| `review-response.md` | review round 1 findings B1–B5 and their corrections |
| `independent-audit-findings.md` | the two independent audits, attributed and reconciled against the pinned source |
| `proposed-assignments.md` | ENG-002 to ENG-007 specifications, proposals only |
| `test_cross_component_evidence_binding.py` | the new three-case suite for CV-1 |
| `evidence/` | raw test output, the open-cost log and probe, environment manifest, reproduction log and report |

## 4. Reproduction

All commands run from the repository root. `python3` is CPython 3.12.3.

**4.1 The new suite (no extra dependency, raw source mode):**

```bash
python3 -m unittest engineering/cdg-eng-001/test_cross_component_evidence_binding.py -v
```

Expected: `Ran 3 tests ... OK`. Raw output for this file and for the CDG-REP-001
binding suite together (12 tests): `evidence/test-run-rep-001.txt`.

**4.2 The integrated suite.** Compressed-source cases need the optional
`zstandard` package; the native contract tests need a compiled FTS5 extension.

```bash
python3 -m venv /tmp/venv-eng
/tmp/venv-eng/bin/pip install 'zstandard==0.25.0'      # pinned in requirements-repro.lock

# native FTS5 extension, per docs/reproduction.md section 2 (checksum-pinned)
cd /tmp && curl -fsSLo sqlite-amalgamation.zip https://www.sqlite.org/2024/sqlite-amalgamation-3450100.zip
echo "5592243caf28b2cdef41e6ab58d25d653dfc53deded8450eb66072c929f030c4  sqlite-amalgamation.zip" | sha256sum -c -
python3 -c "import zipfile; zipfile.ZipFile('sqlite-amalgamation.zip').extractall('.')"

cd -
SQLITE3EXT_INCLUDE=/tmp/sqlite-amalgamation-3450100 PYTHONPATH=.:tests/integrated \
    /tmp/venv-eng/bin/python -m unittest discover -s tests/integrated -p 'test_*.py'
```

Expected: `Ran 177 tests ... OK (skipped=1)`. The retained artifact records
`Ran 177 tests in 7.010s` — that figure is the number of record. Without
`SQLITE3EXT_INCLUDE` the same 177 cases run and **2 fail by design** (native
baseline required); the retained artifact keeps the aggregate only
(`FAILED (failures=2, skipped=1)`). The two cases are the native-baseline
contract cases in `tests/integrated/test_baseline_contract.py`, which raise at
its fail-closed branch when the runner is absent; the exact identities and
tracebacks were not retained.

**4.3 Strict evidence integrity and the reproduction runner's own tests:**

```bash
python3 -m unittest discover -s tests -p 'test_strict_evidence_integrity.py'   # 26 tests, OK
python3 -m unittest discover -s tests -p 'test_reproduce_runner.py'            # 61 tests, OK
```

**4.4 The documented reproduction entry point (E8):**

```bash
CDG_REPRO_VENV=/tmp/venv-repro SQLITE3EXT_INCLUDE=/tmp/sqlite-amalgamation-3450100 \
    ./scripts/reproduce.sh --json /tmp/cdg-reproduction.json
```

Expected: exit 0, `9/9 required checks passed`, 19 figures `REPRODUCED`, one
permitted omission (the external BIPs corpus case). Full raw output:
`evidence/reproduce-run.log` (a `.log` file, so it is force-added past the
repository's `*.log` ignore rule); machine report: `evidence/reproduce-report.json`
(a compact extract: summary, environment, check statuses, figure statuses; the
full report is regenerated by the same command). The log's own environment line
records the checkout as `90edf144… (dirty worktree)`: this run happened in the
author's working tree with the untracked `engineering/cdg-eng-001/` directory
present, not in a fresh clone. E8 is therefore PARTIAL.

**4.5 Environment:** `evidence/environment.json` records interpreter, platform,
SQLite, gcc, `zstandard` version, base commit and tree, and the SHA-256 of every
implementation file consulted.

## 5. Evidence limitations

1. The tested code is `main`, not this branch; this branch only adds the
   artifacts and the test.
2. The evidence comes from the same author and machine. It is reproducible, not
   independently replicated. No clean-checkout run is retained (E8 PARTIAL).
3. One integrated case is skipped (needs an external pinned Git clone). One
   reproduction figure is `MISSING ARTIFACT` (R30) and five need uncommitted
   data; none is used as evidence here.
4. Receipts are consistency commitments, not signatures. The fault model excludes
   a C2 writer that rewrites the archive **and** recomputes every commitment; it
   does **not** exclude C1, inconsistent metadata without recomputation. OD-1 is
   a C1 defect and is recorded as a violation of the broader revision-binding
   invariant.
4a. The independent audit's findings are recorded from the reviewer's relay of
   them. I did not receive its scripts or its raw output, did not run its API
   counterexample, and did not verify the prior-art bibliography. Where a
   mechanism is stated as confirmed, it was confirmed by reading the pinned
   source.
5. Raw output was retained for the new suite, the integrated suite (both
   variants) and the reproduction entry point. The 26-test and 61-test runs have
   author-reported summaries only; `evidence-audit.md` §4 states this per run.
6. One elapsed time is quoted: `7.010s` from the retained native-suite artifact.
   The earlier `8.8 s` note had no retained raw output and is withdrawn.
7. No general performance claim is made. The only timing measured in this stage
   is the cost and memory of the CDG-REP-001 open-time check, in
   `integrity-contract.md` §E4 and `evidence/open-cost.txt`; no throughput,
   latency or storage figure was measured.

## 6. What must not follow from this

This directory does not reopen compression, signed boundary cancellation,
attractor repair, minimum evidence representation or BM25 rank-transition
research. It does not claim a new algorithm, and it does not turn into a
benchmark campaign. Production repairs need a separately approved scope.
