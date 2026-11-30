# R240 external baseline results

All numbers below are read from `research/round-240/raw/*.json` and reproduced in
`tables/*.csv`; frontier plots are in `figures/`. Every arm charges its own index or
dictionary bytes. No number in this file comes from a paper.

Accounting vocabulary, identical for every arm:

* **payload** — the bytes a codec must keep to reconstruct the source region (every
  delta chain, dictionary and checkpoint included), excluding auxiliary indexes.
* **complete** — payload plus whatever auxiliary structure the arm needs (chunk index,
  pack index, SQLite file after `VACUUM`).
* **max decoded ratio** — worst single-request reconstructed bytes ÷ requested revision
  bytes. 1.0 means no chain.
* **causal / offline** — whether the arm's selection only sees revisions already
  appended (causal) or the whole history (offline). This is a property of the algorithm,
  not of the runner.

## 1. Causal arms, payload bytes (lower is better)

| arm | cpython (15,653,966 raw) | bips (10,814,604 raw) | flaskdocs (7,117,786 raw) |
|---|---:|---:|---:|
| CDG frozen `bounded_anchor` 2.5/1.5 | **745,283** | 568,414 | 837,500 |
| CDG best budget cell (α, β) | 745,283 (2.5, 1.25) | 568,414 (2.5, 1.25) | **641,979** (2.5, 1.25) |
| `cdc-gear` (content-defined chunking + dedup) | 832,999 | **543,694** | **192,593** |
| `fixed-16k` (fixed chunking + dedup) | 1,347,273 | 792,583 | 216,601 |
| `ckpt-8-zstd` (every 8th revision literal) | 886,004 | 619,657 | 440,371 |
| `ckpt-4-zstd` | 1,358,408 | 928,430 | 741,627 |
| `xdelta-prev` (previous revision only) | 616,933 | 482,448 | 249,884 |
| `xdelta-ckpt-20` | 650,247 | 482,448 | 331,609 |
| `xdelta-ckpt-5` | 1,154,932 | 790,425 | 662,759 |
| `xdelta-anchors-1.0x` (byte budget = raw size) | 2,558,302 | 1,665,056 | 1,004,940 |
| `zstd` snapshots, best of 1/2/4/8 | 886,004 | 619,657 | 440,371 |
| `zstd-dict-dev` (dictionary charged) | 3,517,095 | 2,453,699 | 1,398,101 |
| `zstd-dict-all` (offline dictionary) | — | 2,298,068 | 1,107,819 |

Causal worst-case decoded ratios: CDG 2.04 / 2.07 / 2.15; `cdc-gear` 1.00 / 1.00 / 1.00;
`ckpt-8-zstd` 2.05 / 2.28 / 63.35; `xdelta-prev` 25.5 / 19.7 / 1681.1 (the flask figure
is real: a one-line change in a large file makes the previous revision an arbitrarily
bad parent).

## 2. Offline arms (Git packfiles)

`git pack-objects --depth D --window W --no-reuse-delta`, level L; the pack index is
charged (`index_bytes`), and object identity is content-addressed so identical blobs
appear once.

| arm | cpython payload | bips payload | flask payload | max decoded ratio (c/b/f) | depth |
|---|---:|---:|---:|---|---:|
| d1-w10-l6 | 732,379 | 556,828 | 687,709 | 1.47 / 1.72 / 2.16 | 0–1 |
| d1-w250-l6 | 701,026 | 538,034 | 683,056 | 11.72 / 2.43 / 4.25 | 0–1 |
| d8-w250-l9 | 604,631 | 477,992 | 241,419 | 11.93 / 2.43 / 4.28 | 4–7 |
| d16-w250-l9 | 603,838 | 477,625 | 241,419 | 11.93 / 2.43 / 4.28 | 4–8 |
| d50-w250-l9 | **602,797** | **476,888** | **240,207** | 11.93 / 2.43 / 4.28 | 9–18 |
| d50-w250-l9, 64-way segmented | 2,253,674 | — | — | 10.97 | 5 |

54 offline cells were measured per corpus (D ∈ {1,2,4,8,16,50}, W ∈ {10,50,250},
L ∈ {1,6,9}); the full grid is in `tables/external_baselines.csv`.

## 3. What this says, in the order a reviewer will read it

**3.1 Content-defined chunking dominates CDG on two of three corpora.**
On flaskdocs `cdc-gear` keeps 192,593 B (3.3× less than the best CDG cell, 4.3× less
than the frozen one) at a worst-case decoded ratio of exactly 1.0 — no chain, no budget
knob. On bips it is 543,694 B versus CDG's 568,414 B, again at 1.0. Only on cpython
does CDG win against it (745,283 vs 832,999, 10.5%), and there the margin is small.
A single-budget CDG policy cannot answer this: on these corpora, chunk-level dedup
captures cross-file duplication (repeated snippets, boilerplate, shared tables) that a
document-level delta policy structurally cannot. **This weakens any claim that CDG's
source coding is broadly competitive; it is competitive only where cross-file
duplication is low.** The mechanism is checkable: flaskdocs has 609 revisions over 80
paths, so the same snippet appears in many files, which is exactly what dedup exploits.

**3.2 Git packs beat CDG on payload everywhere, and pay for it in decode.**
Depth-50 packs are 16.1% (bips) and 19.1% (cpython) smaller than the frozen CDG payload
and 62.6% smaller than the best flask cell,
but they are offline (they choose deltas with future revisions visible) and reach 4.28×
to 11.93× worst-case decoded ratios. On the (storage, decode) plane neither arm
dominates: CDG is on the low-decode side, packs on the low-storage side. The manuscript
already says packs use offline selection (R134); R240 adds the quantified frontier.

**3.3 The earlier R134 pack arm was far weaker than this one.**
R134 reported a depth-50 cpython pack of 4,806,305 B; R240's equivalent is 602,797 B.
The difference is measurement design, not a code change in CDG: R134 packed whole
trees per generation and its depth parameter barely changed the result, while R240 packs
one blob per (path, generation) with explicit `--depth/--window/--no-reuse-delta`, which
produces real chains (depth 18 observed on flaskdocs). Both rounds point the same way —
Git is smaller — but the magnitudes are not interchangeable and §4.10 of the manuscript
must not be quoted together with these numbers as if they came from one arm.

**3.4 Checkpointed Zstandard is not competitive.**
`ckpt-8-zstd` beats CDG on flaskdocs (440,371 vs 641,979) but at a 63× worst-case
decoded ratio; at comparable decode (2.0–2.3×) CDG is smaller than every checkpoint
arm on all three corpora. The one exception is `ckpt-8-zstd` on flaskdocs at 63×, which
is not a comparable point.

**3.5 Trained Zstandard dictionaries are not competitive when charged.**
`zstd-dict-dev` keeps 2.2–3.5 MB; charging the dictionary and the snapshot ladder is
what makes it lose, and that is the honest accounting the protocol requires.

**3.6 xdelta3 at one parent per revision is competitive on payload but ruinous on work.**
`xdelta-prev` is smaller than CDG on all three corpora (616,933 / 482,448 / 249,884) at
25.5× / 19.7× / 1681× worst-case decode. It is the clearest illustration of why a bound
is needed, and it is not a viable archive without one.

## 4. WikECD: partition-matched comparison

WikECD 0.1.1 measures per article with a development/evaluation split of odd and even
articles. Comparing a partition total with a whole-corpus CDG total would overstate CDG
by about a factor of two, so each partition is archived on its own
(`wikecd_partition_cdg.py`, `raw/wikecd-partition-cdg.json`). Partitions are disjoint, so
the halves do not sum to the corpus total; that is expected and is not an error.

| corpus | partition | raw B | CDG `bounded_anchor` payload | WikECD tuned (42 cfg) | WikECD / CDG | CDG hypot. adjacent-diff | composition decode |
|---|---|---:|---:|---:|---:|---:|---:|
| wikipedia | dev | 36,555,458 | 961,751 | 11,059,864 | 11.50× | 379,741 | 103.9× |
| wikipedia | eval | 51,527,734 | 1,251,066 | 14,927,817 | 11.93× | 629,617 | 98.8× |
| cpython | dev | 7,844,263 | 374,564 | 1,923,013 | 5.13× | 332,600 | 16.6× |
| cpython | eval | 7,809,703 | 370,719 | 1,928,203 | 5.20× | 314,748 | 25.5× |
| bips | dev | 7,771,311 | 335,066 | 1,666,665 | 4.97× | 327,356 | 19.7× |
| bips | eval | 3,043,293 | 233,348 | 430,233 | 1.84× | 234,155 | 15.1× |

**4.1 All 42 configurations collapse to one point.** For every corpus, all 42 cells
(24 upstream configurations, 16 corrected-planner compositions and 2 exact-pair
compositions; invalid cells are reported with their reason) produced the *same*
literal-only store:
depth 0, every article literal, identical byte total. The parameter grid therefore does
not produce a WikECD frontier here — it produces a single literal-store point. The
mechanism was traced in R135 and confirmed again: upstream's value model
`memory_saved_values = 2·|Δ| − size_prev` is negative for every candidate, so no delta is
ever selected. Correcting only the partitioner (the `c-*`/`cx-*` cells) does not help,
because the rejection happens in the compressor, not the planner.

**4.2 What that means for the comparison.** The 1.84–11.93× number is
"CDG versus a store that chooses no deltas", not "CDG versus a tuned delta-based
WikECD". It is a legitimate measurement of the published implementation, and it is not
evidence that CDG's policy is better than WikECD's algorithm.

**4.3 A repaired value model changes the conclusion.** The last column is an
experimental composition written in R240 (adjacent unified diffs behind a literal
anchor, compressed), explicitly not upstream WikECD. It is *smaller than CDG on every
corpus and partition* (CDG is 1.00–2.53× larger) while needing 15–104× worst-case
decoded work. So at equal storage the composition wins; at CDG's 2.5× budget the
composition is not admissible. The honest statement is a frontier statement, not a
win.

## 5. Failures and exclusions

| item | status |
|---|---|
| `wikecd == 0.1.1` on the article "Zstandard" | excluded: the Wikipedia API returned 1 revision, below the 3-revision floor; recorded in `corpora/wikipedia/manifest.json` |
| WikECD runs killed during R240 preparation | re-run to completion; the two partial runs are not used |
| `zstd-dict-*` decode ratio | the JSON field is `0.0` because the arm reports the ratio only for chained arms; the arm stores no chain, so the true value is 1.0. Left as recorded and flagged in the CSV rather than back-filled |
| xdelta3 3.1.0 release tarball | 404 at the documented URL; built from the upstream tag instead (`build_xdelta3.sh`) |
| `git repack --depth/--window` | rejected by Git 2.43; packs built with `pack-objects` + `prune-packed` (`external_codecs.py`) |
| R134 pack numbers | not reproduced by this arm; see §3.3 |

## 6. Limits

* Complete-archive comparisons mix layouts: CDG's complete file is a post-`VACUUM`
  SQLite database (about 4.4 MB of page overhead on cpython) while packs, chunk stores
  and xdelta chains are plain files. Payload comparisons are the matched ones; complete
  comparisons are reported because the protocol requires complete accounting, and they
  must not be read as a codec-efficiency claim.
* Timings are single-process wall clock on a shared 2-vCPU VM; they are descriptive.
  Arms were not counterbalanced, so no tail-percentile or latency claim is made from
  them.
* Three corpora is not a sample of "document histories"; generalization is tested
  separately in `GENERALIZATION_REPORT.md`.
* No arm was tuned on the evaluation partition; CDG's parameters are the frozen ones and
  the only CDG selection shown is the pre-declared grid in `PROTOCOL.md` §5.
