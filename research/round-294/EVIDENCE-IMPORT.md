# Evidence import manifest (R294)

This branch integrates two research histories that diverged at `9e3b22041416`.

| imported record | commit | integrated here | where its evidence lives |
| --- | --- | --- | --- |
| R293 occupied-slab gate | `cd769653300b` | True | research/round-293/ |
| R290 primary factorization | `f380ef158fe3` | True | research/round-290/, experiments/round-290/ |
| R292 corrected FTS5 baseline | `909a4ce78929` | True | research/round-292-fts5/ (moved from research/round-292/) |

## Conflict resolution

Both histories wrote `research/round-292`. The FTS5 baseline record (REPORT/CORRECTION/HANDOFF and `r292-*.json`) is preserved under the unique identifier **R292-FTS5** in `research/round-292-fts5/`; the CDG-Evolve campaign keeps `research/round-292/`. The append-only registries `research/EXPERIMENTS.jsonl` and `research/HYPOTHESES.json` were unioned by id, with the newer errata-bearing record winning for duplicate ids. No R292 or R293 artifact was overwritten and no artifact was rewritten.

## Protected refs

- `origin/main`: expected `bb459f302342194cb1fe4b2a9c9b8dd10e000d97`, observed `bb459f302342194cb1fe4b2a9c9b8dd10e000d97`, unchanged: True
- `origin/publication/acmse-2027`: expected `54e9ac1`, observed `54e9ac1436f7b1a9630da6acb209999c138d4346`, unchanged: True

## Newer commits inspected before starting

- R290_branch_after_f380ef1: ['909a4ce R292: correct the FTS5 baseline and account for a complete archive', '8e2575c R292 audit reference-row mismatch and record local exact counting probes']
- R293_branch_after_cd76965: none
