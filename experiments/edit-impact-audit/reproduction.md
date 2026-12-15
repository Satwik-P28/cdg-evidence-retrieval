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
# 1. Correctness fixtures, signed-multiplicity regressions and audit corruption tests
cd experiments/edit-impact-audit
../../.venv/bin/python -m unittest discover -s . -p 'test_*.py'

# 2. Bounded screen, two families per invocation to stay inside the command limit
../../.venv/bin/python opportunity_audit.py \
    --families S1_append_only,S2_localised --out-dir /tmp/eia-a
../../.venv/bin/python opportunity_audit.py \
    --families S3_shift,S4_rewrite --out-dir /tmp/eia-b

# 3. Merge the corrected generator's partial runs (timings from this re-run are
#    retained as a check only; they are NOT the committed measurements)
../../.venv/bin/python opportunity_audit.py --merge /tmp/eia-a /tmp/eia-b \
    --out-dir reruns/2026-12-07-corrected-accounting --transitions 60

# 4. Build the committed artifact set: reviewed timings + corrected deterministic
#    accounting, after verifying the two runs agree on every other column.  Also
#    derives the two modelled-decomposition columns; this needs no re-run.
../../.venv/bin/python apply_correction.py \
    --reviewed reviewed-heads/ad7f219 \
    --rerun reruns/2026-12-07-corrected-accounting \
    --out .

# 5. Fail-closed audit of the committed artifacts
../../.venv/bin/python audit_results.py .
```

A single-family run is also valid and writes its own `measurements.csv` and
`results.json`; `--merge` exists only so the four families can be produced in two
invocations. `--skip-engine` omits the shipped-engine cross-check.

## What each command produced

| Step | Outcome |
| --- | --- |
| `unittest discover` | `Ran 68 tests — OK` (41 fixture/correctness, 27 audit-corruption) |
| `opportunity_audit.py` (S1, S2) | 60 transitions each, 192 engine checks each, 94 s |
| `opportunity_audit.py` (S3, S4) | 60 transitions each, 192 engine checks each, 106 s |
| `opportunity_audit.py --merge` | 240 rows, four families, protocol digest unchanged |
| `apply_correction.py` | 240 rows, 25 deterministic columns verified identical, 2 derived columns written, exit 0 |
| `audit_results.py .` | `violation_count: 0`, `verdict: PASS` |

Timings are descriptive single-runner measurements on one machine; they are used
only to compare arms measured inside the same process on the same data.

## The correction, and why timings were not replaced

Independent review of head `ad7f219` found that the signed multiset difference was
computed with `Counter.__sub__`, which discards zero and negative multiplicities.
`Counter({"alpha": 1}) - Counter({"alpha": 3})` is empty, not `{"alpha": -2}`. The
correct operation is `signed = new.copy(); signed.subtract(old)`.

That defect made the residual multiplicity and the gold ceiling wrong for 180 of
240 rows. It is fixed in `signed_difference()` / `cancellation_stats()`, and the
identity is now enforced rather than assumed, per row:

```
residual_window_multiplicity
    = affected_old_starts + affected_new_starts - 2 * cancelled_window_pairs
```

where `residual = Σ_w |new_w − old_w|` is the uncancelled absolute signed mass and
`cancelled = Σ_w min(new_w, old_w)` counts paired windows. These are different
quantities; the first version of the report used the second as though it were the
first.

Corrected family means: **49.9333** (S1), **103.1000** (S2), **45.9000** (S3),
**7208.0000** (S4), against the previously reported 49.93 / 51.72 / 34.95 / 3,604.
The rewrite control cancels a mean of **1,139.23** paired windows per transition,
about **24%** of combined affected multiplicity — it is not a zero-cancellation
workload.

The corrected generator re-run reproduces every deterministic column bit-for-bit
but re-measures the clock columns, and those differ from the reviewed run on this
host by up to ~11% (mean `SharedIndex.build`: 33,146 → 31,966 µs on S1, 34,183 →
30,458 µs on S2, 35,105 → 31,735 µs on S3, 24,325 → 22,993 µs on S4). Substituting
those readings would silently replace the reviewed measurements, so the committed
artifact set keeps **all ten timing columns exactly as reviewed** and takes only
the corrected deterministic columns from the re-run. `apply_correction.py` aborts
if any of the other 25 deterministic columns disagrees, which is what licenses
mixing the two sources.

The gold ceiling stays on the reviewed clock:
`oracle_h_us_est = candidate_f_query_us × oracle_h_units / candidate_f_units`, with
the corrected `oracle_h_units`. It remains a **hypothetical work estimate**, not a
latency measurement, and `F − H` is not a causal decomposition of cancellation.

## Artifacts and hashes

| File | SHA-256 |
| --- | --- |
| `protocol.json` (unchanged, frozen) | `fc17014a600c39987bdcf6bea78a8ba17ea2a7bca36d51979e5e2c98d2484c93` |
| `reviewed-heads/ad7f219/measurements.csv` (as reviewed) | `efa24ff2ddd0506969313a65e97d373f25b87b0a3aac6c75bbff22a7e69bb126` |
| `reviewed-heads/ad7f219/results.json` (as reviewed) | `eb9986ba2feed4d5bfda6819a5d5cf8ea2cffb0dbdeb86aedb1c82d865a636ab` |
| `measurements.csv` (corrected, 240 rows × 40 columns) | `0c8d2c3d49e14f533aa1e25d5695193a9676015a5c9a69180eaf8ba09bebe83a` |
| `results.json` (corrected summary) | `7f86ca976d11591e4d263c332e1717868b37f6f163623e81e43b7523da194acf` |
| `reruns/2026-12-07-corrected-accounting/measurements.csv` | `9a39fa6717d1e44f13127c16295205bf866e23a53008fdc3b6965ac7af38802f` |
| `opportunity_audit.py` | `70690a88d28edefd4cd379c4dfe6daa1a31655b00205757e12396574bc23c48e` |
| `apply_correction.py` | see `results.json` → `correction.code_sha256` |
| `audit_results.py` | `c8fbfa830e07131c5e55e977e724f373a4b65e878953ee77342e0117882725ad` |

`results.json` records the digest of `protocol.json`, of the generator that
produced the reviewed rows (`generator_code_sha256`), of `apply_correction.py`
(`correction.code_sha256`), and the digests of both measurement files it was built
from. `audit_results.py` re-checks the protocol digest and refuses to pass if it
changed.

The reviewed head is preserved because the review's findings refer to it. Nothing
in `reviewed-heads/` is used as a reportable measurement; it is the input the
correction is defined against.

## Determinism

The screen is fully seeded (`--seed 2026`). Re-running reproduces the same rows
except for the microsecond columns, which are host measurements. `step`,
`old_source_sha256`, `new_source_sha256`, the token counts, the region counts,
the affected-domain sizes, the residual and cancelled multiplicities, and every
modelled unit are deterministic — the correction relies on exactly this, and
verifies it on every row before transplanting.

## The modelled decomposition (`H0`)

The batch arm and the gold arm are charged on different scales, so their
difference is not a cancellation measurement:

```
W_F  = 2 · Σ m·A_m + Q           W_H = Σ m·(A_m − 2·K_m) + Q
W_H0 =     Σ m·A_m + Q           = (W_F + Q) / 2
W_F − W_H  = Σ m·A_m  +  2·Σ m·K_m
```

`no_cancellation_units` is `W_H0` and `cancellation_specific_units` is
`W_H0 − W_H`. Both are derived from `candidate_f_units`, `query_count` and
`oracle_h_units` — committed columns only, so the second correction ran **no
benchmark and no new measurement**. `audit_results.py` enforces both identities on
every row and requires that zero cancelled windows imply zero cancellation-specific
modelled work; `opportunity_audit.py` asserts the same inside the generator.

`composite_modelled_difference_pct` retains the earlier `F − H` figures for
continuity and is labelled composite, because it mixes the factor-of-two accounting
difference with cancellation. These are modelled quantities under the declared
hypothetical conversion, not latencies and not proven bounds.

## Protocol chronology

`protocol.json` and the results are submitted in one commit. That establishes they
are internally consistent; it does **not** independently establish that the
protocol was frozen before the measurements were taken, and no timestamp evidence
is manufactured here to suggest otherwise. `audit_results.py` reports
`chronology: "not established by this script"` for the same reason.

## Authentic corpora

None is present in this checkout, so no authentic-workload claim is made.
`results.json` records `authentic_families: []` and an explicit `BLOCKED`
disposition. Supplying a corpus without changing code would mean adding a loader
that yields `(old_tokens, new_tokens)` pairs and a new family id; that loader is
deliberately **not** written here, because the early-termination gate closed the
audit before real-workload measurement was authorized.
