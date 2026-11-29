# R213 — A persistent, searchable archive with exact retrieval

R213 replaces component-cost simulation with one SQLite database per arm. Everything a
reader needs is in the file: compressed source frames, copy/literal scripts or joint
records, signed correction windows, token tapes, the phrase dictionary, the vocabulary,
per-revision lengths, integrity digests and (for indexed arms) postings. The reported size
is `os.stat` after `VACUUM` and close.

## Historical model

The corpora store revisions per document and carry **no timestamps**. A cutoff `c` is
therefore the state in which every document is at revision `min(c, last_seq)`. This is a
version-history cutoff, not wall-clock time. The same definition is used by the archive,
every arm and the independent oracle; it is recorded in each archive's `meta` table.

## Query contract

A query is a list of phrases (ordered adjacent ASCII tokens) and one operator (SINGLE, AND,
OR). Scoring is BM25 with k1 = 1.2, b = 0.75 and idf = ln(1 + (N − df + 0.5)/(df + 0.5))
over the active revisions, where a phrase is one term with tf = occurrences and df = number
of active revisions containing it. Ties break on (doc, seq). Top-k = 10. Every arm must
return bitwise-identical hit lists and score hex strings.

## Arms

| Arm | Stored representation | Query path |
|---|---|---|
| A | best source (frame or copy/literal script), no index | decode active revisions, retokenize |
| B | A + per-query decoded-anchor cache | same, memoised within a query |
| C | A + document term-presence postings | prune docs, decode candidate revisions |
| D | A + row-store term-frequency postings | exact tf for unigrams, verify phrases |
| E | A + complete positional postings | exact phrase counts, no decoding |
| F | A + checkpoint tapes + signed windows (1–8-grams) | chain-count from the tape |
| G | R211 independent: source + separately chosen tape or windows | tape scan / chain count |
| H | R211 joint record (bytes and tokens in one record) | decode record, derive tokens |
| I | R211 selective at chain granularity | mixed |
| FTS5 | A + native FTS5 over normalised text | MATCH candidates, verify |

The FTS5 reference uses `unicode61 tokenchars '_' remove_diacritics 0` over text whose
non-ASCII bytes are mapped to spaces. That makes its token stream equal to
`ascii_word_v1`; the equality is verified for every revision (`fts_token_mismatches = 0`).
**No unicode61 equivalence on unnormalised text is claimed, and the tokenizer is not
SQLite's unicode61.**

## Measured results (first pass, warm OS cache)

AP NewsEdits subset: 120 documents, 685 revisions, 13,180 tokens, 3.26 MB source.
Flask docs: 40 documents, 273 revisions, 3,409 tokens, 1.47 MB source.

| Arm | AP bytes | AP median | AP P95 | AP decoded/query | Flask bytes | Flask median | Flask P95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 1,122,304 | 41,828 µs | 81,364 µs | 913 KB | 323,584 | 16,046 µs | 29,805 µs |
| B | 1,122,304 | 42,972 µs | 47,522 µs | 712 KB | 323,584 | 14,058 µs | 22,714 µs |
| C | 1,708,032 | 5,083 µs | 50,305 µs | 89 KB | 450,560 | 6,336 µs | 22,610 µs |
| D | 4,055,040 | **437 µs** | 46,677 µs | 0 | 1,220,608 | **232 µs** | 13,287 µs |
| E | 19,927,040 | 3,303 µs | **13,090 µs** | 0 | 7,319,552 | 1,228 µs | **5,509 µs** |
| F | 11,943,936 | 237,802 µs | 1,250,585 µs | 0 | 1,994,752 | 32,016 µs | 210,708 µs |
| G | 1,966,080 | 53,014 µs | 99,431 µs | 0 | 708,608 | 15,755 µs | 32,209 µs |
| H | 1,134,592 | 48,527 µs | 67,550 µs | 581 KB | 360,448 | 14,312 µs | 15,880 µs |
| I | 1,826,816 | 52,197 µs | 97,205 µs | 32 KB | 651,264 | 15,858 µs | 28,123 µs |
| FTS5 | 6,438,912 | 2,273 µs | 49,924 µs | 49 KB | 2,494,464 | 2,834 µs | 13,863 µs |

All 20 arm/corpus combinations match the independent oracle exactly (75 query instances
per corpus: 23 frozen queries × 3 cutoffs plus 6 repeats). Build time is 5.6 s (AP) / 1.9 s
(Flask) of shared encoding plus 0.0–6.9 s per arm.

## What the archive actually shows

1. **The R211 joint representation is not smaller than the byte-optimal source.** H stores
   1,134,592 bytes against A's 1,122,304 (+1.1%). R211's −18.9% comparison included a token
   tape that arm E never needed. Once the tape is removed from both sides, joint ≈ source.
   Tape elimination is a saving only relative to a tape-storing baseline.
2. **The independent and selective representations do not buy query speed.** G is 1.97 MB
   and 53 ms; I is 1.83 MB and 52 ms; both are slower than the 1.12 MB source scan because
   scanning a tape costs about what retokenizing costs.
3. **Signed correction windows are the worst structure measured.** F is 11.9 MB and its
   P95 is 1.25 s. Its activation-including-index ratio reaches **71.99×** (AP) and
   **452.48×** (Flask) a revision's own frame. Windows must not be called R151-compatible.
4. **Full positional retrieval costs 17.8× the source archive** (19.9 MB vs 1.12 MB) and is
   *slower at the median* than the row-store TF postings (3.3 ms vs 0.44 ms) because the
   position lists returned by SQL dominate. It wins on P95 (13.1 ms).
5. **A native FTS5 index costs 5.7× the source archive** and lands between C and E.

## Contracts

`source_total_ratio` (dependency + stored source, over the revision's own frame) is ≤ 1.50
for every revision of every arm on both corpora, with **0 violations**; `logical_ratio` is
≤ 1.50 ≤ 2.5 everywhere. `activation_with_index_ratio` is reported separately and exceeds
1.5 for F, G and I — the archive does not claim the R151 total-activation contract for
structures whose index metadata dwarfs a small revision.

## Verification

`experiments/round-213/tests/test_r213.py` (10 tests):

* every arm reconstructs every revision (digest and token count) — 18/18 synthetic;
* every arm matches the independent oracle on every frozen instance;
* source-only arms A/B/H store no vocabulary and no phrase table (R212 defect 4);
* FTS5 token mismatches = 0 (documented normalisation);
* signed index blobs are persisted and decodable;
* database bytes exceed named components (page overhead is real);
* a fresh process with no corpus reopens arm H, reproduces all digests and a ranking;
* a corrupted payload and a truncated database are rejected;
* absent queries return empty lists at every cutoff.

## Limitations

* Cutoffs are version ordinals, not commits or timestamps.
* Latency is process time on a warm OS cache. No page cache was dropped; nothing here is
  physical cold I/O.
* The tokenizer is ASCII only. Unicode handling is byte-preserving but not token-equivalent
  to unicode61.
* Query sets have 75 instances per corpus; quantiles are descriptive, not confidence
  intervals.
* The AP/Flask subsets are small (685 / 273 revisions). Generalization is R216.

## Promotion gates at this point

| Gate | Status |
|---|---|
| 1 exact reconstruction | pass (all arms) |
| 2 ranking parity with independent oracle | pass (all arms, both corpora) |
| 3 collision-safe phrase identity | pass (equality-verified table, forced-collision test) |
| 4 no false negatives | pass (index arms, R214) |
| 5 no target data in the reopened decoder | pass (fresh-process test) |
| 6 all physical storage charged | pass (`os.stat`, page counts, index metadata) |
| 7 reconstruction guarantees stated/enforced | pass (`source_total_ratio`) |
| 8 measured frontier improvement | **not from R211's joint/independent/selective arms**; see R214/R215 |
| 9 survives outside development subset | R216 |
| 10 prior-art contribution identified | R214 prior-art matrix; contribution is the measured accounting, not a new index |
