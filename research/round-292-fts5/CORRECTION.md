# Correction: the FTS5 baseline of R291 (R292)

Status: **correction published; original artifact preserved**. This supersedes
`research/round-290/raw/r291-fts5-control.json` for every claim about FTS5
agreement. The original file is untouched; the corrected measurements are
`research/round-292/raw/r292-fts-tz.json` and
`research/round-292/raw/r292-fts-cpython.json`, produced by
`experiments/round-292/baseline292.py`.

## 1. The defect

`experiments/round-290/fts5_control.py` inserted the reference document *after*
the revisions and then mapped every returned row into version space:

```python
texts = [(..., k) for k in range(V)] + [(reference_text, -1)]   # contentful
rows  = con.execute("SELECT version FROM fts WHERE fts MATCH ?")
got   = {int(r[0]) for r in rows}                               # {-1, ...}

# contentless: rowid 1..V are versions, rowid V+1 is the reference
got   = {int(r[0]) - 1 for r in rows if int(r[0]) - 1 >= 0}      # {V, ...}
```

The contentless arm therefore reported the reference row as **version `V`** (an
id that does not exist), and the contentful arm kept **version `-1`** in the
result set. Every reference-positive query was a version-set disagreement even
though the tokenizer was faithful. The stored artifacts show exactly the
predicted signature: two agreements per phrase length, which are the two
reference-absent queries generated for that length, and nothing else.

This is a harness defect, not a tokenizer-semantics result. The R291 prose that
attributed disagreement to `unicode61 tokenchars '_'` versus the project
tokenizer was therefore unsupported on those cells.

## 2. The correction

`experiments/round-292/baseline292.py` rebuilds the control with

* **explicit row ids**: revision `i` is rowid `i + 1`, the reference is rowid
  `V + 1`; the requested version domain is exactly `1..V`;
* **one domain for every arm**: any returned row outside `{1..V+1}` is an error,
  never folded silently; the contentful arm's `version` label is verified against
  the row id;
* **exact count vectors instead of presence sets**: the contentful arm reads
  per-document instance counts through FTS5's own instance matcher
  (`highlight()`), and two independent oracles give exact per-version counts
  (`common292.Oracle`, bisected positions; `common292.NativePositions`, a SQLite
  positional self-join);
* **phrase lengths 1, 2, 3, 4, 8, 16** on the frozen CPython and timezone
  histories, with frequency-bucketed real windows, a self-overlapping phrase, a
  repeated token, absent phrases and phrases that occur only in child revisions;
* **a token-id control**: the same documents re-encoded as fixed-width base-36
  token codes, with its dictionary and query translation charged.

## 3. Corrected results

Six frozen histories, 63 revisions each, 628 queries.

| history | queries | presence exact | exact count vectors | reference found | R291 mapping replayed |
|---|---|---|---|---|---|
| tz africa | 109 | 109/109 | 109/109 | 109/109 | 29/109 |
| tz europe | 124 | 124/124 | 124/124 | 124/124 | 29/124 |
| cpython datamodel | 103 | 103/103 | 103/103 | 103/103 | 29/103 |
| cpython expressions | 102 | 102/102 | 101/102 | 101/102 | 29/102 |
| cpython lexical_analysis | 91 | 91/91 | 91/91 | 91/91 | 29/91 |
| cpython simple_stmts | 99 | 99/99 | 94/99 | 94/99 | 29/99 |
| **total** | **628** | **628/628** | **622/628** | **622/628** | **29/628** |

The tokenizer control is faithful: for every history,
`tokens_split_or_dropped == 0` over the full distinct vocabulary
(2,264–9,862 tokens per history). `unicode61 tokenchars '_'` over
already-tokenized text preserves every project token exactly, so token-id
encoding is **not** needed for correctness on these histories.

## 4. The remaining six disagreements are a `highlight()` limitation, not a mapping defect

All six failures are periodic self-overlapping phrases. Example
(`cpython simple_stmts`, m=8):

```
phrase: single augmented assignment single augmented assignment single augmented
instance starts: 1440, 1443, 1446, 1449, 1452, 1455, 1458, 1461, 1464, 1467
exact count: 10      highlight markers: 1
```

FTS5 `highlight()` marks *token ranges*, so instances three tokens apart merge
into one marked region. Presence stays exact (628/628); instance counts derived
from markers are exact except where instances overlap. Pinned by
`test_highlight_merges_overlapping_instances`.

Consequence for the baseline: the contentful FTS5 index is a valid **exact
presence** control and a valid **exact count** control only for non-overlapping
instances. Exact counts for arbitrary phrases come from the positional table (or
the archive).

## 5. Sizes (bytes, after `optimize`, same 63 revisions + reference)

| history | contentless FTS5 | contentful FTS5 | token-id FTS5 + dict | positional gap postings | source (qcodec) |
|---|---|---|---|---|---|
| tz africa | 2,756,608 | 6,963,200 | 4,759,552 + 11,785 | 510,095 | 1,450,427 |
| tz europe | 7,802,880 | 18,972,672 | 11,120,640 + 24,968 | 1,158,972 | 4,008,636 |
| datamodel | 4,558,848 | 13,381,632 | 7,188,480 + 11,236 | 591,301 | 2,881,089 |
| expressions | 2,560,000 | 7,544,832 | 4,837,376 + 8,777 | 394,188 | 1,608,961 |
| lexical_analysis | 692,224 | 2,985,984 | 2,338,816 + 7,396 | 267,757 | 900,061 |
| simple_stmts | 655,360 | 3,022,848 | 786,432 + 5,776 | 244,689 | 788,958 |

Compressed gap postings are 4–10× smaller than the contentless FTS5 index and,
unlike it, answer exact counts and positions.

## 6. Unresolved control: token-id encoding

The token-id arm agrees at `m = 1` only (23/23 per history) and disagrees for
every multi-token phrase (0/N). Since direct pretokenized text is already
faithful, this control is **not** used for any measurement, and the cause is not
diagnosed. Recorded as an open defect rather than explained away.

## 7. What is *not* claimed

* No claim that FTS5 phrase semantics differ from the project tokenizer on these
  histories. The evidence says the opposite.
* No claim that the R291 *sizes* were wrong: they did not depend on the mapping.
* No claim that the contentful index gives exact counts in general; see §4.
