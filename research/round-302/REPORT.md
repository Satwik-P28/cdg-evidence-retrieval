# R302–R310: competitive integrated evaluation

Branch `research/round-302-310-competitive`, parent
`0e7686d78c13c123d53e3a7bca4ecf035266199d`
(`research/round-300-baseline-strengthening`, R300/R301). `main` and
`publication/acmse-2027` are untouched.

This round repaired the two methodological defects that made R292's comparison
unusable as a competitive claim, then re-ran the comparison on six cohorts:

1. the "positional" baseline was an unindexed SQLite self-join, so its latency
   measured SQL execution, not positional indexing;
2. the FTS5 count control used `highlight()` markers, which merge overlapping
   instances, and the token-ID control joined an already joined string.

It also built a genuine as-of ranking fixture and a bounded source store. All
raw artifacts are in [`raw/`](raw/); code is in `experiments/round-302/`.

## 1. R302: native FTS5 exact counts

`experiments/round-300/phrasecount.c` is compiled to
`experiments/round-302/phrasecount.so` (SQLite 3.45.1 headers, `gcc -O2 -fPIC
-shared`) and loaded into a **contentless FTS5 index with `detail=full`**. A
query is one quoted phrase; `phrase_count(fts)` returns `xInstCount` for the row.
The explicit row domain is unchanged from R292: revision `i` is rowid `i+1`, the
reference is `V+1`, any other row id is an error.

Verified first on synthetic documents: five consecutive `a` tokens contain
**four** overlapping instances of `"a a"`, three of `"a a a"`, two of
`"a a a a"`; repeated-token and absent-phrase cases behave exactly. The
`highlight()` control is retained in `baseline292.py` unchanged and its failure
is pinned by a test.

R292's workload is reproduced exactly: **628 queries** over the six frozen
histories (africa, europe, four CPython reference modules), lengths
1, 2, 3, 4, 8, 16, including overlapping, repeated, absent and child-only
phrases. Results:

| check | result |
|---|---|
| exact count vectors (versions) | **628 / 628** |
| exact reference counts | **628 / 628** |
| presence | **628 / 628** |
| token-ID control (repaired) | **628 / 628** |
| tokenizer tokens split or dropped | **0** in every history |
| extension workload | 748 queries including a 120-query `northamerica` extension, all exact |

The token-ID repair is the R292 defect: `TokenIds.encode_doc` returned one
space-joined string and `FtsControl` joined it again, inserting a space between
every character. `NativeFts` accepts a token *sequence* and joins exactly once;
it raises on a prejoined string, so the defect cannot silently return. With that
fix the token-ID index agrees at every length, including overlapping phrases.

Contentless `detail=full` sizes (bytes after `optimize`): africa 2,756,608;
europe 7,802,880; datamodel 4,558,848; expressions 2,560,000; lexical_analysis
692,224; simple_stmts 655,360.

## 2. R303: strong positional controls

The committed `GapCursor` body is **byte-equal** to
`NativePositions.gap_postings()` before qcodec framing: 6,268 bytes on a small
fixture and equality asserted in the gate suite. So the cursor consumes the
same representation R292 already described; only the execution changed.

The identical 61 frozen Europe queries, five paired counterbalanced repetitions
(305 samples per arm):

| arm | median ms | p95 | p99 | index bytes | exact |
|---|---:|---:|---:|---:|---|
| SQLite self-join, 1 rep (historical) | **487.2** | – | – | – | 0 wrong |
| gap cursor (decoded postings, bisect) | 0.384 | 17.87 | 30.08 | 1,129,817 | 0 wrong |
| adaptive (dense bitsets ≥ 32) | 0.339 | 2.65 | 4.27 | 1,129,817 | 0 wrong |
| native contentless FTS5 `detail=full` | 0.244 | 2.80 | 4.79 | 7,802,880 | 0 wrong |
| CDG G | **0.076** | 1.37 | 2.45 | 3,414,112 (complete) | 0 wrong |
| CDG D | **0.045** | 0.87 | 2.69 | 3,761,834 (complete) | 0 wrong |

The 7,000× figure was SQL overhead. Against a tuned resident cursor the
exact-count advantage of CDG G is **5.0× on the median and 13.0× on p95**, and the
tail is smaller because the cursor still intersects long posting lists
(30 ms p99 vs 2.5 ms). The adaptive bitset arm confirms that the cursor's tail is
an implementation property, not inherent to positional indexes; it reaches
0.339 ms median and 2.65 ms p95 on the same bytes. Bitsets are derived resident
cache (Python object estimate recorded in the artifact), never archive storage.

Construction and open, Europe: archive build 24.3 s, `Archive.open` and primary
decode measured per arm; gap body encode 2.1 s, decode 2.1 s, bitset build
+3.3 s; FTS5 build 0.22 s. Peak RSS for the whole timing process 1,165 MB.

## 3. R304: matched source and catalog accounting

Every arm is packed as a complete archive whose `sources` and `catalog` sections
are **byte-identical**, taken from one R292 build and framed by the same header,
section directory and digests. Only the retrieval representation differs.

Europe (`src` 2,995,442 B, `catalog` 4,447 B):

| arm | complete bytes | index-only bytes | exact | median ms |
|---|---:|---:|---|---:|
| CDG G | **3,413,914** | 412,756 | 61/61 | 0.088 |
| CDG D | 3,761,636 | 760,478 | 61/61 | 0.048 |
| gap cursor | 4,144,211 | 1,143,595 | 61/61 | 0.384 |
| adaptive bitsets | 4,144,211 | 1,143,595 | 61/61 | 0.349 |
| contentless FTS5 `detail=full` | 10,803,405 | 7,802,880 | 61/61 | 0.272 |
| contentful FTS5 (snippets) | 21,973,198 | 18,972,672 | – | highlight 85 ms/query |

The R292 comparison charged 2,995,442 vs 4,008,636 source bytes; here the same
bytes are charged to every arm. The CDG arms are **count-only**: they do not
retain version positions, so their latency is a count-query number and the
archive is not claimed to replace a positional index for position reporting or
highlighting. The contentful arm is reported separately precisely because
highlighting needs the text again (21.97 MB complete).

Complete-archive gap: CDG G is **17.6 % smaller** than the matched positional
archive and **3.2× smaller** than matched native FTS5 on this cohort.

## 4. R305: integrated evaluation, six cohorts

Same frozen query construction (frequency buckets, overlapping, repeated,
absent, child-only), lengths 1, 2, 4, 8, `per_bucket=2`, five paired
counterbalanced repetitions, identical source and catalog sections:

| cohort | queries | G complete | G ms | D complete | D ms | gap complete | gap ms | FTS5 complete | FTS5 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| tz africa | 56 | 1,237,489 | 0.074 | 1,369,568 | 0.048 | 1,596,368 | 0.204 | 3,843,801 | 0.126 |
| tz europe | 61 | 3,413,914 | 0.088 | 3,761,636 | 0.048 | 4,144,211 | 0.384 | 10,803,405 | 0.272 |
| cpython datamodel | 53 | 2,601,540 | 0.077 | 2,787,410 | 0.065 | 2,976,000 | 0.236 | 6,946,153 | 0.153 |
| cpython expressions | 52 | 1,483,163 | 0.081 | 1,636,274 | 0.065 | 1,701,636 | 0.165 | 3,869,541 | 0.105 |
| cpython lexical_analysis | 49 | 794,557 | 0.055 | 896,112 | 0.045 | 953,543 | 0.158 | 1,376,858 | 0.082 |
| cpython simple_stmts | 50 | 713,594 | 0.071 | 784,252 | 0.054 | 877,549 | 0.201 | 1,288,927 | 0.122 |

All arms exact on every timed query in every cohort (0 wrong). Against the
matched tuned positional archive, CDG G is **12.6–22.5 % smaller** and
**2.0–4.4× faster**; against matched native exact FTS5 it is **1.7–3.2× smaller**
and faster on the median in all six. Against CDG D, G is 7–12 % smaller and
1.2–1.8× slower, so **D is a legitimate nondominated point, not dominated**.

Pareto (complete archive bytes vs median exact-count latency, per cohort):
**G and D are nondominated in all six cohorts**; gap, adaptive and FTS5 are
dominated by G on both axes within these count-only workload cells. This is not
universal dominance: FTS5 answers without a separately stored lexicon, `adaptive`
is a resident positional baseline that can report positions, and the CDG arms
cannot.

## 5. R306: genuine historical ranking

`tz-full`, window 64: three documents (africa, europe, northamerica),
**192 dated revisions**, each with its real commit identity. The window's first
revision is a real revision and participates at its own date. Manifest dates are
verified against `git show --format=%aI %cI`; the manifest stores the author
date, and every sampled date matches author or committer exactly.

Nine cutoffs between the first and last revision. At each cutoff:

* candidates are revisions with `date <= cutoff` (unavailable revisions excluded);
* exact document frequency and exact average document length over the candidate
  set;
* declared BM25 (`k1=1.2`, `b=0.75`) with deterministic tie-break;
* two declared workloads: **documents** — the latest valid revision of each
  document, one candidate per document; **versions** — every available revision,
  so one document can appear several times.

54 cutoff × query cells, both workloads, zero disagreements with an independent
oracle that recomputes term frequency by slicing (not bisection), df and average
length from the candidate set, and the BM25 score in a separate code path.
Candidate-document counts change across cutoffs, so the fixture is genuinely
as-of rather than a fixed domain. Ranking-stage latency: 0.009 ms (documents),
0.18 ms (versions).

This replaces R292's `single_cutoff`/`complete_corpus` domains, which contained
every revision and therefore did not establish historical retrieval.

## 6. R307: bounded source reconstruction

Europe, 64 records, 11,465,107 raw source bytes, identical bytes and order:

| representation | total bytes | excerpt read | decompressor output | frames | max depth | excerpt ms |
|---|---:|---:|---:|---:|---:|---:|
| R292 double-compressed bundle | 2,995,442 | 2,995,442 | 11,465,107 | 64 | 0 | 14.14 |
| independent per-record frames | 4,008,765 | 59,920 | 170,641 | 1 | 0 | 0.21 |
| same bytes, seekable directory | 4,008,765 | 59,920 | 170,641 | 1 | 0 | 0.20 |
| shared Zstandard dictionary (112,640 B) | **1,434,645** | **17,427** | 170,641 | 1 | 1 | **0.14** |
| bounded delta chain, keyframe every 8 | **523,324** | 59,920 | 170,641 | ≤ 8 | 7 | 0.27 |
| Git packfile, identical bytes committed in order | 255,553 | 255,553 | 11,465,107 | – | – | 2.46 |

Every excerpt of every representation reconstructs the exact raw bytes
(0 wrong of 64 records, including the Git arm).

The current R292 source representation is the **worst of these on selective
access**: one `sources()` call decompresses the whole outer section and all 64
inner frames (14.1 ms, 2.99 MB read) for one excerpt. A shared dictionary is
**52.1 % smaller** and reads **172× fewer compressed bytes** per excerpt; a
bounded delta chain is **82.5 % smaller** than the bundle at depth ≤ 7. Record-
level independence alone is a negative result: 33.8 % *larger* than the bundle,
because it loses cross-revision sharing — which is why the shared dictionary and
the bounded chain, not "one frame per record", are the candidates.

Git's packfile is 11.7× smaller than the bundle and 2.7× smaller than the
bounded chain, but an excerpt reads the whole pack and requires an external
process. It is reported as an external reference point, not as an implementable
reader here. No representation in this round projects a partial compressed byte
range; a byte range costs its containing frame, stated rather than claimed.

## 7. R308: mathematical integration

The R293–R299 packages are **absent from this workspace and from Git history**
(only `research/round-290/292/300` exist). No numerical result from them is
reconstructed from prose, and no graph-constrained or spectral representation was
integrated. The baseline repair is independent of them, as required. The
published R293–R295 histogram bounds and the R296–R299 incidence constraint
remain untested against the repaired baselines and are not used in any claim.

## 8. R309: stopped mechanisms

Not revisited, and not re-litigated here: translation-normalized positional
shapes (R301: +15.82 % storage, lost in all 28 configurations), modular residue
certificates, persistent coverage-vector trees, universal endpoint plans,
selective prefix materialization, kinetic differential sequence coding, and graph
basis selection without a new query-work hypothesis. Adaptive dense bitsets are
retained as a legitimate positional baseline: they are the only arm that reduces
the cursor's p95 tail without changing storage.

## 9. R310: decision

Defensible improvements established by this round:

1. **Smaller complete archive at equivalent or better exact-count latency.**
   Against matched byte-identical source/catalog accounting, CDG G is 12.6–22.5 %
   smaller than a tuned gap-list positional archive and 2.0–4.4× faster; it is
   1.7–3.2× smaller than native exact FTS5 and faster on the median in all six
   cohorts. CDG D is 7–12 % larger than G and faster, a nondominated alternative.
2. **Lower bounded source-reconstruction work.** Replacing the double-compressed
   bundle with a shared-dictionary store cuts source storage 52.1 % and per-
   excerpt compressed reads 172×; a bounded delta chain cuts storage 82.5 % with
   explicit depth ≤ 7.
3. **Correct historical ranking.** As-of documents and as-of versions rank
   exactly against an independent oracle at nine real cutoffs.

Not claimed: universal dominance (no claim over positional indexes for position
reporting or highlighting, over FTS5 for index-only size or zero-lexicon
operation, or over Git packfiles on raw source size); cold-I/O behaviour; any
R293–R299 result; and any latency number for cohorts other than the measured
resident-median cells.

Remaining limitations: the SQL arm is re-run with one repetition (labeled
historical); CDG is count-only, so highlighting remains a full-text feature;
bounded source integration has not been wired into `Archive.sources()` yet, only
measured as a store; CPython cohorts use `per_bucket=2` and lengths 1,2,4,8, not
the full 1,2,3,4,8,16 matrix; no batched-kernel timing; no holdout.

## 10. Reproduction

The compiled extension `phrasecount.so` is a build product and is ignored by
Git; run `sh experiments/round-302/build_phrasecount.sh <amalgamation> <src>`
before the gate suite.

```bash
# native exact-count extension (SQLite headers required)
gcc -O2 -fPIC -shared -I<sqlite-amalgamation> -I<sqlite-src>/ext/fts5 \
    experiments/round-300/phrasecount.c -o experiments/round-302/phrasecount.so
.venv/bin/python experiments/round-302/native302.py r302-native-tz.json \
    --histories tz-64 --lengths 1,2,3,4,8,16 --per-bucket 3
.venv/bin/python experiments/round-302/native302.py r302-native-cpython.json \
    --histories cpython-reference-64 --lengths 1,2,3,4,8,16 --per-bucket 3
.venv/bin/python experiments/round-302/positional302.py --only europe \
    --out r303-positional-europe.json
.venv/bin/python experiments/round-302/eval302.py --histories tz-64 \
    --only europe,africa --out r304-matched-tz.json
.venv/bin/python experiments/round-302/eval302.py --histories cpython-reference-64 \
    --only Doc/reference/datamodel.rst,Doc/reference/expressions.rst,Doc/reference/lexical_analysis.rst,Doc/reference/simple_stmts.rst \
    --out r304-matched-cpython.json
.venv/bin/python experiments/round-302/ranking302.py --window 64 --out r306-ranking.json
.venv/bin/python experiments/round-302/sources302.py --history europe --out r307-sources-europe.json
.venv/bin/python experiments/round-302/test_round302.py   # 499 checks, exit 0
```

Artifacts were written by R292's frozen `write_json` into
`research/round-292/raw/r302-*`–`r307-*` and copied to
[`raw/`](raw/); the copies are identical.
