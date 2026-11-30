# GENERALIZATION_REPORT.md — R242

Raw evidence: `raw/generalization-wiki.json`, `raw/properties.json`. Fetch and code:
`experiments/round-242/fetch_wiki_holdout.py`, `wiki_holdout.py`, `properties.py`.
Tables: `tables/generalization.csv`.

## 1. Prospective design

Eight English Wikipedia articles were fixed in the commit that introduced the fetcher
(`fetch_wiki_holdout.py`, commit `9dee7d2`), before any text was fetched. None appears
in R240's ten-article set. Depth 60 revisions per article; 480 revisions, 23,663,879 B.
Three revisions were withheld by the API (two Rsync, one Digital preservation) and are
recorded as skipped, not silently replaced. Wikipedia text is CC BY-SA 4.0, is written
only under the git-ignored `corpora/`, and is not committed; only digests and sizes are.

Each article is measured under three arms on identical revision texts: one zstd-6 frame
per distinct revision (`literal`), the R242 gear-512 individual CDC arm, and the frozen
source-only CDG accounting arm. Literal and gear arms reconstruct **every** revision
byte-exactly from the serialized image; CDG is an accounting arm on this family and its
decode is not re-run here.

## 2. Result

| article | revs | raw B | literal B | gear-512 B | CDG B | CDG ratio |
|---|---:|---:|---:|---:|---:|---:|
| B-tree | 60 | 3,220,588 | 1,096,151 | 131,412 | 97,594 | 3.03% |
| Merkle tree | 60 | 918,479 | 278,122 | 90,907 | 28,981 | 3.16% |
| Content-addressable storage | 60 | 1,268,848 | 489,686 | 112,671 | 270,151 | 21.29% |
| Rsync | 60 | 1,595,636 | 539,740 | 103,636 | 84,651 | 5.31% |
| Delta encoding | 60 | 857,358 | 329,301 | 120,831 | 90,474 | 10.55% |
| Unicode | 60 | 6,893,777 | 1,921,912 | 184,452 | 72,929 | 1.06% |
| Digital preservation | 60 | 7,601,881 | 2,101,788 | 224,253 | 86,147 | 1.13% |
| Consistent hashing | 60 | 1,307,312 | 485,469 | 113,443 | 60,039 | 4.59% |
| **total** | **480** | **23,663,879** | **7,242,169 (30.60%)** | **1,081,605 (4.57%)** | **790,966 (3.34%)** | |

Exact reconstruction: 480/480 revisions for literal and 480/480 for gear-512. The CDG
total is 3.34% of source on this family, against 4.98–12.36% on the documentation
corpora, and it is smaller than both comparators in aggregate.

**One article disagrees.** On *Content-addressable storage*, gear-512 retains 112,671 B
against CDG's 270,151 B: chunk dedup wins by 2.4×. The article has the lowest repeat
fraction (3.3%) but a high small-change fraction (81.4%), so repeated near-identical
revisions do not explain it. No causal explanation is offered: the exception is reported
as observed, not explained away. The aggregate claim is "smaller on seven of
eight articles and in total", not "always smaller".

## 3. Corpus properties (exploratory)

Measured after the arms were frozen, with no parameter changed as a result
(`raw/properties.json`):

| corpus | revs | median B | exact repeats | consecutive small change (<1%) | median abs size change | reverts |
|---|---:|---:|---:|---:|---:|---:|
| B-tree | 60 | 53,946 | 5.0% | 100% | 16 | 3 |
| Merkle tree | 60 | 15,245 | 28.3% | 79.7% | 27 | 17 |
| Content-addressable storage | 60 | 22,995 | 3.3% | 81.4% | 24 | 2 |
| Rsync | 60 | 27,685 | 6.7% | 79.7% | 35 | 4 |
| Delta encoding | 60 | 13,532 | 10.0% | 84.8% | 30 | 6 |
| Unicode | 60 | 115,006 | 16.7% | 100% | 19 | 10 |
| Digital preservation | 60 | 126,974 | 15.0% | 96.6% | 37 | 9 |
| Consistent hashing | 60 | 21,376 | 1.7% | 86.4% | 9 | 1 |
| cpython | 355 | 33,943 | 1.1% | 85.8% | 8 | 4 |
| bips | 395 | 12,823 | 0.3% | 74.6% | 43 | 1 |
| flaskdocs | 609 | 7,841 | 1.0% | 66.2% | 21 | 6 |

Within these eleven corpora, the lowest CDG ratios occur on large-revision articles
with many exact repeats (Unicode 1.06%, Digital preservation 1.13%), and the highest
occur on the smallest-revision article with few repeats (Content-addressable storage
21.29%). With eleven points, three of one family, this is an exploratory association
and is not used to tune CDG.

## 4. Limits

* Storage accounting only on this family; retrieval ranking, receipts and the
  positional index are not re-measured. R240's held-out repositories cover retrieval
  generalization and are not re-run here.
* The family is still English Wikipedia, so it generalizes across topics but not across
  genre; no legal, regulatory or scientific-manuscript history is added.
* One article contradicts the aggregate direction; the manuscript must not say CDG is
  smaller on every prose article.
* CDG decode on this family is not re-run; its accounting frames come from the same
  `anchor_bench.choose` path verified on the R242 fixture, but that is not a decode test.
