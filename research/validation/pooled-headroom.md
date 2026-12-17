# Pooled ratio-of-sums headroom: verification record

**Status: verified from committed rows. Correction pass, 8 December 2026.
Read-only: no artifact, CSV or experiment was edited.**

## Why this file exists

Issue #151 item R4 quotes two pooled headroom figures, `12.07%` (synthetic,
arm B) and `18.23%` (QASPER). A later consolidation note said they "cannot be
located in committed artifacts" and quarantined them. **That was a definition
error, not a missing artifact.**

The committed summaries (`matched_format_results.json`) carry
mean-of-instance-ratios per block. No summary field carries a pooled value, so
the figures could not be *read* from a summary. They can be *computed* from the
committed row file `experiments/joint-evidence/matched_format_rows.csv`, which is
present, and they reproduce exactly.

## Definition

```
pooled headroom (%) = 100 * ( sum(J_blind) - sum(J_joint) ) / sum(J_blind)
```

over the rows with `arm`, `cap_mode = relative`, `budget_factor = 2.0`, and, for
the synthetic dataset, `sweep = main` (the 240 factor-sweep instances are
excluded).

This is a **ratio of sums**, not a mean of per-instance ratios. It weights each
instance by its objective magnitude. The primary headline estimator in this
repository stays **mean-of-instance-ratios**; the pooled value is reported
separately and is not a replacement, even where it is larger.

## Result

Input: `experiments/joint-evidence/matched_format_rows.csv`,
SHA-256 `c8b26860044c412c871a9fd9fdbcaa909d29297e33cb848acc37679cacd9683d`.

| Dataset | Arm | Rows | Sum `J_blind` | Sum `J_joint` | Pooled headroom |
| --- | --- | ---: | ---: | ---: | ---: |
| synthetic | **B** (matched) | 1,000 | 27,701,662.00 | 24,357,496.00 | **12.072077%** |
| QASPER | **A** (heterogeneous) | 60 | 3,341,034.75 | 2,731,930.75 | **18.230999%** |
| QASPER | **B** (matched) | 60 | 3,329,852.75 | 2,721,403.75 | **18.272550%** |
| synthetic | A (heterogeneous) | 1,000 | 28,759,927.50 | 24,635,081.00 | 14.342340% |
| HotpotQA | A / B | 60 / 60 | — | — | 0.004466% / 0.029282% |

## Which figure belongs to which arm

- **`12.07%` is verified for synthetic arm B** (matched-format accounting).
- **`18.23%` is verified only for QASPER arm A** (heterogeneous accounting). It
  is **wrong** if presented as matched-format QASPER.
- The consistent matched-format pooled pair is **12.0721% synthetic arm B** and
  **18.2726% QASPER arm B**.
- Issue #151 does not name the QASPER arm. Every document that quotes these
  figures must name the arm.

For contrast, the mean-of-instance-ratios values on the same rows are 10.0427%
(synthetic arm B) and 16.0159% (QASPER arm B); 16.0100% is the heterogeneous
QASPER arm A mean. The pooled and mean estimators are not interchangeable.

## Reproduction

```bash
python3 - <<'PY'
import csv
rows = list(csv.DictReader(open("experiments/joint-evidence/matched_format_rows.csv")))
def pooled(arm, ds, beta=2.0, cap="relative"):
    sel = [r for r in rows
           if r["arm"] == arm and r["cap_mode"] == cap and r["dataset"] == ds
           and abs(float(r["budget_factor"]) - beta) < 1e-9
           and (ds != "synthetic" or r["sweep"] == "main")]
    blind = sum(float(r["J_blind"]) for r in sel)
    joint = sum(float(r["J_joint"]) for r in sel)
    return len(sel), blind, joint, 100 * (blind - joint) / blind
for arm, ds in (("B", "synthetic"), ("A", "qasper"), ("B", "qasper")):
    print(arm, ds, pooled(arm, ds))
PY
```

## What this record changes, and what it does not

- The earlier "cannot be located" statement is corrected as a **definition
  error**: the value is computed, not stored, and it is reproducible.
- The quarantining instruction is superseded for these two figures, and the
  registry exceptions that existed only to allow them are removed because the
  audited documents no longer print the values without naming the arm.
- No artifact, no CSV and no experiment output was edited. The estimator is
  unchanged.
