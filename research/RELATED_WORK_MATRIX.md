# Related work matrix

What each line of prior work does, what it does **not** do, and whether this repository
reproduced it. A row with "not reproduced" is context, not evidence of superiority. Resource
numbers are given only where they were measured here; published numbers are never restated as
our own measurements.

Legend for the "reproduced here" column:

* **component** — the upstream implementation (or its pinned scoring SQL) was executed on our data.
* **size-only** — only published layout/format sizes were compared, not executed.
* **not reproduced** — cited, not run.

## Feature matrix

| line of work | historical ranking | exact source bytes | bounded dependency depth | worst-case reconstruction bound | provenance receipts | transactional append | positionally exact | reproduced here |
|---|---|---|---|---|---|---|---|---|
| Berberich et al. 2007, *A Time Machine for Text Search* | yes (temporal inverted index) | no (documents assumed retrievable) | no | no | no | no | yes | not reproduced |
| Staudinger et al., **TimIR** (2024–) | yes (sparse historical rankings) | no (delegates to source store) | no | no | result-list hashes | no | engine-dependent | **component** (R140: pinned DAO scoring SQL on MonetDB 11.55.7 + Lucene 8.4.1, 576/576 ordered names matched) |
| He & Suel 2012, *Optimizing Positional Index Structures for Versioned Collections* | yes (versioned positions) | no | no | no | no | no | yes | not reproduced; R124–R127 are our own versioned-position ablations |
| WikECD 0.1.1 (revision-history storage) | no | yes (partition reconstruction) | anchor selection | no | no | no | no | **component** (R135: published default and large-budget settings run on our corpora) |
| Git `pack-objects` (delta chains) | no | yes | `--depth` (not a byte bound) | no | no (SHA-1 identity only) | no (pack rewrite) | no | **component** (R134, R142, **R206** on two unseen histories) |
| xdelta3 3.0.11 / VCDIFF | no | yes | chain per file | no | no | no | no | **component, source-only screen** (R131; not re-run in R206) |
| Zstandard level 6 (independent frames) | no | yes | none (depth 0) | 1× | no | no | no | **component** (every round; the baseline source codec) |
| Conventional bounded delta chains `prev1/prev2/prev4/prev8/anchor4/anchor8` | no | yes | fixed depth 1–8 | no | no | no | no | **component** (R129–R132, same archive and receipts) |
| Content-quotient / repetitive-collection indexes | no (static collections) | no | no | no | no | no | yes (phrase) | **component** (R150/R151/R152 quotient on AP/CLARK; R206 on two new corpora) |
| Dataset versioning (Bhattacherjee et al.; Guo et al.) | no | yes (storage/recreation trade-off) | optimisation models | no | no | no | no | not reproduced |
| This work (bounded archive + active index + receipts) | yes (active-snapshot BM25 over exact positions) | yes (byte-exact, verified) | 1, with per-request byte bounds | **yes, 2.5× decoded / 1.5× activated** | yes (v1/v2, digest-chained) | yes (WAL, process-death tested) | yes (native FTS5 positions) | — |

Reading the matrix: the combination in the last row is the contribution. Each individual column
is occupied by earlier work. Nothing in this table supports a claim that the system is faster,
smaller, or more accurate than TimIR, WikECD, or Git as complete systems — only that it offers a
different and measured point in this space.

## Resource comparison (measured here)

Two schema families are never mixed inside one comparison.

### Matched R132 schema, R206, two unseen histories

| arm | djangodocs complete B | flaskdocs complete B | max decode | mean decode |
|---|---:|---:|---:|---:|
| independent snapshots | 12,746,752 | 6,045,696 | 1.0000 | 1.0000 |
| bounded anchor (CDG) | 7,344,128 | 3,776,512 | 2.1076 / 2.3223 | 1.8739 / 1.8589 |
| git pack depth 1 | 6,624,082 | 3,184,306 | 2.8127 / 4.9020 | 1.9897 / 2.0728 |
| git pack depth 8 | 6,380,199 | 2,758,620 | 11.3548 / 10.8220 | 3.5257 / 4.2972 |
| git pack depth 50 | 6,375,930 | 2,750,129 | 25.5357 / 23.2800 | 5.5099 / 6.2842 |

Git pack rows are finalized read-only packs with a shared index schema and the same retrieval
contract; they are not append- or crash-equivalent, and Git is allowed offline cross-document
delta selection. Entry headers are charged in activation accounting.

### Integrated R151 schema, R206

| arm | djangodocs B | flaskdocs B | append median µs | FTS index B | payload B |
|---|---:|---:|---:|---:|---:|
| snapshot / revision | 11,779,776 | 5,070,188 | 2,606 / 1,711 | 5,361,664 / 2,199,552 | 5,963,424 / 2,506,060 |
| marginal / revision | 6,834,858 | 3,383,025 | 2,647 / 2,029 | 5,361,664 / 2,199,552 | 1,018,506 / 818,897 |
| marginal / quotient | 6,900,394 | 3,460,849 | 2,366 / 1,999 | 5,341,184 / 2,191,360 | 1,018,506 / 818,897 |

### Pinned versions and licences

| artefact | version / identity | licence | used how |
|---|---|---|---|
| SQLite | 3.45.1 (Python 3.12.3 build) | public domain | all archives |
| Zstandard | `zstandard` 0.25.0 (libzstd), level 6 default | BSD-3-Clause / GPLv2 dual | all source frames |
| Git | 2.43.0 | GPL-2.0 | pack control |
| `django/django` docs at `c896b3e5…` | 621 revisions, 159 documents | BSD-3-Clause | R206 corpus; blobs not redistributed |
| `pallets/flask` docs at `49943b5a…` | 609 revisions, 38 documents | BSD-3-Clause | R206 corpus; blobs not redistributed |
| AP NewsEdits | as released, 12,841 documents | research release, see upstream | R136–R142, R179–R183 |
| CLARK-News | 1,161 released source texts | upstream release | R141, R179–R181 |
| TimIR scoring SQL | upstream, SHA-256 fingerprint in R140 results | upstream | component reproduction only |
| WikECD | 0.1.1 | see upstream | R135 only; not re-run |
| xdelta3 | 3.0.11 | GPL-2.0 | R131 source-only screen; not re-run |

## Feature-matching notes a reviewer should check

1. **Git** has no position structure and no snapshot statistics; the pack rows here are matched
   only because the shared index and receipt contract is charged on both sides.
2. **WikECD** reconstructs text from partition data with no retrieval contract; R135 compares
   archive bytes with the same index charged on both sides and states the source-only nature of
   its byte proxy.
3. **TimIR** is a complete historical retrieval service; R140 reproduced its scoring component,
   not its deployment, and no size or latency parity is claimed.
4. **xdelta3 / VCDIFF** were screened as encoders over our own revisions (R131); they do not
   provide ranking, receipts, or transactionality.
5. **Quotient indexes** were designed for static highly repetitive collections; this work uses
   them online with active-multiplicity accounting, and R206 shows they *cost* bytes on
   documentation histories, which is reported rather than hidden.
