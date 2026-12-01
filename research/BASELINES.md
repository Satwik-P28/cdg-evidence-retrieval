# Baseline capability matrix

Required by R279: match functionality before comparing numbers. `Y` = supported
and exercised here, `N` = absent, `?` = inherited claim, not verified in this
checkpoint.

| baseline | original source | selective source access | historical query | exact positions | exact ranking | updates | evidence auth | completeness proof | re-measured here |
|---|---|---|---|---|---|---|---|---|---|
| SQLite FTS5 (contentless + content) | Y | N | N (one index per state) | Y (positions) | Y (bm25) | Y (rebuild) | N | N | N (R251 numbers inherited) |
| R173 blocked positional index (CDG, zstd) | Y | Y | Y | Y | Y | Y | N | N | N (inherited) |
| gap-comp / gap-dict / gap-dedup (R251 controls) | Y | Y | Y | Y | Y | Y | N | N | N (inherited) |
| signed windows (R165/R169) | Y | Y | Y | Y | Y | Y | N | N | N |
| R251 transport archive | Y | Y | Y | Y | Y | Y | N | N | N |
| R251 shared-persist transport | Y | Y | Y | Y | Y | Y | N | N | N |
| this round's dual slab plan | N (index auxiliary) | N | Y | copied counts only | N | N | N | N | Y (exactness only) |
| Git pack / seekable zstd | N | Y | N | N | N | Y | Y (hash) | N | N |
| r-index / subsampled r-index | Y | Y | ? (snapshots) | Y | N | N | N | N | N |
| He–Suel versioned fragment index | Y | Y | Y | Y | N | Y | N | N | N |

Consequences for this checkpoint:

* The dual plan is **not** a complete evidence archive: it stores no source and
  cannot answer ranking. It may only be compared against other *index-only*
  auxiliary representations, and only once R273 gives it a complete serialized
  format with the source and positional fallback charged.
* No baseline was re-measured in R268–R272. All external numbers quoted in the
  reports are inherited from R251/R255 and are labelled as such.

## Baseline implementations available in this workspace

| baseline | path | status |
|---|---|---|
| FTS5 | `experiments/round-251/controls251.py::Fts5History` | executable |
| R173 blocked index | `experiments/round-251/controls251.py::R173History` | executable |
| gap / signed controls | `controls251.py::GapHistory` | executable |
| transport | `experiments/round-251/transport.py` | executable |
| dual plan | `experiments/round-268/plan.py` | executable (index-only) |
| Git pack | `experiments/round-242/git_packs.py` | executable |
| seekable zstd | `experiments/round-109` | executable |
| r-index / He–Suel | — | **not implemented**; must be added before any claim that challenges them |
