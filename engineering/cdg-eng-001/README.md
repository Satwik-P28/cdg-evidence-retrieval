# CDG-ENG-001 — End-to-end evidence integrity and algorithmic gap identification

Stage 0 only: a contract, an implementation audit, one newly tested
cross-component invariant, and a negative algorithmic-gap audit.

- **Status:** Stage 0 complete, awaiting independent review. No production file
  is changed. No repair, no Stage 1, no benchmark, no new research question.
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

| Guarantee | Classification |
| --- | --- |
| E1 committed generation immutability | VERIFIED |
| E2 byte-exact source reconstruction | VERIFIED |
| E3 bounded decoding of independently compressed frames | VERIFIED |
| E4 oracle-equivalent lexical counts and byte spans | VERIFIED |
| E5 historical receipt replay after subsequent commits | VERIFIED |
| E6 atomic publication under the interruption model | PARTIAL |
| E7 detection of source, index and manifest corruption | PARTIAL |
| E8 clean-checkout reproduction | VERIFIED |

Two limitations are recorded, not repaired:

- **OD-1** — the manifest authenticates its generation summary and vocabulary
  but not its own per-revision records. A local rewrite that points a revision at
  another committed source is caught by a receipt (`StaleEvidenceError`) and not
  by an ordinary query. Class B: known mechanism (hash root) applied
  incompletely. This is also the documented boundary "no manifest signing".
- **OD-2** — the five-stage crash injection cited in
  `docs/consolidation/engineering-capabilities.md` belongs to the round-119/129/130
  implementations, not to `cdg/engine.py`. Class C: missing test harness.

**No algorithmic gap was found.** No new algorithm is proposed, and no claim of
novelty, performance, security or semantic truth is made.

## 3. Artifacts

| File | Content |
| --- | --- |
| `protocol.json` | frozen contract, budget, exclusions, commands, stop criteria, decision |
| `integrity-contract.md` | objects, invariants E1–E8, the selected invariant CV-1 |
| `fault-model.md` | supported failures F1–F9, trust assumptions T1–T5, exclusions |
| `guarantee-matrix.json` | the eight classifications with implementation, tests, evidence and limits |
| `evidence-audit.md` | implementation and test references, coverage decision, executed commands, limits |
| `algorithmic-gap-audit.md` | OD-1…OD-4 classes, reduction attempts, proposed repair scope |
| `decision.md` | disposition, stop criteria, why there is no algorithmic contribution, next action |
| `test_cross_component_evidence_binding.py` | the new three-case suite for CV-1 |
| `evidence/` | raw test output, environment manifest, reproduction log and report |

## 4. Reproduction

All commands run from the repository root. `python3` is CPython 3.12.3.

**4.1 The new suite (no extra dependency, raw source mode):**

```bash
python3 -m unittest engineering/cdg-eng-001/test_cross_component_evidence_binding.py -v
```

Expected: `Ran 3 tests ... OK`. Raw output: `evidence/test-run.txt`.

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

Expected: `Ran 177 tests ... OK (skipped=1)`. Without `SQLITE3EXT_INCLUDE`
the same 177 cases run and **2 fail by design** (native baseline required);
that output is kept in `evidence/integrated-suite-no-native.txt`.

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
permitted omission (the external BIPs corpus case). Raw output:
`evidence/reproduce-run.log`; machine report: `evidence/reproduce-report.json`
(a compact extract: summary, environment, check statuses, figure statuses; the
full report is regenerated by the same command).

**4.5 Environment:** `evidence/environment.json` records interpreter, platform,
SQLite, gcc, `zstandard` version, base commit and tree, and the SHA-256 of every
implementation file consulted.

## 5. Evidence limitations

1. The tested code is `main`, not this branch; this branch only adds the
   artifacts and the test.
2. The evidence comes from the same author and machine. It is reproducible, not
   independently replicated.
3. One integrated case is skipped (needs an external pinned Git clone). One
   reproduction figure is `MISSING ARTIFACT` (R30) and five need uncommitted
   data; none is used as evidence here.
4. Receipts are consistency commitments, not signatures; the fault model excludes
   a local writer who rewrites the manifest.
5. No timing, throughput or storage measurement was taken in this stage.

## 6. What must not follow from this

This directory does not reopen compression, signed boundary cancellation,
attractor repair, minimum evidence representation or BM25 rank-transition
research. It does not claim a new algorithm, and it does not turn into a
benchmark campaign. Production repairs need a separately approved scope.
