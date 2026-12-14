# CDG-SCALE-001 — independent review rv174-scale

**Role: independent review.** This file adds no measurement. It changes no product
code, no earlier record, and no file of PR #174. `REPORT.md`, `PROTOCOL.md` and
the three result files are untouched. Nothing here is an acceptance.

## 0. What I reviewed

| item | value |
|---|---|
| pull request | `Satwik-P28/cdg-evidence-retrieval#174`, draft |
| head sha, read from the GitHub API (`GET /pulls/174`) | `91a4c5e981c7da934f4d4c96c1e93845023271b9` |
| head branch | `research/cdg-scale-001` |
| base | `e86bc90a993eb8a4045a681d705e4eaf28483f30` (`main`) |
| size | 7 files, +1,627 / −0, draft = true |
| review branch | `review/rv174-scale`, created from the head sha above |

Every statement below was read at `91a4c5e981c7da934f4d4c96c1e93845023271b9`.
I did not use an earlier read of any file.

## 1. Binding: sha256 recomputed at that head

| file | sha256 (recomputed at the head) | git blob at `91a4c5e` |
|---|---|---|
| `research/cdg-scale-001/REPORT.md` | `c980baabdec206c9af273e0e343ef1d123f04b6da61024a93b5a4719103d1078` | `fd8f9b07f93768f360b775835387436c3afb2c4b` |
| `research/cdg-scale-001/results/scale-100.json` | `4033754a1c62022872e727f04e028c6288848567b8959d4d20d58d56ca8e93c2` | `ce391357c621398c22eb9b97ecea698e4564584e` |
| `research/cdg-scale-001/results/scale-1000.json` | `c5ba75de7f46e0ef2ced0896d0848f4391578b71a947e0cb2a2de87bb41ce6fa` | `daea8f5a0961acd2752d90fb2292ebb679f1349e` |
| `research/cdg-scale-001/results/scale-10000.json` | `e26d4f61275093d0c1a483f7187f9fa3a9be8f4eab003b9c02adbe0efbf74d41` | `2b2bf5c282c16f93135bd81b4639aa9fd33c20d4` |
| `research/cdg-scale-001/PROTOCOL.md` | `9a28bbc4499f876599d572190b82d66809fdcdde736b9f465608a7f1a03eca5c` | `8dfedce4d195c871860c0e0c5567363e146aa165` |
| `research/cdg-scale-001/corpus.py` | `447bc6fc9e367562c2e88b8416039b1f33fc8f75e8d9fed9e34089213d0aa915` | `259a3b6c63d237d43d45ea06a574de9d69118471` |
| `research/cdg-scale-001/run.py` | `35327ebec617ed067e9dee6e8e997a18c66829b89f100f45651ecee82c926b6b` | `d65872b0ed01cd1d3bbcca72c01d1cf3c35efcd1` |

The GitHub contents API at `?ref=91a4c5e…` returns the same three blob shas for
the result files, so the checked-out tree is the PR head.

I also reproduced two sizes. With CPython 3.12 and `zstandard==0.25.0`,
`run.py --frames 100` and `--frames 1000` reproduced every deterministic field
exactly:

| field | 100 frames | 1,000 frames |
|---|---|---|
| frame bytes | 274,387 | 2,731,014 |
| side-car bytes | 55,464 | 552,572 |
| durable bytes | 522,941 | 5,087,809 |
| equivalence cells with a hit | 211 | 183 |
| evictions | 0 | 180 |
| timing pool cells | 262 | 375 |

So those two files come from this code, at this commit, from this generator.
I did not re-run 10,000 frames (§10).

## 2. Protocol first

* `PROTOCOL.md` at `74500da` has the same blob as at `91a4c5e`
  (`8dfedce4…`). The protocol did not change after the freeze.
* Commit times: freeze `2026-12-14T06:11:13Z`, result `2026-12-14T06:19:10Z`.
  The freeze commit precedes the result commit. This is the only proof that the
  protocol came first: the result JSON has no timestamp (N6).
* Sizes 100 / 1,000 / 10,000 ✓. 60 cold and 60 warm frame pairs ✓. 5 cold-query
  pairs ✓. 488 equivalence cells = 61 × 8 ✓. 4,000 bootstrap resamples, seed
  `20261214` ✓. B=32 ✓. 16 MiB budget ✓.
* I recomputed clauses S1–S5 from the JSON against the frozen thresholds. All
  three sizes pass all five, as the report says. No clause was re-thresholded:
  S3 still needs median < 1, CI upper < 1 and ≥ 55/60 wins; S5 still gates on the
  median only.
* Deviations found:
  1. The timing pool. `PROTOCOL.md:133` says the cells are a "seeded shuffle of
     (query, active frame) cells whose first token occurs in that frame".
     `run.py:291–304` uses at most 16 active frames (`POOL_CELLS = 16`) and
     requires the whole phrase to match, not the first token. This is a
     pre-registered code choice, not a post-hoc change (`run.py` was committed at
     the freeze), but the protocol text does not say it (B4, N9).
  2. The protocol's corpus-size rationale is wrong (B5).
* No clause was added, removed or re-thresholded.

## 3. Numbers

I recomputed every figure in §1, §3, §4, §5 and §6 of the report from the three
JSON files. **Every figure matches at the precision printed.** Summary:

| figure | report | recomputed |
|---|---|---|
| cold-frame median ratio (100 / 1k / 10k) | 0.1484 / 0.1803 / 0.1549 | same |
| cold-frame 95% CI upper | 0.1745 / 0.1866 / 0.1830 | same |
| cold-frame wins | 60 / 60 / 59 of 60 | same |
| warm-frame median ratio | 1.988 / 2.483 / 2.322 | same |
| cold-query median ratio | 0.1784 / 0.1781 / 0.1671 | same |
| side-car / frame bytes | 20.21% / 20.23% / 20.21% | same |
| frame bytes | 274,387 / 2,731,014 / 27,312,509 | same |
| durable bytes | 522,941 / 5,087,809 / 50,778,170 | same |
| store with side-cars | 578,405 / 5,640,381 / 56,297,334 | same |
| publication | 392 / 3,589 / 35,808 ms | same |
| publication ms per frame | 3.92 / 3.59 / 3.58 | same |
| cells equal, cells with a hit | 488 / 211, 488 / 183, 488 / 191 | same |
| token sequences equal | 61 / 61 at each size | same |
| fallbacks in the workload | 0 / 0 / 0 | same |
| pre-publication fallbacks | 10 / 100 / 1,000 | same |
| accounted peak | 105,516 / 125,852 / 982,976 B | same |
| share of budget | 0.63% / 0.75% / 5.86% | same |
| evictions | 0 / 180 / 4,680 | same |
| `VmHWM` | 32.4 / 57.0 / 255.4 MB | same |
| wall clock | 2.2 / 26.9 / 296.3 s | same |

No figure in the report is missing from the JSON. Two values are arithmetic on
JSON fields and are correct: "share of budget" (peak ÷ budget) and "µs per active
frame" (mean ÷ active frames), see N8.

Two numbers are in the JSON and not in the report: `queries_with_zero_total`
(8 / 5 / 5) and `timing_cells.pool_cells_with_hits` (262 / 375 / 394). See N1 and
B4.

One arithmetic nit: `REPORT.md:56` says "flat to within 0.02 percentage points".
The exact spread is 0.026 pp (N7).

## 4. Unseen corpora

* `corpus.py` opens no file. It imports only `random`, builds a 2,000-word
  vocabulary from 30 syllables, and returns sources from a seeded PRNG. It has no
  data path to the survey corpus.
* The survey corpus used at `e86bc90` is
  `research/cdg-cold-001/data/revisions.jsonl.gz`, sha256 `5e23806b…db7a2`:
  30 revisions of four real files from this repository's history. `corpus.py`
  does not read it, and `run.py` does not read it.
* The frame class differs a lot: survey active sources 19,657–67,033 B (mean
  37,436 B) with 22,791 B frames; this corpus sources 3,650–3,653 B with
  2.73–2.74 KB frames (B5).
* The only overlaps are the seed `20261214` (the CDG-COLD-001 timing seed) and the
  count 61 queries. The query mix differs (survey 13 / 12 / 12 by length plus 24
  other; here 41 / 12 / 8) and the data differ, so this is not a copy, subset or
  rebrand (N10).
* The three corpora are **nested**. I checked that `build(100)` is the first 100
  revisions of `build(1000)`, and `build(1000)` the first 1,000 of
  `build(10000)`; the 61 queries are identical at all three sizes. This makes
  frame count the only changed variable, which is the point of the test. It also
  means the three sizes are one corpus family, not three independent corpora
  (B3).

## 5. Honesty of the limits

Each limit is stated, and none is used as a win:

| limit | where it is stated | used as a win? |
|---|---|---|
| 20.2% is a small-frame (2.7 KB) number, not the survey corpus cost (9.4% at 22.8 KB) | `REPORT.md:61–65`, `:163–165` | no, but the summary at `:21` quotes it bare (N11) |
| cold-query time is not flat (2.17 s default vs 0.36 s flag at 10,000; the 6× ratio is the result) | `REPORT.md:98–100`, `:166–168` | no |
| the warm path still loses, 2.0–2.5× | `REPORT.md:79–88`, `:169–170` | no |
| one machine, one generator, B=32 only | `REPORT.md:28–30`, `:171–173`, `:216–222` | no |

The one place where the report claims a win that the data do not give is the
memory sentence at `:159` (B2). The cap attribution at `:126–129` is also wrong
(B1).

## 6. Logging limits and small samples

* **Cold-query row: 5 pairs** (`REPORT.md:92–100`, `:219`). It is marked
  descriptive and is not a gate. I checked the five sampled queries
  (`kalavix`, `dazu`, `kami`, `lopel kami`, `kani`): all have hits at every size
  (counts at 10,000 frames: 71, 252, 21,638, 65, 8,219). So the row is not padding
  with empty queries.
* **Publication: one call per size** (`REPORT.md:50–54`). "Linear" rests on three
  single points with no interval (N12).
* **Cold-frame row: 60 pairs, but from at most 10 / 16 / 16 active frames**
  (`run.py:42,291–304`). The pairs repeat queries and frames, so the percentile
  bootstrap treats correlated pairs as independent (B4).
* **Equivalence:** 8 of 10 / 100 / 1,000 active frames (80% / 8% / 0.8%), and
  43% / 38% / 39% of cells have a hit (N2). The 61/61 token-sequence clause
  cannot fail (N3).
* **Markers:** the report uses LOCAL and PUBLISHED only (`REPORT.md:10–13`). No
  result is marked REVIEWED or ACCEPTED, and nothing is called accepted. ✓
* **Claims beyond the measurement:** B1, B2, B3, and the "does not decay" wording
  at `:148`.

## 7. Blockers

All five are text changes to `REPORT.md`. None needs a new run, a new threshold,
or a product change.

**B1 — `REPORT.md:126–129`: wrong attribution of the evictions.**
The text says "What bound the caches was their entry caps: 64 parsed indexes and
4,096 decoded posting lists, so evictions rose to 4,680". The JSON shows
`posting_lists_cached` = 1,000 at 10,000 frames, below the 4,096 cap, and the peak
was 5.86% of the byte budget. So only the 64-entry parsed-index cap can have
bound, and the 4,680 evictions come from that cache. The report's own table
(`:124`) contradicts the sentence.
*Fix:* name the 64-entry index cap as the binding limit; say the 4,096 posting
cap and the 16 MiB budget were not reached.

**B2 — `REPORT.md:159`: "The flag's memory does not grow with the store; it grows
to its entry caps."**
The design cannot separate the two. Active scope is fixed at N/10, so the store
and the active scope grew together by 100×. Accounted memory grew 9.3× and the
posting-list cache grew from 10 to 1,000 entries (cap 4,096), so it did not grow
to that cap either.
*Fix:* say memory grew with the active scope, which grew with the store by
construction; the byte budget was never the limit; the experiment cannot separate
store size from scope size.

**B3 — `REPORT.md:146`, also `:15–16` and `:148`: "What this supports beyond one
corpus".**
The three corpora are nested prefixes of one generated corpus with one query set
(§4 above). The report may say "beyond one frame count", not "beyond one corpus".
`:148` "does not decay with frame count" rests on three nested points.
*Fix:* retitle the block "What this supports beyond one frame count"; say the
three sizes share one generator, one vocabulary, one query set and nested
documents; drop "does not decay" or add that three nested points cannot establish
a trend.

**B4 — `REPORT.md:44`, and the cold-frame row at `:69–77`: the sample structure is
not stated.**
The 60 "pairs" are 60 (query, frame) cells drawn from a pool of at most 16 active
frames (`run.py:42`, `:291–304`), and the 61 queries repeat across those frames.
The 95% interval (`run.py:66–78`) resamples the 60 pairs as if independent. They
are not. The interval is therefore narrower than a frame-level interval would be.
The decision does not change (the upper bound is 0.183 against a threshold of 1),
but the report must not present the interval as if it had 60 independent samples.
*Fix:* state the pool size and the cell count (262 / 375 / 394), say the interval
is a pair-level bootstrap over repeated frames and queries, and say a
frame-level interval could be wider.

**B5 — `REPORT.md` (no correction of `PROTOCOL.md:37–40` and `:90–92`): the size
premise is wrong.**
`PROTOCOL.md:37–40` says a 600-word revision is "about 4,100 source bytes", "about
the merged record's 4,096-byte source frame", "so the variable this experiment
changes is the number of frames". `PROTOCOL.md:90–92` uses that to predict a
0.4 GiB store with "about 9% of side-cars". Both statements misread
`source_frame_size=4096`, which is a store parameter and not a source length. The
merged record's four active sources were 19,657–67,033 B (mean 37,436 B) and its
frames 22,791 B. Here the sources are 3,650–3,653 B and the frames 2.73–2.74 KB,
so the actual build was 48.8 MB, not 0.4 GiB, and the share is 20.2%, not 9%.
The experiment therefore changes the frame **size class** by about 8× as well as
the frame count. `REPORT.md:61–65` already tells the reader not to generalise the
20.2%, but it never says the protocol's size model was wrong.
*Fix:* add a short paragraph in `REPORT.md` §2 or §3 that states this, with the
merged record's real source sizes. `PROTOCOL.md` is frozen; if the owner wants a
record-side note, add a dated amendment ("the protocol is frozen; this addendum
records a correction") and do not rewrite a clause. This is the reason the frozen
fit statement, though generous enough, was computed on the wrong model.

## 8. Non-blocking notes

**N1 — `PROTOCOL.md:45` and `REPORT.md` (missing number): "so every query has
matches" is false over the active scope.** The JSON records
`queries_with_zero_total` = 8 / 5 / 5. The five zero-total queries at 1,000 and
10,000 frames are `kasa katalgran`, `mital kaka kasa`, `tental talbes kasa`,
`zudra katen kaka`, `lotis kadra milo`; at 100 frames there are three more. The
queries come from revision `rev00` of document 1, and only `rev09` is active, so
a phrase can be absent from the active scope. No gate is affected (the five
sampled cold-query queries all have hits). Report the number and soften the
premise.

**N2 — `REPORT.md:108–112` and `:220`: state the coverage fractions.** The
equivalence sample is 8 of 10 / 100 / 1,000 active frames (80% / 8% / 0.8%), and
211 / 183 / 191 of 488 cells (43% / 38% / 39%) have a hit. So 57–62% of the cells
are 0 == 0 comparisons. `:220` says "8 active revisions per size … not every
revision" but gives no fraction.

**N3 — `REPORT.md:16` and `:110–112`: 61/61 token sequences cannot fail.** Both
engines tokenize with the same tokenizer and vocabulary
(`cdg/engine.py:1429–1432`), on the same store. The check proves the input is the
same, not that the two readers agree. Keep it, but call it an input-identity
check.

**N4 — `run.py:392` vs `PROTOCOL.md:159`: side-car bytes come from the manifest,
not from the files.** `run.py` sums `entry["bytes"]` from `_frame_indexes`; it
never `stat`s a `.pbi` file. `PROTOCOL.md:159` says "Counted from the files and
from the manifest entries". The number is right (`sidecar_bytes` equals
`publication.bytes` at every size), but the method sentence is not.

**N5 — `run.py:245`: the S2 counter is reset on the measured engine.** The engine
is fresh, so it starts at 0 (`cdg/engine.py:323`). The reset is redundant.
`PROTOCOL.md` §6 allows a reset, but an assertion that the counter is 0 is
stronger than a reset that could later hide a construction-time fallback.

**N6 — the result JSON has no run record.** There is no UTC timestamp, no run id,
no command line, and no code sha. So "one run per size, ascending, no re-run"
(`REPORT.md:46`) cannot be checked from the artefacts. I reproduced two sizes
exactly, which is strong evidence but not a run record. Add `generated_at`, the
command line and the commit sha to the JSON schema for future records.

**N7 — `REPORT.md:56`: "flat to within 0.02 percentage points".** The exact spread
is 0.026 pp. Say 0.03.

**N8 — `REPORT.md:98–99`: "2,168 µs per active frame".** That is the mean divided
by 1,000 active frames. The per-frame cost also rises with the scope (default
1,806 → 1,994 → 2,168 µs; flag 304 → 341 → 358 µs), so total time is slightly
superlinear. "Grow" is correct; say the per-frame figure is derived.

**N9 — `PROTOCOL.md:133` vs `run.py:291–299`: the timing cell rule.** The
protocol says "first token occurs in that frame"; the code requires the whole
phrase to match and caps the frames at 16. Record the rule the code used.

**N10 — seed reuse (`corpus.py:20`, `run.py:36`, `PROTOCOL.md:118`).**
`20261214` is also the CDG-COLD-001 timing seed, and both records use 61 queries. The corpora are different, but a reader may read the
repeated seed and the repeated query count as shared provenance. One sentence
would stop that.

**N11 — `REPORT.md:21`: the §1 summary quotes 20.2% with no qualifier.** The
caveat is at `:61–65` and `:163–165`. Add "small-frame" to the summary clause so
the number cannot be quoted out of context.

**N12 — publication is a single measurement per size.** `REPORT.md:50–54` gives one
call per size and calls it linear. Say it is one call, with no interval.

## 9. Verdict

**ACCEPT WITH CHANGES.**

The numbers are sound: every printed figure recomputes from the JSON, and two of
the three result files reproduce exactly from the code at the head. The protocol
predates the run and was not rewritten; no clause was re-thresholded; the corpora
are new and are not the survey corpus. The limits are stated and are not sold as
wins.

Five text changes are required before this record can be accepted (B1–B5). All are
in `REPORT.md`. None needs a new run, a new threshold, or a product change.

## 10. What I could not check

* I did not re-run the 10,000-frame size. It takes about 296 s of build and
  publishing; I checked that file only by recomputing its own fields. I
  reproduced 100 and 1,000 frames exactly.
* I cannot confirm the run history: one run per size, in ascending order, with no
  discarded run. The JSON has no timestamp and no log, and `/tmp/scale-<N>.log`
  is not in the PR (no size hit the wall-clock cap, so the protocol did not
  require a log).
* I cannot confirm the machine (`264wwljp70`, 2 vCPU, 3 GiB). I have no access to
  it. The JSON records it; I did not see it.
* I cannot check the timing values themselves on this VM. A different machine
  would give different latencies. For the timing rows I checked only that the
  report matches the files, and that the files are internally consistent.
* I did not assess whether 10,000 frames is a meaningful scale for the intended
  workload. The report is careful to call it a tested size, not a ceiling.
* I did not check the `cdg/` partial-read code beyond the paths these scripts
  call. The flag path is real: `_count_positional` calls `_partial_postings` and
  increments the fallback counter when it returns `None` (`cdg/engine.py:1480–1494`),
  so zero fallbacks with 488 equal cells is evidence about the partial path and
  not about the full path under a different name.

## 11. What I need from the owner

1. Fix B1–B5 in `REPORT.md`. Text only.
2. Add the numbers that are recorded but not reported: `queries_with_zero_total`,
   the timing pool size and cell count, and the equivalence coverage fractions.
3. Add the run record to the JSON schema for future records (N6).
4. Do not merge before these land. This review is not an acceptance, and the
   record is still "measured, not accepted".

## 12. Follow-up at `a00c213`: text-only correction

### 12.1 Head, binding and scope

The PR head read from the GitHub API is
`a00c213420fecf199e234b9b7e608d6b0a71a585` (branch `research/cdg-scale-001`,
base `e86bc90`, draft, 3 commits, 7 files, +1,742 / −0). It is a fast-forward of
`91a4c5e` with one child commit. No amend and no rebase are visible in the graph.

| check | result |
|---|---|
| diff `91a4c5e..a00c213` | one file: `REPORT.md`, +150 / −35 |
| `REPORT.md` blob | `45eddb0c0f416d3591be640576da046a90c953e8` |
| `REPORT.md` bytes | 20,356 |
| `REPORT.md` sha256 | `c8f05df208defed5a2bcd24e77b1dc93e0167165e4664d1ade6972da9510c771` |
| `PROTOCOL.md` sha256 | `9a28bbc4…eca5c`, same as §1 |
| `scale-100.json` sha256 | `4033754a…8e93c2`, same as §1 |
| `scale-1000.json` sha256 | `c5ba75de…1ce6fa`, same as §1 |
| `scale-10000.json` sha256 | `e26d4f61…74d41`, same as §1 |
| `corpus.py`, `run.py` sha256 | `447bc6fc…`, `35327ebe…`, same as §1 |

So the change is text-only in `REPORT.md`. No result file, script, product file,
frozen protocol clause or earlier record moved.

I compared every number in the old text with the new text. The only number that
disappears is `0.02`, which is the N7 fix. Every other number from `91a4c5e` is
still present. I checked every added number against the JSON or the corpus:
19,657 / 67,033 / 37,436 B and 3,650–3,653 B (manifest and JSON), 262 / 375 / 394
cells, 8 / 5 / 5 zero-total queries, 80% / 8% / 0.8%, 43% / 38% / 39%, 0.026 pp
and 0.03 pp, 1,806 / 1,994 / 2,168 µs and 304 / 341 / 358 µs (means ÷ active
frames), 48.8 MB (48,778,152 B), 1,000 of 4,096 (JSON), 4,680 and 180 evictions
(JSON). All of them are right.

### 12.2 The five blockers

| item | status | the sentence that settles it |
|---|---|---|
| B1 eviction attribution | **CLOSED** | `REPORT.md:185`: "What bound the cache was the 64-entry parsed-index cap, and nothing else." `:189`: "all 4,680 evictions at that size come from the parsed-index cache"; and the same for 1,000 frames, 64 of 64 indexes and 100 of 4,096 posting lists. |
| B2 memory against store size | **CLOSED** | `REPORT.md:226`: "Accounted memory grew with the active scope, 10 → 100 → 1,000 frames, which grew with the store by construction … This design cannot separate store size from scope size". The old "grows to its entry caps" claim is gone. |
| B3 "beyond one corpus" | **CLOSED** | `REPORT.md:18`: "On three nested generated corpora"; `:208`: "What this supports beyond one frame count"; `:213`: "these are three nested points, not three independent corpora"; `:217–218`: "Three nested points cannot establish a trend". |
| B4 sample structure | **CLOSED** | `REPORT.md:62–67`: pool of at most 16 active frames, 262 / 375 / 394 cells, 60 drawn; `:120–124`: "pair-level bootstrap over repeated frames and queries … the cells are not independent samples, and the interval is narrower than a frame-level interval would be". |
| B5 size premise | **CLOSED** | `REPORT.md:96`: "The size premise in the frozen protocol is wrong, and this is the correction", with the merged sources at 19,657–67,033 B (mean 37,436 B), these at 3,650–3,653 B, the 48.8 MB build and "changes the frame size class by about 8× as well as the frame count". |

One detail on B1: the JSON has one combined counter (`memory.evictions`), not a
split. "All 4,680 evictions … come from the parsed-index cache" is an inference
from the 64-of-64 index cache, the 1,000-of-4,096 posting cache and the 5.86%
peak. The inference is sound, and I checked it against `cdg/engine.py:1651–1668`
and `:1697–1710`: posting evictions need the 4,096-entry cap or the byte budget,
and neither was reached. The sentence could say "by the caps and the peak" to
show it is an inference. Not blocking.

### 12.3 The notes

| note | status |
|---|---|
| N1 zero-total queries and the false "every query has matches" | fixed, `REPORT.md:48–50` |
| N2 coverage fractions and 0 == 0 share | fixed, `:165–167` and `:292–294` |
| N3 61/61 as an input-identity check | fixed, `:21` and `:168` |
| N4 side-car bytes summed from the manifest | fixed, `:85–88`, with a caveat in R2 below |
| N5 redundant S2 reset | recorded, `:301–303` (acceptable) |
| N6 no run record in the JSON | recorded, `:295–299` (acceptable) |
| N7 0.026 pp | fixed, `:79` |
| N8 derived per-active-frame cost and its ramp | fixed, `:147–150` |
| N9 the timing rule `run.py` used | fixed, `:62–67` |
| N10 seed reuse | fixed, `:50–53` |
| N11 "small-frame" in the summary | fixed, `:26–27` |
| N12 one publication call, no interval | fixed, `:79–82` and `:304` |

N5 and N6 are recorded, not fixed, as I allowed. Neither leaves a wrong claim
standing. S2's evidence is unchanged: the engine is fresh, so the counter is 0
before the redundant reset, and no fallback was counted. "One run per size" is
now marked as uncheckable from the artefacts, which is the truthful state.

### 12.4 New contradictions introduced by this revision

**R1 — `REPORT.md:184`: "Accounted memory grew 9.3× while the corpus grew 100×".**
This is the comparison B2 removed from §6. Memory follows the active scope, and
the active scope also grew 100×, so the sentence invites exactly the reading §6
forbids. The arithmetic is right; the frame is wrong. Suggest "while the active
scope grew 100×". Not blocking.

**R2 — `REPORT.md:85–88`: "the totals equal `publication.bytes` at every size,
because publication wrote exactly those files."**
The equality is definitional, not a check. `publish_sidecars` returns
`sum(entry["bytes"] …)` over the same manifest field the report sums
(`cdg/engine.py:1591`), so the two numbers are the same sum. They do not show that
the `.pbi` files on disk are that size; only a `stat` would. Say "both are the
same manifest sum". Not blocking.

**R3 — `REPORT.md:295–298`: "the reviewer reproduced two sizes exactly".**
This is not what happened. I reproduced the **deterministic fields** of
`scale-100.json` and `scale-1000.json` exactly; the timing values were not
reproduced and cannot be on another machine. The sentence overstates the review's
evidence inside the report's own limits section. I am the source of this wording:
§10 of this review says "I reproduced 100 and 1,000 frames exactly", which is the
same loose phrasing, and §1 of this review has the precise version. I correct it
here rather than rewrite §10. **This is the one line I require before ACCEPT:**
"the reviewer reproduced the deterministic fields of two sizes exactly; the
timing values were not reproduced". Not optional.

**R4 — `REPORT.md:308–312`: the review citation.**
§10 cites commit `7ccfe2b…`, blob `71430a3…`. That is correct for that commit,
but the review file on `review/rv174-scale` has since moved to commit `15b7bb1…`,
blob `3c3374d7fc5dbb4cbaaa71e4eb4a5c4eacd58611`, after two line references were
corrected. Cite the current head, or say "first version". Not blocking.

**R5 — `REPORT.md:9–13`: the marker line.**
"Nothing here is **REVIEWED**" now sits next to §10, which records a review that
recommended changes. If REVIEWED means a human or owner review, the sentence is
still true; if it means any review, it is not. One clause settles it: "no claim
here is marked REVIEWED or ACCEPTED". Not blocking.

No claim in the report is marked otherwise than LOCAL or PUBLISHED. §10 is a
revision record, not a claim marker, and the status line still says "measured,
not accepted".

### 12.5 Verdict

B1–B5 are **CLOSED**. N1–N4 and N7–N12 are fixed in the text. N5 and N6 are
acceptably recorded. The revision introduces four wording issues (R1, R2, R4,
R5) and one overstatement of evidence (R3).

**Not ACCEPT yet.** One line remains: R3 at `REPORT.md:295–298`. If that sentence
is corrected, and the owner is content to leave R1, R2, R4 and R5, the record at
that head is **ACCEPT** in my view. It stays "measured, not accepted" until the
owner decides, and I do not merge it.

### 12.6 What I could not verify

* I re-ran no size, including 10,000. The deterministic fields of `scale-100.json`
  and `scale-1000.json` were reproduced in §1 of this review; the timing rows were
  not reproduced and cannot be on another machine.
* I cannot verify the run history: one run per size, ascending, no discarded run.
  The report now says so itself (§9).
* I cannot verify the machine (`264wwljp70`, 2 vCPU, 3 GiB). I have no access to it.
* I cannot verify from the public graph that no force-push happened. A single
  child commit whose parent is `91a4c5e` is consistent with a fast-forward, but a
  reflog is not public.
* I did not check that a reader of PR #174 can open the review file. It is on
  `review/rv174-scale` and in draft PR #175, not on `research/cdg-scale-001`.

## 13. Final check at `ab29f02`

### 13.1 Head and binding

The PR head read from the GitHub API is
`ab29f02bdbcdb79383922af3a959b2e97f9f05df` (4 commits, 7 files, +1,759 / −0,
draft, base `e86bc90`).

| check | result |
|---|---|
| diff `a00c213..ab29f02` | one file: `REPORT.md`, +35 / −18, one child commit |
| `REPORT.md` blob | `081a0384db0e562c0fe78c4b20664946cc19dae6` |
| `REPORT.md` bytes | 21,637 |
| `REPORT.md` sha256 | `16d31b46dd639cfc94acce62c88bc2f21a4d2e7faed3d59a519361c79f6215e1` |
| `PROTOCOL.md` sha256 | `9a28bbc4…eca5c`, same as §1 |
| `scale-100.json` sha256 | `4033754a…8e93c2`, same as §1 |
| `scale-1000.json` sha256 | `c5ba75de…1ce6fa`, same as §1 |
| `scale-10000.json` sha256 | `e26d4f61…74d41`, same as §1 |
| `corpus.py`, `run.py` sha256 | `447bc6fc…`, `35327ebe…`, same as §1 |

No printed number changed. The only number tokens that disappear are fragments of
the old cited blob sha in §10. So the change is text-only in `REPORT.md`, and the
result files, protocol, scripts and earlier records are byte-identical.

### 13.2 The five R items

| item | status | the sentence that settles it |
|---|---|---|
| R3 (required) | **CLOSED** | `REPORT.md:299–300`: "reproduced the deterministic fields of two sizes exactly; the timing values were not reproduced." |
| R1 | **CLOSED** | `:184`: "Accounted memory grew 9.3× while the active scope grew 100×". |
| R2 (substance) | **CLOSED** | `:87–90`: "both are the same manifest sum … so that equality is definitional and not a check of the `.pbi` file sizes on disk." |
| R2 (citation) | **NOT CLOSED** | `:89` cites `cdg/engine.py:1591`. That line is `def prune_sidecars`. The `sum(entry["bytes"] …)` is at `cdg/engine.py:1587`. The same wrong reference is repeated at `:353`. |
| R4 | **CLOSED** | `:313–319` cites `15b7bb1` (blob `3c3374d7…`) and `9c4ecf3` (blob `6666d437…`, 28,209 bytes, sha256 `6fd20c77…`). I recomputed all four from the commits: they match. `7ccfe2b` / `71430a3…` is named as the first version and is correct. |
| R5 | **CLOSED** | `:9–10`: "No claim here is marked **REVIEWED** or **ACCEPTED**." |

### 13.3 New issues

**R6 — `REPORT.md:347`: the subsection "Follow-up at `a00c213`" holds changes
that exist only at `ab29f02`.** A reader who checks out `a00c213` finds none of
the R1–R5 edits. Rename it "Follow-up review of `a00c213` (changes in
`ab29f02`)". Not blocking.

**Structural — `REPORT.md:310`: "Record of this revision" now carries two
revisions.** The B1–B5 table is revision 2's record and the table at `:349–355`
is revision 3's. One word in each table caption would settle it. Not blocking.

No new contradiction in a claim. The revision-3 edits tighten wording only, and
the header note at `:12–15` matches the diff. No claim is marked otherwise than
LOCAL or PUBLISHED. The header's "No claim here is marked REVIEWED or ACCEPTED"
(`:9–10`) and the status line "measured, not accepted" agree.

### 13.4 Verdict

**Not ACCEPT.** One correction remains: R2's line reference,
`cdg/engine.py:1591` → `cdg/engine.py:1587`, at `REPORT.md:89` and again at
`REPORT.md:353`. R6 and the §10 caption are not blocking.

If that reference is corrected, the record at that head is clear for the owner's
merge decision. I am not accepting it myself, and I do not merge it.

### 13.5 What I could not verify

* I re-ran no size. The timing rows are not reproducible on another machine. The
  deterministic fields of `scale-100.json` and `scale-1000.json` were reproduced
  in §1 of this review.
* I cannot verify the run history (one run per size, ascending), the machine
  (`264wwljp70`), or the absence of a force-push. The graph shows one child commit
  whose parent is `a00c213`, which is consistent with a fast-forward and nothing
  more.
* I did not check that the review branches are reachable from PR #174.
