# Phase 0.2A corroboration (read-only)

A bounded arithmetic corroboration of the archived Phase 0.2A headline. It **does not reopen Phase
0.2A**, does not alter any Phase 0.2A file, and does not re-run any measurement. Phase 0.2A's
disposition at base `66642b93` remains **REJECT**; nothing here changes it.

## Scope limitation — this is not the requested literature record

The supplementary record originally requested was the separate researcher model's literature report
on incremental view maintenance, signed multiplicities and the relevant prior art. **That report was
never received in this environment.** What follows is a different deliverable: a recomputation of the
existing synthetic Phase 0.2A benchmark arithmetic, which was also asked for but is not a substitute
for the literature record.

Neither document may stand in for the other. This file says nothing about IVM semantics, signed
multiplicities, or prior art, and must not be cited as if it did; conversely, a literature report
would not corroborate arithmetic. The substitution is recorded here rather than left to be inferred,
and the missing literature record requires the report itself or a new literature review — neither of
which is in scope for the documentation-only correction cycle.

## What was read

| File | Role |
| --- | --- |
| `experiments/edit-impact-audit/measurements.csv` | 240 per-configuration measurement rows with baseline and candidate timings and query counts |
| `experiments/edit-impact-audit/results.json` | The published per-family headroom percentages, `transitions_per_family`, and the record's own `authentic_families` field |

Read only. No file under `experiments/edit-impact-audit/` was written, moved or regenerated.

## Method

For each family, headroom was recomputed two ways from the raw columns:

- **Pooled ratio of sums** — `(Σ baseline_c − Σ candidate) / Σ baseline_c`, which is what the
  published percentages use;
- **Mean of per-row ratios** — the average of each row's own relative saving, reported only to show
  the definitional difference.

No timing was re-executed, so this corroborates the *arithmetic of the published summary*, not the
measurements themselves.

## Result — pooled values reproduce the archive exactly

| Family | Rows | Arm E pooled | Arm F pooled |
| --- | ---: | ---: | ---: |
| `S1_append_only` | 60 | **4.9993%** | **5.4042%** |
| `S2_localised` | 60 | **7.9551%** | **8.7162%** |
| `S3_shift` | 60 | **5.6586%** | **5.9578%** |
| `S4_rewrite` | 60 | **40.1898%** | **66.5821%** |

Every pooled value matches `results.json` to all four published decimals — the largest absolute
difference is under 0.00005 pp, i.e. rounding only. The mean-of-per-row-ratios definition differs
from the published figures by at most 0.143 pp on these families, so the headline is not an artefact
of an unusual averaging rule; it is the pooled definition, stated plainly.

**Scope warning that must travel with these numbers.** `results.json` records
`authentic_families: []`: all four families are the synthetic S1–S4 edit-impact workloads, and there
are **no authentic-family Phase 0.2A figures** to corroborate. What is reproduced below is the
synthetic-family headline, exactly as archived. That is consistent with Phase 0.2A's REJECT at
`66642b93` and is not a step toward reversing it.

| Check | Value |
| --- | --- |
| Measurement rows | 240 |
| Phrase-transition query checks (`Σ query_count`) | 30,720 |
| Pooled arm-E range across families | 4.9993% – 40.1898% |
| Pooled arm-F range across families | 5.4042% – 66.5821% |
| Published-definition match | exact, all 8 family/arm pairs |

`reconstruct.py` encodes four of these as machine checks (`phase02_rows`, `phase02_queries`,
`phase02_s1`, `phase02_s4`), which is why they appear in `independent-reconstruction.json`.

## What this establishes, and what it does not

**Establishes.** The archived Phase 0.2A summary follows arithmetically from its own committed
measurements under the stated pooled definition, at 240 rows and 30,720 checks, with no
family-selection or averaging-rule anomaly.

**Does not establish.** That the underlying timings are correct, reproducible on another host, or
free of the confounders the Phase 0.2A review identified. A summary that follows from its inputs is
not evidence that the inputs are sound — the same limitation the report records for every other
round's counters.

**Bearing on the current claim.** None directly: Phase 0.2A studies phrase-transition cost under
edit impact, not archive storage. Its relevance here is limited to the reviewer's request that the
archived headline be shown to be arithmetic rather than asserted, so that the surrounding ledger can
be trusted where it cites it.
