# Repository architecture and preservation contract

This file records what lives where, which layers are allowed to change, and what must
not be removed. It is a navigation and preservation contract, not a description of a
finished system.

## Layers

| Layer | Paths | May change? | Notes |
|---|---|---|---|
| Active infrastructure | `experiments/round-251/{qcodec,transport,corpus251}.py`, `experiments/round-290/{longchain,plan2,sparse,primary,run290,make_manifest,extract_log,fts5_control,test_round290}.py` | yes | codec, alignment, tokenizer contract, container, kernels, runners |
| Reusable algorithms | `experiments/round-268/{algebra,pipeline,plan}.py`, `experiments/round-290/sparse.py` | yes, with regression tests | dual-plan algebra, dense and sparse kernels |
| Frozen experiments | `experiments/round-2*/`, `research/round-2*/` (historical rounds) | **no** | each round's code and report is a historical record |
| Raw evidence | `research/**/raw/*.json`, `source-archives/`, `artifact/` | append only | never overwrite a measurement; add a new file |
| Publication artifacts | branch `publication/acmse-2027` (`54e9ac1`), `validation/` evidence used by it | **no** | must not be modified from a research branch |

`main` (`bb459f3`) and `publication/acmse-2027` (`54e9ac1`) are out of bounds for
experimental work. `research/consolidated-next` (`281acace`) is the parent of this
campaign branch.

## Inventory at this branch

1,583 tracked paths: 681 `research`, 628 `experiments`, 122 `validation`,
114 `.github`, 16 `artifact`, 8 `source-archives`, 7 `docs`, 2 `third_party`, plus
`README.md` and `PROTOCOL.md`. There are 74 groups of identical Git blob ids with 92
extra paths (≈1.27 MB of logical duplicated content).

**Nothing was deleted or moved in this campaign.** Git already stores one copy of each
duplicated blob, so removing the extra paths frees essentially no repository storage,
while several of them are pinned fixtures and dependency copies read by reproduction
scripts and CI workflows. Consolidation by deletion was therefore rejected as
value-destroying. Duplication remains a documentation problem, not a storage problem.

## Preservation contract

Historical entry points stay functional:

1. Every `experiments/round-*/run*.py` and pipeline module keeps its import paths and
   call signatures. Corrected behaviour is added alongside (R290 modules) or pinned by
   a test that documents the old behaviour as wrong (`test_round290.py` errata cases),
   never silently changed in place.
2. No raw JSON is rewritten. A re-measurement produces a new file; the old artifact
   stays. `raw/r290-tz-64-log-extract.json` is an example: it records that its values
   were transcribed from a log, because that run never wrote its own JSON.
3. Historical reports are not edited. Corrections go to `research/round-290/ERRATA.md`
   and that file states it takes precedence for the active record.
4. The publication branch is read-only from here. Nothing in this campaign is a
   publication artifact.

## Where the current campaign lives

- `experiments/round-290/` — sparse kernel, strict container v2, primary arms,
  history freezer, runners, log extractor, FTS5 control, test suite.
- `research/round-290/raw/` — frozen manifests and measured results.
- `research/round-290/REPORT.md` — what was measured, negative results, gaps.
- `research/round-290/ERRATA.md` — corrections with executable pins.
- `research/STATE.md` — the single active research state.
- `research/PARETO_FRONTIER.json` — inherited AP frontier plus a separate,
  non-comparable per-corpus section for these measurements.
