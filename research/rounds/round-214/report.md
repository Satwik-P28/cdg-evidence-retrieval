# R214 — Minimal sufficient indexing

R214 asks how little must be stored so that a candidate can be *rejected* without
reconstructing its source. All structures are conservative: a phrase is ruled out only when
the stored summary proves it absent, so a summary can never create a false negative. When a
summary cannot decide, the candidate is verified against the source. Every mechanism is
therefore exactly equivalent to the oracle, and that equivalence is checked on every query
(`false_negatives = 0` in every run).

The base archive is R213 arm A (source-only, 1,122,304 bytes on AP, 323,584 on Flask).
Index bytes are a separate SQLite file; `complete` is source + index.

## Mechanism 1 — hierarchical rejection summaries

Exact sparse sets at revision and fragment level, plus a Bloom alternative.

| Structure | AP index | premium | AP median | AP P95 | Flask index | premium | Flask median |
|---|---:|---:|---:|---:|---:|---:|---:|
| revision presence postings (`presence_rev`) | 909,312 | +81.0% | 2,134 µs | 43.7 ms | 270,336 | +83.5% | 5,223 µs |
| fragment presence + head/tail (`presence_frag`) | 1,974,272 | +175.9% | 7,932 µs | 60.7 ms | 684,032 | +211.4% | 7,392 µs |
| per-revision Bloom, 8 bits/term (`bloom_rev`) | 622,592 | +55.5% | 8,404 µs | 46.3 ms | 204,800 | +63.3% | 6,008 µs |

Findings:

* **Exact sparse sets beat the Bloom filter on both axes.** The Bloom filter is smaller per
  revision, but testing it requires visiting every active revision, while exact postings
  prune the candidate set directly. At this scale the probabilistic structure pays for its
  smaller bytes with a full scan.
* **Finer granularity is not automatically better.** Fragment postings store roughly twice
  the entries of revision postings and are ~3.7× slower, because the final verification is
  still per revision.
* Query-directed phrase verification with fragment heads/tails (mechanism 4) was measured
  on every fragment containing all of a phrase's terms:

  | Corpus | fragments | positive decided | negative decided | undecided | decided share |
  |---|---:|---:|---:|---:|---:|
  | AP | 30,728 | 10,346 | 3 | 20,379 | 33.7% |
  | Flask | 5,245 | 2,265 | 0 | 2,980 | 43.2% |

  Prefix/suffix tokens almost never *refute* a fragment (3 and 0 cases): a phrase absent
  from both edges may still sit in the interior, and interior counts cannot prove
  adjacency. **Heads/tails plus interior counts are not a sufficient exact verifier.** They
  are usable only as a positive shortcut, which is why `presence_frag` is not on any
  frontier.

## Mechanism 2 — anchor-relative membership

Exact signed membership changes against the previous revision, with the full set stored at
each checkpoint.

| | AP | Flask |
|---|---:|---:|
| index bytes | 540,672 | 163,840 |
| premium over source | +48.2% | +50.6% |
| median | 2,367 µs | 4,423 µs |
| P95 | 45.0 ms | 14.2 ms |
| false negatives | 0 | 0 |

This is the **smallest pruning structure measured** — 41% smaller than revision presence
postings at similar latency. Ordinary Bloom filters cannot support exact deletion; exact
signed deltas can, and they are cheaper here than storing a per-revision filter.

## Mechanism 3 — compositional boundary states

`experiments/round-214/composition.py`. Fragment tokens are reused; only a token that
crosses a fragment boundary is repaired. The implementation handles empty fragments,
separator-only fragments, repeated fragments, and one token crossing many boundaries.
Associativity is tested over 200 random groupings, and 300 random fragmentations are checked
against retokenizing the concatenation.

Measured on every revision of both corpora with arbitrary 1024-byte fragment cuts:

| Corpus | fragments | stored tokens | composed tokens | reused | boundary repaired | reuse share |
|---|---:|---:|---:|---:|---:|---:|
| AP | 3,495 | 565,693 | 563,935 | 562,180 | 3,513 | **99.38%** |
| Flask | 1,573 | 210,977 | 210,264 | 209,559 | 1,418 | **99.33%** |

Only 0.6–0.7% of tokens need repair even when 55–63% of joins cut a token. This is the
strongest positive result of R214, and it is a *reconstruction* saving, not a query saving:
it removes almost all retokenization from a compositional decoder without changing storage.

Caveat: R211's 9–10% figure described copy boundaries produced by the matcher, not
arbitrary byte cuts. Both numbers are correct for their own fragmentation.

## Mechanism 5 — selective acceleration and the budget floor

A rare-term presence index admits terms by ascending document frequency until a byte
ceiling is reached; a phrase containing any unindexed term falls back to the source scan.
This is query-independent selection (document frequency), not workload training.

| Budget | AP index | AP complete | AP median | AP P95 | Flask complete | Flask median | Flask P95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| +5% | 278,528 | 1,400,832 | 40.8 ms | 46.5 ms | 417,792 | 12.9 ms | 14.5 ms |
| +10% | 421,888 | 1,544,192 | 38.1 ms | 55.6 ms | 454,656 | 13.6 ms | 14.7 ms |
| +20% | 626,688 | 1,748,992 | 39.1 ms | 45.3 ms | 507,904 | 12.7 ms | 14.7 ms |
| +40% | 815,104 | 1,937,408 | 36.2 ms | 40.8 ms | 561,152 | 12.4 ms | 13.3 ms |

The +5% index already cuts AP P95 from 81.4 ms to 46.5 ms, but the median barely moves:
rare-term pruning helps rare and absent phrases, and common unigrams still fall back to the
full scan. There is a **budget floor**: no useful term-frequency structure fits in 40% of
the source archive (the smallest hybrid TF index is +81%). Reporting a 5–40% sweep as if it
were populated by TF structures would be false; the TF coverage sweep is reported separately
in R215, where its smallest point is +81%.

## Mechanism 4 (query-directed windows) and mechanism 5 (signed corrections)

R213 arm F already measured 1–8-gram signed windows as a query index: 11.9 MB, 237.8 ms
median, 1.25 s P95 on AP, with activation-including-index up to 72× a frame. R214 does not
rescue it: the cost is parsing windows for every chain step on every query, and pruning
with them is not cheaper than scanning the source. See NEGATIVE_RESULTS N19.

## Prior art and the actual contribution

| Area | Established work | Relation here |
|---|---|---|
| compressed document retrieval | posting-list compression, block/wavelet layouts | `tf_compact` is a compressed posting list; no new compression is claimed |
| relative Lempel-Ziv self-indexing | Kreft & Navarro (2013); LZ-based self-indexes | source frames + anchors are in this family; the archive adds exact accounting, not a new index |
| grammar-compressed indexes | Claude & Navarro (2010) | not implemented; cited as an alternative we did not evaluate |
| versioned/temporal indexes | temporal postings, validity intervals, versioned stores | `anchor_delta` is a versioned membership summary; the measurement is the contribution |
| succinct and probabilistic filters | Bloom (1970); Broder & Mitzenmacher (2005); counting filters | Bloom and exact-set variants are compared directly; exact signed deltas win here |
| compressed pattern matching | LZ-based pattern matching | phrase verification here is candidate filtering plus exact source verification |
| adaptive/partial indexing | selective indexing, query-derived indexes | rare-term budget policy is a simple partial index; workload-trained policies were not run |

**Contribution:** (i) an accounting-correct persistent archive in which every structure is
charged at its physical size and every arm is oracle-exact; (ii) the measured finding that
exact sparse membership, not Bloom filters or fragment summaries, is the efficient
rejection structure at this scale; (iii) compositional token reuse at arbitrary byte
fragments with 99.3% token reuse and tested associativity. None of these is a new data
structure; the value is in the measurement and the correction of earlier claims.

## Checks

```
PYTHONPATH=experiments/round-214 /tmp/v/bin/python -m pytest -q experiments/round-214/tests
# 20 passed (composition: edge cases, 300 random fragmentations, associativity)
```

All mechanism runs report `parity = true`, `false_negatives = 0` on both corpora.
