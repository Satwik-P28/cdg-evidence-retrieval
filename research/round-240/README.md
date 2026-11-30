# Round 240 — external baselines, independent verification, prospective generalization

Branch `research/round-240-external-baseline-verification`, from `03257b6` on
`research/round-238-deadline-repro`. Protocol frozen at `4af4e4a` **before** any
measurement; evidence at `3afbb28`; documents in the commit that adds this file.

| file | what it is |
|---|---|
| `PROTOCOL.md` (repo root) | hypotheses, pins, grids, metrics, exclusions, statistics, falsifiers, amendments |
| `LITERATURE_AND_BASELINE_AUDIT.md` | every baseline, executed or not, with licence and reason |
| `EXTERNAL_BASELINE_RESULTS.md` | Git packs, xdelta3, zstd, CDC, checkpoints, WikECD (partition-matched) |
| `INDEPENDENT_REFERENCE_REPORT.md` | Node reference vs production on 44 comparisons, P1–P13 |
| `ADVERSARIAL_VALIDATION_REPORT.md` | 31 controls, one genuine verifier defect |
| `GENERALIZATION_REPORT.md` | three unused histories, frozen policy |
| `CROSS_ENVIRONMENT_REPORT.md` | fresh-directory rebuild; TimIR toolchain matrix |
| `REPRODUCE.md` | every command, expected outputs, failure log |
| `INDEPENDENT_REVIEW.md` | unsigned adversarial assessment (not an external review) |
| `CLAIM_LEDGER_UPDATE.md` | 14 claims: evidence, metric, limitation, status |
| `PUBLICATION_DELTA.md` | manuscript deltas and LaTeX replacements |
| `raw/` | machine-readable results, one JSON per experiment |
| `tables/` | CSV tables generated from `raw/` |
| `figures/` | SVG frontiers (storage vs worst-case decoded ratio) |
| `logs/` | TimIR build logs, both outcomes |
| `fixtures/` | the externally generated fixture (seed 240) |
| `ci/` | a workflow definition that was **not** executed |
| `reviewer/` | quick start, smoke/representative targets, extraction test |

## The four findings that matter

1. **Content-defined chunking dominates CDG on two of three corpora** at worst-case
   decoded ratio 1.0 (flaskdocs 192,593 B vs 641,979 B; bips 543,694 B vs 568,414 B).
2. **Git depth-50 packs are smaller than CDG on every corpus** (16–63% on payload) but
   are offline and need 4.3–11.9× decoded work.
3. **WikECD 0.1.1 stores literals in all 42 configurations**, including on native
   Wikipedia; the 1.84–11.93× ratio is against a baseline that never deltas.
4. **The frozen replay comparator accepts `NaN`**, and the receipt field
   `prefix_sha256` cannot be reproduced from the specification.

Two things the round did **not** do: run the TimIR service (no MariaDB/MonetDB/Docker),
and obtain independent human reproduction (status PENDING).
