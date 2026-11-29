# R218 — Temporal run-length term-frequency postings

## Encodings

| arm | representation | absence semantics |
|---|---|---|
| A independent | one `(doc, seq, tf)` record per revision | absence is a missing record |
| B runs | maximal `(doc, start, length, tf)` runs per term | `docs(doc,last_seq)` bounds the range; an uncovered revision inside it has tf 0 |
| C events | per-document change log, replayed from revision 0 | replay state; unknown before seq 0 |
| D checkpoints | full vector every 4 revisions plus signed added/changed/removed deltas | same, with a bounded replay |
| E adaptive | per-document choice of C or D by encoded size, storing **only** the chosen encoding | as chosen |
| F shared | exact token content stored once; revisions map to a content hash | hash table; a revision absent from the map does not exist |

All six are built in one ascending `(doc, seq)` pass, so appending revision *k* reads only
revisions ≤ *k*. `causal_prefix_check` rebuilds from the first 9 revisions and compares every
snapshot with the full build: **0 differences for all six arms**.

## Storage (finalized databases, `os.stat`)

| arm | AP index | AP complete | premium | Flask index | Flask complete | premium |
|---|---:|---:|---:|---:|---:|---:|
| independent | 925,696 | 2,048,000 | +82.5% | 290,816 | 614,400 | +89.9% |
| runs | 745,472 | 1,867,776 | +66.4% | 217,088 | 540,672 | +67.1% |
| events | 405,504 | 1,527,808 | +36.1% | 122,880 | 446,464 | +38.0% |
| checkpoints | 462,848 | 1,585,152 | +41.2% | 151,552 | 475,136 | +46.8% |
| adaptive | 425,984 | 1,548,288 | +38.0% | 143,360 | 466,944 | +44.3% |
| shared | 507,904 | 1,630,208 | +45.3% | 225,280 | 548,864 | +69.6% |

Against independent postings: runs **−19.5%**, events **−56.2%**, checkpoints **−50.0%**,
adaptive **−54.0%**, shared **−45.1%** (AP). Flask: −25.3%, −57.7%, −47.9%, −50.7%, −22.5%.

This is target C: temporal sharing reduces the posting representation beyond ordinary
independent posting compression, on identical data and with identical query results.

## Why: the redundancy is mostly repeated content

| | AP | Flask |
|---|---:|---:|
| revisions | 685 | 273 |
| independent postings | 241,437 | 73,798 |
| runs | 80,657 | 14,913 |
| runs per posting | 0.334 | 0.202 |
| mean run length | 2.99 | 4.95 |
| max run length | 8 | 8 |
| change events | 407 | 249 |
| distinct contents | 379 | 252 |

Only 407 of 685 AP revisions change content at all, and 379 distinct contents cover them;
that is why the event log is smaller than the run encoding. A run covers ~3 postings on AP
and ~5 on Flask because documents have few revisions (5.7 and 6.8 on average).

## Query cost (696 instances, same contract)

| arm | AP median | AP P95 | Flask median | Flask P95 |
|---|---:|---:|---:|---:|
| independent | 515 µs | 40,884 µs | 515 µs | 14,575 µs |
| runs | 887 µs | 42,383 µs | 661 µs | 14,595 µs |
| events | 603 µs | 40,935 µs | 503 µs | 13,187 µs |
| checkpoints | 596 µs | 40,727 µs | 485 µs | 12,877 µs |
| adaptive | 565 µs | 39,937 µs | 507 µs | 13,209 µs |
| shared | 594 µs | 41,205 µs | 498 µs | 13,061 µs |

All parity-exact with zero false negatives. The median is excellent — 565 µs for the
adaptive arm at +38% storage, against 996 µs at +86% for compact TF — but **P95 is set
entirely by phrase verification**, and it is identical (~40 ms AP) to every other TF-only
structure. Per family (adaptive, AP): absent 29 µs, unigram 68 µs, AND 122 µs, OR 115 µs,
rare phrase 574 µs, long phrase 728 µs, **common phrase 37,630 µs**. The tail is common
phrases that match many candidates and each candidate is verified against the source.

Append cost, median per revision: 567 µs (events) to 769 µs (independent), measured
causally during the single build pass.

## Correctness

`experiments/round-218/tests/test_r218.py`, 27 tests:

* every revision's tf vector equals an independent brute-force count, for all six arms —
  including per-term lookup for the postings and run arms;
* an absent term inside the written range is 0, and a revision past `last_seq` raises
  rather than returning 0 (the "absence vs missing information" requirement);
* every run is maximal and non-overlapping (no two adjacent runs share a tf);
* shared content collapses reversions (`unique_content < revisions`);
* the checkpoint arm and the event arm agree on every revision;
* adaptive records a per-document mode and matches the brute-force vector;
* causal prefix equality for all six encodings over 9 revisions;
* empty, punctuation-only and repeated-content revisions are handled;
* `tf_map` equals a brute-force overlapping-`sum(1 for i if tokens[i:i+n]==phrase)` count for
  unigrams, bigrams and a repeated-token phrase.

## What this does and does not show

* **Shows:** a large, exact reduction in posting storage with no latency loss at the median
  and no change in ranking. The event log is the smallest tf structure measured so far.
* **Does not show:** any improvement in the phrase-verification tail, any reduction in
  source decoding for multi-token phrases (the same source verification runs), or an
  improvement over the cached source scan's P95 (5.4 ms AP), which remains unbeaten.
* **Adaptive is not optimal.** Its per-document choice is made on blob bytes, and it ends
  up 5% larger than the global event-log arm because one event blob is one SQLite row while
  the checkpoint encoding is up to four rows per document (N28). The choice must be made on
  physical bytes.
* **Design limit:** event replay is O(changes since revision 0) per document per query.
  Checkpoints bound it; at 4-revision intervals they cost 6% more bytes than the unbounded
  log and replay at most 3 deltas. On a corpus with hundreds of revisions per document the
  event arm would degrade and checkpoints would win — this is untested here.

## Prior art

Temporal and versioned inverted files store postings with validity intervals; differential
and delta-encoded indexes over version chains are standard in version control and
time-travel databases; run-length encoding of posting lists and of time series is textbook;
content-addressed deduplication is standard in backup systems. The contribution here is
**not** a new encoding but an exact, accounting-correct comparison of these encodings under
one historical BM25 contract, with causal append verified and phrase verification measured
separately from lookup. No claim of novelty beyond that is made.

## Checks

```
PYTHONPATH=experiments/round-218:experiments/round-213:experiments/round-212 \
  python -m pytest -q experiments/round-218/tests   # 27 passed
```
