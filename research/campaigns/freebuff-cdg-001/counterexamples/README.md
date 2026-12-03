# Counterexamples

The 100,000-comparison differential run finished with **zero mismatches**, so this campaign has no
genuine failing witness to preserve. The directory is intentionally kept: it is where the runner
writes witnesses if a future change breaks exactness.

Negative controls exercised in `tests/integrated/test_differential.py` and
`tests/integrated/randomized.py`:

- a kernel that drops the `+1` boundary case (must be rejected),
- an occurrence-major kernel that swaps coefficients (must be rejected),
- a shared counter that ignores the local (modified) region (must be rejected),
- an endpoint row with duplicate positions and zero/negative coefficients (must be either rejected
  or matched by the oracle, depending on the contract under test),
- a candidate that returns active-set counts for all-history queries (must be rejected).

The runner detects each control; the differential report records
`"negative_controls_all_detected": true`.

Reproduce:

```bash
PYTHONPATH=.:tests/integrated python3 tests/integrated/randomized.py \
  --comparisons 100000 --seed 20261203 \
  --out research/campaigns/freebuff-cdg-001/randomized-100k.json \
  --witness-dir research/campaigns/freebuff-cdg-001/counterexamples
```

A failure writes a JSON witness with the history, query, expected output, actual output, candidate
identity, seed and revision, plus a minimized history when the generic minimizer succeeds.
