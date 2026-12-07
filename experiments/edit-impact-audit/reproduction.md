# Phase 0.2A edit-impact audit: reproduction

Everything below runs offline, on existing local compute, with no downloads, no
paid services and no new dependencies. The audit instrument imports only the
standard library and the repository's own `cdg.temporal`.

## Environment

| Item | Value |
| --- | --- |
| Platform | Linux x86_64 |
| Python | 3.12.3 |
| Base commit | `001a7cc577141f4548b269cb29bc110dcf5e7398` |
| Base tree | `c3f16190519a0f031ee42e2261f0ba52d3db4a0c` |
| Branch | `research/phase-0.2a-edit-impact-audit` |

## Commands

Run from the repository root unless stated otherwise. `.venv` is the repository
virtual environment with the project installed (`pip install -e .`); `scipy` is
not needed by this audit.

```bash
# 1. Correctness fixtures and audit corruption tests (38 tests)
cd experiments/edit-impact-audit
../../.venv/bin/python -m unittest discover -s . -p 'test_*.py'

# 2. Bounded screen, two families per invocation to stay inside the command limit
../../.venv/bin/python opportunity_audit.py \
    --families S1_append_only,S2_localised --out-dir /tmp/eia-a
../../.venv/bin/python opportunity_audit.py \
    --families S3_shift,S4_rewrite --out-dir /tmp/eia-b

# 3. Merge into the committed artifact set, recomputing every summary
../../.venv/bin/python opportunity_audit.py --merge /tmp/eia-a /tmp/eia-b \
    --out-dir . --transitions 60

# 4. Fail-closed audit of the committed artifacts
../../.venv/bin/python audit_results.py .
```

A single-family run is also valid and writes its own `measurements.csv` and
`results.json`; `--merge` exists only so the four families can be produced in two
invocations. `--skip-engine` omits the shipped-engine cross-check.

## What each command produced

| Step | Outcome |
| --- | --- |
| `unittest discover` | `Ran 38 tests — OK` |
| `opportunity_audit.py` (S1, S2) | 60 transitions each, 192 engine checks each, 104 s |
| `opportunity_audit.py` (S3, S4) | 60 transitions each, 192 engine checks each, 107 s |
| `opportunity_audit.py --merge` | 240 rows, four families, protocol digest unchanged |
| `audit_results.py .` | `violation_count: 0`, `verdict: PASS` |

Timings are descriptive single-runner measurements on one machine; they are used
only to compare arms measured inside the same process on the same data.

## Artifacts and hashes

| File | SHA-256 |
| --- | --- |
| `protocol.json` | `fc17014a600c39987bdcf6bea78a8ba17ea2a7bca36d51979e5e2c98d2484c93` |
| `measurements.csv` | `efa24ff2ddd0506969313a65e97d373f25b87b0a3aac6c75bbff22a7e69bb126` |
| `results.json` | recorded inside the file as `protocol_sha256` and `code_sha256` |
| `opportunity_audit.py` | `7d3affbb366b7ea87613a14a0db398aa010814872e04230d3c31891d494995b2` |

`results.json` records the digest of `protocol.json` and of
`opportunity_audit.py` as it produced them; `audit_results.py` re-checks the
protocol digest and refuses to pass if it changed.

## Determinism

The screen is fully seeded (`--seed 2026`). Re-running reproduces the same rows
except for the microsecond columns, which are host measurements. `step`,
`old_source_sha256`, `new_source_sha256`, the token counts, the region counts,
the affected-domain sizes and every modelled unit are deterministic.

## Authentic corpora

None is present in this checkout, so no authentic-workload claim is made.
`results.json` records `authentic_families: []` and an explicit `BLOCKED`
disposition. Supplying a corpus without changing code would mean adding a loader
that yields `(old_tokens, new_tokens)` pairs and a new family id; that loader is
deliberately **not** written here, because the early-termination gate closed the
audit before real-workload measurement was authorized.
