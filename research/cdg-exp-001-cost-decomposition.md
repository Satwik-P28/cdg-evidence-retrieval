# CDG-EXP-001 — cost decomposition of the accepted query path

Status: **measurement only.** No algorithm is proposed here, no threshold is
changed, and CDG-FB-003 stays as it is. Every number below comes from a run in
this workspace whose script and data are committed next to this report.

Base commit: `000b276847fecc9d7f82fe0c10f170e776eee028`. Branch:
`research/cdg-exp-001-cost-decomposition`.

## 1. What was timed

The timed call is the one the accepted equivalent-baseline arm uses
(`benchmarks/integrated/equiv_arms.CDGEquivArm.count`):

```python
engine.count_phrase(phrase, Scope.active())
```

on a store built with `source_mode="cdc"`, default positional strategy, query
cache off, shared index off — the same configuration that produced the
0.0183125 ms / 567,606 B result. The dispatch inside that call is
`_phrase` → `_select` → `_count_positional` per selected revision
(`_frame` → `_occurrences_from_positions`) → `CountEntry`/`CountResult`.

`find_matches`, `read_evidence` and receipts are **not** on this call. They are
measured separately and reported as off-path, because the named parts
"span reconstruction" and "verification" do not occur in a count query.

## 2. The corpus, and why it is not the bips family

The CDG-FB-003 bips clone is **not present** in this workspace
(`.scratch-pinned/` is absent and the clone was never committed). The owner's
rule for a missing input is to say so and stop rather than substitute, so the
bips workload is **not** re-profiled here and no number below is comparable to
the accepted 0.0183125 ms.

What is measured instead is a separate corpus built from this repository's own
history at the pinned commit `000b2768`. It is committed as data, so it does not
depend on a clone, a network, or a moving branch:

| property | value |
|---|---|
| revisions | 30 (real git blobs, oldest first among the last 8 commits per file) |
| documents | 4 (`README.md`, `docs/research-decisions.md`, `research/rounds/round-156/report.md`, `research/proposals/phase-0.2-dependency-certified-reuse.md`) |
| active documents | 4 (one per document) |
| tokens | 147,834 total; **21,833 active** |
| source bytes | 1,014,385 |
| queries | 61 (12–13 per phrase length 1, 2, 3, 4, 8, plus one absent token) |
| build | `Engine(source_mode="cdc", source_frame_size=4096)`, build 918.6 ms |
| store | 646,398 durable bytes, 480,167 serialized index bytes |

How it was made: `research/cdg-exp-001/make_corpus.py` runs
`git log --format=%H <pin> -- <path>`, takes the last 8 commits per path, reverses
them (oldest first), and stores `git show <commit>:<path>` verbatim. Nothing is
edited, truncated or synthesised. A revision that does not exist at a commit is
skipped, not filled in (that is why two paths contribute 7 revisions, not 8). The
queries use the same generator and seed (`_queries`, seed 20261203) as
`benchmarks/integrated/corpus.py`. The corpus is written to
`research/cdg-exp-001/data/revisions.jsonl.gz` with a deterministic gzip header
(`mtime=0`) and the digest of the uncompressed bytes is checked on load.

The active set here is 21,833 tokens over 4 documents. The frozen bips manifest
records 110,808 tokens over 32 revisions and 4 active documents, but not which
revisions are active, and I did not derive that subset; so no per-token
comparison is made and the reason this path is slower than 18.3 µs is **not
established**. That difference is a property of a different
corpus, not a correction of the accepted result.

## 3. Method

* Timer: `time.perf_counter_ns`, one pair per timed unit.
* Passes: 3 processes × 2 passes, each pass = 5 randomized blocks × 61 queries
  = 305 timed queries. 1,830 timed queries in total per script, per
  configuration.
* Segment timing: the engine's own private methods are called in the same order
  as `count_phrase`, with one clock pair around each. The replayed path builds
  the same `CountEntry`/`CountResult`. `perf_counter_ns` adds
  **2.07–3.46 µs** per query (median 2.98 µs, the instrumented p50 minus the
  public p50), so shares are computed against the **un-instrumented public p50**.
* Exactness precondition: before any clock is read, all 61 queries are checked
  against `cdg.oracle` for counts and byte spans (61/61, 0 failures), the same
  check the CDG-FB-003 harness runs.
* Split verification: the harness re-implements the traversal/counting halves of
  `_occurrences_from_positions` to time them separately. That split is asserted
  equal to `Engine._occurrences_from_positions` for every query × active record
  before timing; any disagreement aborts the run.
* Medians across the 6 passes are the headline; minimum and maximum are shown
  beside them.

## 4. Decomposition of one count query

Public p50 = **23.740 µs** (median of 6 passes). One query touches 4 active
revisions and scans **13 candidate positions on average** (pivot posting list
mean 5.6, max 84), so the search itself is small and per-call Python work
dominates.

| part | what it does | µs / query | share of public p50 | share of instrumented total |
|---|---|---:|---:|---:|
| **setup.phrase** | `tokenize_phrase` + vocabulary-id tuple + guards | **10.358** | **43.48%** | 45.83% |
| **traverse** | `frame.positions.get` per token, presence check, pivot choice | 4.305 | 18.02% | 19.02% |
| **count** | pivot scan with `bisect_left` (the actual intersection) | 3.045 | 12.93% | 13.56% |
| **setup.result** | `CountEntry` per hit, sum, `CountResult`, `Scope.resolved` | 2.081 | 8.77% | 9.23% |
| **setup.scope** | `_select`: active-map walk, record lookup, sort | 1.881 | 7.90% | 8.38% |
| **frame.fetch** | `_frame` cache hit (dict lookup) | 0.861 | 3.56% | 3.80% |
| **decompression** | frame read + `decode_frame` + digest check, on a cache miss | 0.000 | **0.00%** | 0.00% |
| **span reconstruction** | `_span_tuples` byte-span reconstruction | 0.000 | **0.00%** | 0.00% |
| **verification** | receipt issue / `verify_receipt` | 0.000 | **0.00%** | 0.00% |
| *unattributed* | call entry, `_require_open`, `_resolve_generation`, query-cache branch | 1.209 | 5.09% | — |

Segments sum to 22.531 µs = **94.91%** of the public p50. The remaining 1.209 µs
(5.09%) is not assigned to any segment.

Why three parts are exactly zero:

* **Decompression.** `_frame` caches up to 64 decoded frames and the store has
  30, so every timed query is a cache hit. The decode cost is real but paid
  once: **14.27 ms mean per frame** (480 cold fetches over 30 distinct frames;
  read 55.1 µs, decode 14.27 ms), and an independently timed decode of the
  largest frame (40,716 B, 9,838 tokens) took **24.41 ms** with only 25.6 µs of
  that in `sha256`. The rest is `decode_frame`'s per-varint work, including the
  canonical-varint re-encoding check. A cold query is therefore ~600x a warm one.
* **Span reconstruction.** Not in `count_phrase`. Inside `find_matches` (p50
  25.27 µs) it costs **0.86 µs per call**, about 3.4% of that call.
* **Verification.** Not in `count_phrase` without `receipt=True`. With receipts:
  issue p50 **958.8 µs**, `verify_receipt` p50 **1,559.2 µs** per query — three
  orders above the count path.

Split of the largest row, measured in the same pass (`_phrase` inside the path
vs its two components timed alone):

| piece of `setup.phrase` | µs |
|---|---:|
| `tokenizer.tokenize_phrase` (per-character scan, `unicodedata.category`, byte lengths, NFKC + casefold per run) | 8.07–8.73 (5 passes; one pass stalled at 19.76) |
| vocabulary-id tuple (`self._vocab_index.get`) | 0.82–0.88 |
| guards (`isinstance`, empty-token reject, max-phrase-tokens) and generator overhead | 0.78–1.32 |

## 5. Bytes

Frame sections are exact: `frame_byte_split` walks the documented `cdg-index/1`
layout and the sections close to the blob length.

| section | bytes | share of frame bytes | share of durable bytes |
|---|---:|---:|---:|
| postings (token-id deltas, counts, position gaps) | 234,146 | 51.95% | 36.22% |
| spans (start delta, length) | 215,734 | 47.86% | 33.37% |
| header | 270 | 0.06% | 0.04% |
| trailing digest | 576 | 0.13% | 0.09% |
| **all frames** | **450,726** | 100% | 69.73% |

Durable store, 646,398 B: frames 450,726 (69.73%), STS-compressed sources pack
153,256 (23.71%), vocabulary snapshots 29,483 (4.56%), manifest 12,933 (2.00%).

Per-part byte attribution. This is *which stored bytes the part needs*, not bytes
read per query — after warm-up a count query reads **0 bytes from disk** because
all frames are in the frame cache:

| part | bytes it needs | share of frame bytes | share of durable bytes |
|---|---|---:|---:|
| per-query setup | none per query; vocabulary + manifest are read once at open (10.67 ms reopen) | 0% | 0% (6.56% at open) |
| decompression | the whole frame (the digest covers all of it) | 100% | 69.73% |
| index traversal | postings section | 51.95% | 36.22% |
| phrase counting | postings section (the *same* bytes — the gap stream must be decoded to intersect) | 51.95% | 36.22% |
| span reconstruction | spans section | 47.86% | 33.37% |
| verification | none on the count path | 0% | 0% |

Traversal and counting share the postings section, so their byte shares are not
additive: the exclusive partition is postings 51.95% / spans 47.86% / header +
digest 0.19%. **57.08% of durable bytes (spans plus the sources pack) are never
read by a count query.**

## 6. Noise actually observed

| quantity | min | median | max | max/min |
|---|---:|---:|---:|---:|
| public p50, per pass (6 passes) | 23.22 µs | 23.74 µs | 24.60 µs | 1.059x |
| public p50, per process (3 processes) | 23.36 µs | 24.09 µs | 24.11 µs | 1.032x |
| public p50, per block (30 blocks) | 22.52 µs | 23.15 µs | 27.39 µs | 1.216x |
| block totals (61 queries) | 1.450 ms | 1.500 ms | 3.731 ms | 2.574x |
| `setup.phrase` share | 42.60% | 43.48% | 44.53% | 1.045x |
| `traverse` share | 17.32% | 18.02% | 18.73% | 1.081x |
| `count` share | 12.07% | 12.93% | 13.07% | 1.083x |
| `setup.result` share | 8.58% | 8.77% | 9.02% | 1.051x |
| `setup.scope` share | 7.65% | 7.90% | 8.17% | 1.068x |
| `frame.fetch` share | 3.47% | 3.56% | 4.08% | 1.176x |

Two things are worth naming. The first block of a pass is often the slowest
(27.39 µs p50 against 22.52 µs best), and one block total was 2.6x the median
because of a scheduling stall. In one pass the standalone `tokenize_phrase`
mean was 19.76 µs against 8.5 µs typical — a ~0.7 ms stall across 305 calls. In
an earlier pass of the same harness one such stall moved the tokenization share
from 43% to **78%**. That is why every headline share is a median across 6
passes and not a mean, and why the min/max column above is part of the result.

The floors here are the medians; the honest uncertainty on a share is roughly
±1 point for the four largest parts and ±0.3 points for `frame.fetch`.

## 7. Headroom ranking (time)

Ceiling = the fraction of total cost the part could remove if it went to zero.

| rank | part | cost µs | ceiling (share of public p50) | can it go to zero without changing the answer? |
|---:|---|---:|---:|---|
| 1 | **setup.phrase** (phrase → token ids) | 10.358 | **43.48%** | yes, if the caller supplies token ids or a token-identical faster tokenizer exists |
| 2 | traverse (posting lookup + pivot choice) | 4.305 | 18.02% | no — the verdict needs the posting lists; only the constant factor can shrink |
| 3 | count (intersection) | 3.045 | 12.93% | no — it is the answer; only the constant factor can shrink |
| 4 | setup.result | 2.081 | 8.77% | partly — result objects are contract, allocation is not |
| 5 | setup.scope | 1.881 | 7.90% | partly — scope resolution is contract, re-sorting 4 records is not |
| 6 | frame.fetch | 0.861 | 3.56% | no — the frame must be reached |
| — | span reconstruction | 0.86 µs per `find_matches` call | 0% of the count path | not on this path |
| — | decompression | 14.27 ms cold, 0 warm | 0% warm | not in the timed steady state |
| — | verification | 958.8 / 1,559.2 µs | 0% unless requested | not on this path |

Byte-side headroom, if the same question is asked about bytes: the largest
removable fraction is the **spans section, 33.37% of durable bytes** (47.86% of
frame bytes), because a count query never reads it. It cannot reduce count
latency; it can only reduce size, and only if span service is moved elsewhere.

## 8. The largest item, and what a competitor must beat

The single largest part is **query tokenization: 10.358 µs of 23.740 µs
(43.48%)**. Its ceiling is the whole part.

Measured floor for that ceiling, from the same runs: tokenization is not free
even when the run scan is done by C-level string operations. In the same passes,
`tokenize_phrase` alone costs 8.07–8.73 µs; guards add 0.78–1.32 µs; vocabulary
ids add 0.82–0.88 µs.

What a competing mechanism must beat, stated as numbers:

* token identity: it must produce the **same token ids** — 30/30 revisions and
  61/61 queries, no exceptions;
* cost: below **8.5 µs** standalone (below 10.36 µs for the whole part);
* for a 1.25x gain *on this path* (p50 ≤ 18.992 µs) it must save at least
  **4.75 µs** of the 10.36 µs part.

Strongest comparator I can support with a real implementation I ran here:
a **token-identical translate+split tokenizer** — `str.translate` mapping every
non-word code point to a space (word categories are the tokenizer's own), then
`str.split()`, then the same NFKC + casefold identity rule. It was verified
token-for-token against `cdg.tokenizer` on all 30 revisions and all 61 queries,
**0 mismatches**, before its clock was used.

| tokenizer (same token ids) | µs / query | p50 µs |
|---|---:|---:|
| `cdg.tokenizer.tokenize_phrase` (current, per-character Python loop) | 8.48 (8.07–8.73 in 5 of 6 passes) | 7.31–7.64 |
| translate + split comparator | **4.32** | 4.08–4.23 |
| vocabulary-id tuple (both) | 0.87 / 0.68 | — |

The comparator saves 5.35 µs, which is more than the 4.75 µs the 1.25x bar needs:
p50 23.740 → 18.387 µs, **1.29x**, CDG against itself on this corpus.

Strongest practical production reference: **native FTS5's `unicode61`
tokenizer**, which tokenizes the query inside its C query parser. It is a real
implementation available here (`tests/integrated/phrasecount2.c` over the pinned
SQLite amalgamation) and its whole query was already measured in the accepted
record at **0.0208 ms** against CDG's **0.0183 ms** on the bips family. That
number is fixed history: it is not re-run or reinterpreted here, it does not
separate FTS5's tokenizer from its lookup, and it is on a different corpus than
this one, so it cannot be used to predict this corpus. What it does say is that
a C tokenizer inside a query parser is not automatically enough to open a gap:
FTS5 already does that and was still 1.14x slower end-to-end on bips. A
mechanism that wants the 43.48% must therefore beat 8.5 µs **and** leave the
other 13.382 µs (56.37% of the p50) unchanged, which the measured rows above
split into 12.173 µs of other segments plus 1.209 µs unattributed.

No new algorithm is proposed on the strength of this. The measurement says where
the time is; it does not say a faster tokenizer is the right thing to build.

## 9. What I could not measure, and why

1. **The bips family.** The clone is absent from the workspace and was never
   committed. Re-acquiring it would need network access and a new pin, so the
   accepted workload is not re-profiled and nothing here is compared to it.
2. **Native FTS5 on this corpus.** No built `phrasecount2.so` exists in the
   workspace and building it needs the pinned SQLite amalgamation. Not built:
   the accepted comparison is fixed history and the scope says not to re-run it.
3. **True cold file pages.** I have no privilege to drop the page cache. The
   "cold" figure is a cold *frame cache* (a Python dict), not cold disk pages,
   and it lives under `/tmp` on this VM, so no disk-latency claim is made.
4. **Per-query bytes read from disk.** After warm-up the count path issues no
   reads (all 30 frames are cached, capacity 64). I did not trace syscalls, so
   the byte column is "bytes the part needs", not measured I/O.
5. **Attribution inside a segment.** Allocations, dict resizing and GC pauses are
   not separated from the part that triggers them. Two passes contained a
   ~0.5–0.7 ms stall; the medians above absorb it, the mechanism is unknown.
6. **Compiled, vectorised or threaded alternatives.** Not run. No compiler or
   numeric stack was used, and the CPU budget left no room; the comparator above
   is pure Python so the comparison stays like-for-like.
7. **The compact/shared-index path.** Not measured. The accepted arm is
   positional; mixing configurations would produce a decomposition of a path
   that was not the one measured.
8. **CPU frequency and affinity.** Not pinned, no governor control, so absolute
   microseconds carry the ~6% process-to-process spread reported in §6.

## 10. Reproduction

```bash
python3 -m venv .venv-exp001
.venv-exp001/bin/pip install zstandard==0.25.0   # compressed source store

python3 research/cdg-exp-001/make_corpus.py      # committed corpus, digest-checked
.venv-exp001/bin/python research/cdg-exp-001/profile_cost.py --out research/cdg-exp-001/results/profile-1.json
.venv-exp001/bin/python research/cdg-exp-001/profile_cost.py --out research/cdg-exp-001/results/profile-2.json
.venv-exp001/bin/python research/cdg-exp-001/profile_cost.py --out research/cdg-exp-001/results/profile-3.json
.venv-exp001/bin/python research/cdg-exp-001/summarize.py \
    research/cdg-exp-001/results/profile-1.json \
    research/cdg-exp-001/results/profile-2.json \
    research/cdg-exp-001/results/profile-3.json
```

Each profile process runs 2 passes × 5 blocks × 61 queries and takes about 35 s
of CPU (≈7 minutes of CPU for the three processes used above). Raw outputs
`results/profile-*.json` are authoritative; `results/summary.json` holds the
medians and spreads quoted here.

## 11. Scope statement

No product code changed. The only file outside this experiment that changed is
`.gitignore`, which gained the local virtual environment. The CDG discovery
campaign stays closed; CDG-FB-003 is not reopened, retested or reinterpreted; no
threshold, evidence file or holdout population was touched.
