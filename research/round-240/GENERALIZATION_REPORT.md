# R240 prospective generalization

Raw evidence: `raw/generalization-{rustbook,numpydocs,pgsqldocs}.json`; table:
`tables/generalization.csv`. Code: `experiments/round-240/generalization.py`.

## 1. What was frozen before measurement

`PROTOCOL.md` §4.3 fixed the three corpora, their upstream pins, the path rule, the
window and cohort sizes, and the rule that the frozen CDG policy is used unchanged. The
choice was made by reading repository history, not by looking at outcomes: none of the
three pins appears in any earlier round's manifests (`grep` over `experiments/*/results-*.json`
and `research/rounds/`), and the corpora were cloned after the protocol commit.

| corpus | upstream | pin | path rule | window | cohort | licence |
|---|---|---|---:|---:|---:|---|
| rustbook | `rust-lang/book` | `c976903459e37407cfa6964530ea3469957b3549` | `src/**.md` | 400 | 60 | MIT OR Apache-2.0 |
| numpydocs | `numpy/numpy` | `483470dbe09da4e36e58b2e93f179193d7eec6f3` | `doc/source/**.rst` | 400 | 80 | BSD-3-Clause |
| pgsqldocs | `postgres/postgres` | `e6671a7489e933d5e8a5e0380a9e4fb0602d9141` | `doc/src/sgml/**.sgml` | 400 | 80 | PostgreSQL licence |

Collector rule, query plan, writer, scorer, receipt format and accounting are the frozen
ones from R129/R131/R132/R206. Nothing was tuned per corpus.

## 2. Results

| corpus | revisions | documents | raw source B | snapshot archive B | `bounded_anchor` archive B | complete reduction | max decoded ratio | score error | receipts | reconstructions |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rustbook | 421 | 52 | 5,385,417 | 4,456,448 | 2,899,968 | **34.93%** | 2.472 | 0.0 | 320 | 421/421 |
| numpydocs | 180 | 80 | 1,885,153 | 1,740,800 | 1,191,936 | **31.53%** | 2.266 | 0.0 | 320 | 180/180 |
| pgsqldocs | 151 | 77 | 7,043,685 | 3,952,640 | 2,695,168 | **31.81%** | 2.098 | 0.0 | 320 | 151/151 |

Every revision reconstructed byte-exactly; both pointwise bounds hold (max decoded ratio
2.098–2.472 ≤ 2.5, depth ≤ 1); 320 ranking comparisons per corpus against an
independently rebuilt native active index with maximum absolute score error 0.0; all
receipts replay.

The reduction is measured on the **complete** archive (one post-`VACUUM` SQLite file),
not on payload, so it includes index and metadata growth that the delta policy brings.

## 3. What this does and does not establish

* It **does** reproduce the paper's central mechanism on three histories the policy was
  never tuned on: 31.5–34.9% complete-archive reduction at a bounded 2.5× decoded
  budget, with exact reconstruction and exact ranking.
* It **does not** give a confidence interval. Three corpora chosen for being technical
  documentation in ASCII-ish markup are not a random sample; all three are
  documentation trees with many small files, which is the regime where a literal anchor
  plus one delta is cheap. A history of large binary artefacts, or one with very high
  cross-file duplication, would look different — and the flask result in
  `EXTERNAL_BASELINE_RESULTS.md` §3.1 shows what happens when duplication is high.
* The reduction here (31.5–34.9%) is **lower** than the frozen cohorts' (R129 reports
  ~42% for cpython), consistent with these trees having shorter per-path histories.
* numpydocs produced only 180 revisions from a 400-commit window and a cohort of 80
  paths; that is the collector rule working as specified, not a shortfall that was
  papered over.

## 4. Selection independence

The protocol asked for a corpus chosen by a person who has not seen expected outcomes.
That did not happen: no unaffiliated person was available, and the three corpora were
chosen by the agent from the frozen rule. This is a **limitation of this round**, stated
here rather than glossed: the selection is prospective with respect to outcomes (the
pins and rules were fixed and committed first), but it is not independent of the author.

## 5. Failure log

| attempt | outcome |
|---|---|
| first `generalization.py` run on rustbook | passed on first execution (34.93%) |
| numpydocs, pgsqldocs | passed (see table) |
| collector manifest check | `pin drift` guard is active in both `generalization.py` and `budget_archive.collect`; no drift observed |
