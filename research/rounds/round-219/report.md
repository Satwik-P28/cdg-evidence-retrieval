# R219 — benchmark correction and the temporal positional archive

Two things were wrong with the evidence R215–R218 rested on, and both change conclusions:

1. **Timing was whole-query only**, so "lookup" and "verification" costs were never
   separated, and a decoding cost could hide inside a verification cost.
2. **Caches were not equal.** The source control in R217 was timed with a 4,096-entry
   cross-query cache while the index arms were timed with per-query caches, so the source
   scan received a large, unearned advantage (N27).

R219A fixes the harness. R219B builds the positional archive the fixed harness can judge.

## R219A — the corrected benchmark

### Stages

`bench.py` times ten stages per instance: snapshot, query parse, index lookup, decompression,
candidate filter, source verification, statistics, BM25, top-k and total. The oracle used
for scoring lives outside the timed region: accuracy is decided before the clock starts and
by a separate object.

Stage medians (µs) on AP, 696 instances, 4 MiB byte-budgeted cache:

| arm | snapshot | parse | lookup | decompress | verify | stats | score | top-k |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| source_cold | 205 | 8 | 5,777 | 0 | 36,533 | 69 | 14 | 17 |
| source_lru | 220 | 9 | 11,915 | 0 | 40,928 | 122 | 17 | 17 |
| tf_compact | 195 | 7 | 78 | 0 | 380 | 81 | 11 | 12 |
| pos_compact | 195 | 7 | 0 | 0 | 0 | 238 | 10 | 11 |
| pos-J8 | 206 | 9 | 426 | 1,442 | 0 | 184 | 21 | 13 |
| pos-A | 180 | 7 | 76 | 1,460 | 0 | 88 | 7 | 9 |
| pos-E8 | 275 | 12 | 9,702 | 120,674 | 0 | 126 | 24 | 14 |

The tail is now attributable. `tf_compact`'s 51 ms P95 is source verification (380 µs at the
median, tens of milliseconds on common phrases); E8's cost is decompression; the source
scan's cost is verification and lookup together.

### Equal byte budgets

`cache.py` charges every decoded object with an explicit model (source tokens, postings,
position lists, revision vectors, event state, statistics), evicts LRU, and records peak
charge, hit rate and misses. Budgets are enforced, not nominal.

AP, 696 instances, one pass, one process per arm:

| arm | index bytes | 0 cache median / P95 | 4 MiB median / P95 | unlimited median / P95 | RSS (4 MiB) |
|---|---:|---:|---:|---:|---:|
| source_cold | 0 | 42,752 / 80,602 | 42,495 / 78,863 | 41,770 / 77,049 | 32.5 |
| source_lru | 0 | 47,152 / 92,383 | 52,780 / 101,787 | **3,722 / 4,351** | 36.2 |
| tf_compact | 962,560 | 1,375 / 47,644 | 807 / 51,325 | 788 / 47,480 | 37.5 |
| pos_compact | 1,560,576 | 2,569 / 13,788 | **566 / 3,851** | 484 / 3,379 | 45.0 |
| pos-A | 1,839,104 | 8,485 / 43,567 | 2,013 / 22,852 | 374 / 1,329 | 44.4 |
| pos-J8 | 1,773,568 | 8,494 / 43,576 | 3,602 / 27,551 | 692 / 4,681 | 43.9 |
| pos-J4 | 1,835,008 | 9,556 / 44,540 | 2,631 / 22,668 | 568 / 3,099 | 44.5 |
| pos-E8 | 1,056,768 | 217,713 / 799,741 | 131,288 / 771,241 | 873 / 318,488 | 41.8 |
| temporal-events | 405,504 | 107,773 / 350,828 | 16,838 / 80,978 | 10,331 / 31,007 | 47.4 |
| pos-I (query-directed) | 1,114,112 | — | 1,115 / 51,627 | — | — |

Three findings the old harness could not see:

* **A 4 MiB cache is too small for the AP source**, so the cached source control is *worse*
  than the uncached one (52.8 ms against 42.5 ms). Its charge model is honest — 200k tokens
  at 48 bytes of object overhead is 9.6 MB — and the cache thrashes. The source only wins
  at unlimited memory, where it reaches 3.7 ms / 4.4 ms with 44.1 MiB RSS.
* **The R214 compact positional control is the arm to beat**, not arm A. It is 1.13× better
  on P95 than the best source control at an equal 4 MiB budget, and 39% above source in
  bytes. Arm A of R213 (full independent position lists) is 6× worse on P95 at that budget.
* **The shared-transform archive (E) is storage-only.** It is the smallest archive measured
  in this programme and cannot answer a query at a bounded cache: 120 ms of the 131 ms
  median is decompression.

### FTS5 as an active-snapshot control

Native FTS5 with an external-content table over the active snapshot, unigram workload, 33
instances per cutoff:

| cutoff | all-history | on-demand snapshot | prebuilt snapshot |
|---|---:|---:|---:|
| 0 | 179 µs | 116 µs (build 61.7 ms, 978,944 B) | 103 µs |
| 4 | 182 µs | 97 µs (54.7 ms, 73,728 B) | 107 µs |
| 7 | 186 µs | 116 µs | 104 µs |

Top-10 agreement with the oracle is 1.0 on this workload. That is an agreement rate on 33
instances, not ranking parity: FTS5's BM25, tokenizer and tie-breaking differ from ours, and
the brief forbids claiming parity. FTS5 is 30–100× faster than any positional arm at
unigram retrieval because it is a native inverted index; it has no historical snapshot and
cannot answer phrase counts at a cutoff, which is the problem this programme is about.

### Committed append

`append.py` appends 29 revisions to a 6-document archive, each committed before the next:

| metric | value |
|---|---:|
| appends | 29 |
| position mismatches vs oracle | 0 / 29 |
| total median / P95 / max | 5,101 / 15,641 / 29,068 µs |
| serialise | 2,795 µs |
| commit | 1,019 µs |
| SQLite write | 664 µs |
| rows rewritten (median) | 345 |
| worst compaction | 20,431 µs |

The row count is the finding: a per-term chain rewrites ~345 rows per appended revision,
because the last chain blob of every affected term must be replaced.

## R219B — the positional archive

### Encodings

All arms store exact sorted position lists; a phrase count is an offset intersection, so a
complete arm needs no source verification at all.

| arm | representation |
|---|---|
| A | independent `(term, doc, seq)` position lists, one compressed blob per term |
| B | deduplicated: identical lists stored once, revisions reference the list |
| C | interval lists (`start, length`) inside the per-term blob |
| D | signed deltas of positions per revision, one blob per term |
| F | constant-offset shift runs: store the offset between consecutive revisions |
| G | per-revision checkpoints of the whole vector plus signed added/removed positions |
| H | adaptive per term: the smaller of D and G, tagged |
| E | **shared document-level transformation**: one alignment per document, additions and per-term exceptions, document-level checkpoints (k = 2, 4, 8) |
| I | blocked: fixed blocks of revisions, decoded only when a candidate lies inside |
| J | per-term checkpointed chain: full list at every k-th revision, signed deltas between |

E and J exist as a pair on purpose. E is what the brief asks for — transform the document
once and express every term's positions relative to it — and J is the control that the
brief's "per-term deltas with checkpoints" describes. Document-level checkpoints force a
unigram query to decode an entire document state; J decodes one term. The comparison
isolates that cost.

### Storage (AP, source 1,122,304 B, `os.stat` after `VACUUM`)

| arm | index bytes | premium over source | positions stored |
|---|---:|---:|---:|
| E8 | **1,056,768** | −5.8% | 563,935 |
| I | 1,114,112 | −0.7% | 563,935 |
| E4 | 1,200,128 | +6.9% | 563,935 |
| E2 | 1,437,696 | +28.1% | 563,935 |
| C | 1,564,672 | +39.4% | 563,935 |
| D | 1,605,632 | +43.1% | 563,935 |
| G | 1,605,632 | +43.1% | 563,935 |
| J8 | 1,773,568 | +58.0% | 563,935 |
| J4 | 1,835,008 | +63.5% | 563,935 |
| J2 | 1,835,008 | +63.5% | 563,935 |
| A | 1,839,104 | +63.9% | 563,935 |
| B | 1,900,544 | +69.3% | 563,935 |
| F | 2,478,080 | +120.8% | 563,935 |
| H | 5,095,424 | +354.0% | 563,935 |

Reference controls: R214 `pos_compact` 1,560,576 (+39.0%) and `tf_compact` 962,560
(+? — TF only, no positions).

E8 against the previous best complete archive: 2,179,072 vs 2,682,880 (**−18.8%**), and
against arm A 2,961,408 (**−26.4%**). E8 against the compact control's index alone is
−32.3%.

Why E wins: AP revisions are mostly local edits, so one alignment per document expresses an
insertion as a single shift applied to every downstream term, and an unchanged region costs
nothing per term. E also stores fewer bytes per position than a per-term chain because the
document checkpoint is shared. J's checkpoint stride barely helps (J2 1,835,008 vs J8
1,773,568) because per-term full lists are large; the chain is dominated by the lists, not
the deltas.

H is the cautionary arm: choosing the smaller *blob* per term (as R218's adaptive arm did)
gives 5.1 MB, worse than either ingredient, because row count grows when a term switches
representation. This repeats N28 one layer down and is recorded as N34.

### Correctness

`tests/test_r219.py` — 25 tests, all passing:

* reconstruction of every arm against the oracle for adversarial corpora (empty revisions,
  reversion, insertion before the first occurrence, repeated tokens, overlapping matches);
* exact overlapping counts (`"a a a"` for `"a a"` is 2, not 1);
* tie determinism in ranking;
* collision-safety of document and term ids;
* cache invalidation after append;
* shared-transform round-trip and exception bookkeeping;
* no-future-information: an archive built from a prefix is byte-identical in its answers to
  the full archive restricted to that prefix.

Every arm in the sweep reports `parity_mismatches: 0` and `false_negatives: 0` against the
frozen oracle on AP.

## Verdict

The storage target is met with room to spare (T1). The latency target is not met (T3), and
the arm that meets T1 is the one furthest from T3, which is the useful result of the round:
**temporal positional sharing compresses the archive and concentrates the cost in
decompression**, and the concentration is large enough that the design is not queryable at a
bounded memory budget. Nothing is promoted to the paper from R219B; the harness correction
and the negative results are promoted.
