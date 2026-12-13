# CDG-EXP-002 — does the tokenizer headroom item survive a paired test?

Status: **bounded negative result on the 1.25x target.** The candidate tokenizer
is token-identical and 1.77x faster than the default tokenizer, but on the whole
`count_phrase` path it is **1.187x**, below the 1.25x bar. No product change is
made to the default path: `cdg/engine.py` is byte-identical to the base commit
and the candidate is reachable only from the experiment harness. No threshold or
evidence file is touched, and CDG-FB-003 is not reinterpreted.

Base commit: `000b276847fecc9d7f82fe0c10f170e776eee028`. Branch:
`research/cdg-exp-002-tokenizer-candidate`. Source of the starting numbers: the
CDG-EXP-001 report and its committed corpus at `4dcde60`; every new number below
comes from a command run on this host in this session.

## 1. What was tested, and where the candidate lives now

CDG-EXP-001 found that phrase tokenization was 10.358 µs of a 23.740 µs p50
(43.5%) and that a token-identical translate-plus-split tokenizer measured
4.32 µs on the same corpus. This experiment turns that into a real component and
a paired comparison against the default tokenizer, in one process, on one host.

The candidate is `cdg/tokenizer_fast.py`. It implements the same `cdg-word-v1`
rule: strict UTF-8, word runs are code points in `WORD_CATEGORIES`, identity is
`NFKC(run).casefold()`. Only the run scan changes: `str.translate` maps each
non-word code point of the input to a space, `str.split` cuts the runs, and the
category of each code point is looked up once and cached. Its docstring marks it
as an experiment module; nothing in `cdg` imports it.

**First form, now reverted.** The first version of this experiment reached the
candidate through a new keyword on the engine, `Engine(..., phrase_tokenizer=...)`,
read in one place inside `_phrase`. It measured 1.188x and was pushed at
`85993a9` (its raw results are preserved at that commit). A 1.188x result under
the 1.25x bar does not justify an unused option on the production path, so the
keyword, its validation, its instance attribute and the branch in `_phrase` were
all removed. `cdg/engine.py` is now byte-identical to the base commit, checked by
`equality.py` (`sha256 dd64ff00…`) and by `git diff 000b276 -- cdg/engine.py`
being empty.

**Final form: harness only.** `research/cdg-exp-002/harness.py` installs a
per-instance replacement for `Engine._phrase` that runs the engine's own guard
sequence in the engine's own order — `isinstance`, tokenize, empty-token reject,
max-phrase-tokens check, vocabulary-id tuple — and differs only in which
tokenizer it calls. `count_phrase`, `find_matches`, the query cache and receipts
call `self._phrase(phrase)`, so nothing else on the path changes. **Both arms**
are installed the same way, so neither pays for the call differently. The
replacement is checked against the engine's own `_phrase` for all 61 queries
before any clock is read.

## 2. Equality proof (before any clock is read)

`research/cdg-exp-002/equality.py`, output in `results/equality.json`. The
corpus is the committed CDG-EXP-001 corpus, copied byte-identically
(`corpus_file_sha256` `5e23806b…b7a2`, matching its manifest) and digest-checked
per revision on load.

| check | result |
|---|---|
| token **text** and token **id** sequence, all corpus revisions | **30 / 30**, 0 mismatches |
| token **text** and token **id** sequence, all queries | **61 / 61**, 0 mismatches |
| harness phrase step vs `Engine._phrase`, default tokenizer | **61 / 61**, 0 mismatches |
| harness phrase step vs `Engine._phrase`, candidate tokenizer | **61 / 61**, 0 mismatches |
| oracle counts + byte spans, plain engine | **61 / 61** counts, **61 / 61** spans, 0 failures |
| oracle counts + byte spans, engine with the harness phrase step | **61 / 61** counts, **61 / 61** spans, 0 failures |
| `find_matches` byte spans, plain engine vs harness engine | **61 / 61**, 0 mismatches |
| `cdg/engine.py` byte-identical to the base commit | **true** |

The two stores also built identical vocabularies (compared element by element),
and the two engines' `total_count` and `entries` agree on every query during the
timed run, which aborts on any disagreement. No mismatch was found, so the
experiment continues.

## 3. Method and schedule

One process measures **both** arms on the same store, on the same host, in the
same run. Every query is a triple `(A, B, A2)`:

* `A` — harness phrase step, default tokenizer;
* `B` — harness phrase step, candidate tokenizer;
* `A2` — `A` again, immediately.

The paired speedup is `A / B` per query. `A / A2` is the **null ratio**: the same
call, same arm, same query, one position apart. It is the noise floor of this
pairing, measured rather than assumed. The order of the three calls alternates by
query index, so no arm sits in a fixed position.

Schedule, the same shape CDG-EXP-001 used: **3 processes × 2 passes × 5
randomised blocks × 61 queries = 1,830 pairs** (`results/paired-1..3.json`).
Both engines were warmed with two full passes so every timed call is the warm
steady state. Store build per process: 868.8–878.5 ms. Query cache off, shared
index off, `source_mode="cdc"`, positional strategy — the same configuration as
the earlier report.

Host: Linux x86_64, 2 vCPU (AMD Ryzen 7 3800X), Python 3.12.3, tokenizer
`cdg-word-v1/unicode-15.0.0`. **This is not the host of the earlier report**, so
no absolute microsecond is compared with 23.740 µs.

## 4. Paired result

**Paired speedup median: 1.187x** (mean 1.186x, 1,830 pairs). Per pass:

| process | pass | A p50 µs | B p50 µs | paired speedup (median) | A/A2 null |
|---:|---:|---:|---:|---:|---:|
| 1 | 0 | 26.040 | 21.490 | 1.1850 | 0.9777 |
| 1 | 1 | 25.830 | 21.190 | 1.1898 | 1.0177 |
| 2 | 0 | 25.420 | 21.300 | 1.1970 | 0.9796 |
| 2 | 1 | 25.370 | 21.030 | 1.1887 | 0.9936 |
| 3 | 0 | 26.090 | 21.380 | 1.1797 | 0.9971 |
| 3 | 1 | 25.570 | 21.530 | 1.1739 | 1.0076 |

| aggregate | value |
|---|---|
| paired speedup, median | **1.1868x** |
| paired speedup, per-pass range | 1.1739 – 1.1970x (max/min 1.020x) |
| paired speedup, per-process medians | 1.1768 / 1.1874 / 1.1928x |
| quotient of medians (mean over passes) | 1.206x |
| **null ratio (A/A2), median** | **0.9953x** |
| null ratio, per-pass range | 0.9777 – 1.0177x |
| default p50, median of 6 passes | **25.700 µs** (25.370 – 26.090, max/min 1.028x) |
| candidate p50, median of 6 passes | **21.340 µs** (21.030 – 21.530, max/min 1.024x) |
| default arm repeated (`A2`) p50, median | 25.705 µs (25.320 – 25.810) |

The noise that matters: the A/A null ratio is centred on **0.9953x** with a
per-pass range of 0.978–1.018, so the pairing itself contributes about ±1.8% at
worst and under 1% typically. The between-pass spread of the default arm on this
host is 25.370–26.090 µs (1.028x).

**Two sessions, two architectures, one answer.** The reverted keyword version
was measured in an earlier session on the same host: paired median **1.1882x**
(per-pass 1.1733–1.2074x, null 1.0043x, default p50 24.320 µs, candidate
20.045 µs). Moving the candidate out of the engine and into the harness changed
the paired ratio by **−0.0014x**, well inside the per-pass range, while the
absolute default p50 moved from 24.320 to 25.700 µs (**+5.7%**) between the two
sessions. That gap is exactly why the headline is the paired ratio and not an
absolute microsecond compared to another run.

Per-pair extremes are not informative: individual pairs span 0.03x to 5.78x
because a single query can absorb a scheduler stall on either arm. That is why
the headline is a median and the range is a per-pass one.

## 5. Where the gain comes from, and where it stops

Standalone tokenizer, measured in the same interleaved blocks (`index` = the
store's vocabulary index):

| piece | default µs | candidate µs | speedup |
|---|---:|---:|---:|
| `tokenize_phrase` alone | 8.135 (8.05 – 8.32) | 4.250 (4.19 – 4.30) | **1.772x** |
| whole `setup.phrase` part (tokenize + vocab-id tuple) | 9.000 (8.93 – 9.18) | 4.925 (4.80 – 5.00) | **1.701x** |

So the tokenizer itself beats the earlier report's 4.32 µs comparator, and its
speedup is large. The problem is the rest of the query. On this host the whole
phrase part is 9.000 µs of a 25.700 µs p50 — **35.0%**, not 43.5%. The remaining
16.7 µs (traversal, intersection, scope selection, result construction, frame
fetch) is untouched, so a tokenizer that becomes 1.77x faster can only move the
whole path by about 1.19x. Even a *free* tokenizer would cap this corpus at
1.539x.

The measured saving on the path is **4.360 µs** of p50 (25.700 → 21.340). The
1.25x bar needs **5.140 µs** (p50 ≤ 20.560 µs). The experiment misses by
**0.780 µs**, or 0.063x on the ratio.

Note the attribution limit: subtracting the part from the engine's own p50 leaves
16.700 µs for the default arm and 16.415 µs for the candidate arm, although
nothing in that remainder changed. That 0.285 µs difference is the error of the
outside-the-engine part measurement, so the 1.25x requirement is stated from the
measured p50 and not from the parts.

## 6. Costs the candidate displaces

All from `results/displaced_costs.json`.

**Start-up.** Import cost in fresh interpreters, 9 processes: importing
`cdg.tokenizer` (which pulls in the `cdg` package) costs a median of 122.8 ms;
on top of that, importing `cdg.tokenizer_fast` costs a median of **0.112 ms**.
The candidate therefore adds about **0.11 ms** of process start-up, 0.09% of the
package import and negligible against the ~870 ms store build. No table is built
at import time.

**Engine open.** `Engine(...)` on an existing store, 15 alternating repeats:
plain median 7563.0 µs, with the harness install 7509.8 µs, delta **−53.2 µs** —
the installed arm measured *faster*, so the delta is noise, not a cost. The
harness adds one instance attribute (57 → 58 entries in the instance dictionary);
the dictionary's `sys.getsizeof` stays 1,584 B because it has room. The closure
build itself is below the resolution of this measurement.

**Per query.** Traced allocation per `tokenize_phrase` call, 61 queries:
* net retained bytes are **identical** (median 204 B, mean 231.8 B) — both arms
  return the same tuple of the same strings, so there is nothing extra to
  allocate in the result;
* **transient peak is 1,026 B for the candidate against 768 B for the default**,
  i.e. **+258 B per call**, which is the translate table plus `split`'s
  intermediate list;
* the translate table it builds per call holds a median of **1 entry** (max 1)
  and **224 B**, because a generated query phrase is a few words joined by
  single spaces. On prose-shaped queries the table would be larger; that case is
  not measured.

**Tables and caches it keeps.** After tokenizing all 30 revisions and all 61
queries in a fresh interpreter with `tracemalloc`:

| | entries | traced bytes retained | traced peak |
|---|---:|---:|---:|
| candidate `_CATEGORY` (code-point categories) | 110 | **8,220 B** | 1,195,036 B |
| default `tokenizer._BYTE_LEN_CACHE` (byte lengths) | 110 | **4,584 B** | 1,933,059 B |

The candidate keeps a table the default does not, and it is **3,636 B larger**
for the same 110 characters. The default still allocates more overall
(peak 1.93 MB against 1.20 MB) because its per-character loop builds more
temporary objects.

**Does the candidate win by moving work into setup?** No. It builds nothing at
start-up and nothing at open; the only persistent state is a category cache that
grows as characters are seen. What it *does* is move work out of the Python byte
loop into C-level `str.translate` / `str.split` calls, and it pays for that with
one small table per call. The win is real per-call work removed, not work
deferred.

## 7. Verdict

**Against the 1.25x target: NOT MET.** Paired ratio 1.187x (median of 1,830
pairs; per-pass 1.174–1.197x; null 0.995x). The bar needs 1.25x, which on this
corpus and host means p50 ≤ 20.560 µs; the candidate reaches 21.340 µs. The
candidate tokenizer is token-identical and 1.77x faster at tokenizing, but
tokenization is 35.0% of this path on this host, so the ceiling for a *free*
tokenizer here is 1.539x and the measured 1.77x tokenizer converts to 1.187x end
to end. Re-running without the engine keyword reproduced the same ratio, so the
result belongs to the tokenizer and not to where it was installed.

This is a bounded negative result: the headroom item is real in isolation and
insufficient on the path. It does not reopen CDG-FB-003.

**Against native FTS5: not run here, and no win is claimed.** I did not build
`phrasecount2.c` over the pinned SQLite amalgamation in this session and did not
run native FTS5 `unicode61` on this corpus. The only FTS5 number that exists in
the record is fixed history from the accepted bips comparison (0.0208 ms against
CDG's 0.0183 ms); it is a different corpus, a different host and a different
tokenizer, and it is not evidence for or against this candidate. A claim against
FTS5 would need a run on this host with the same corpus, which did not happen.

## 8. What I could not measure

1. **Native FTS5 on this corpus.** Not built, not run. No comparison is made.
2. **The bips family.** The clone is still absent; nothing here is comparable to
   the accepted 0.0183125 ms.
3. **Prose-shaped queries.** The corpus queries are 1–8 words joined by single
   spaces, so the candidate's per-call table is a single entry. A query with many
   distinct punctuation characters would build a larger table; that cost is not
   measured.
4. **Document tokenization as a product path.** The candidate's `token_texts` is
   proven identical on 30 revisions but is not wired into indexing, so its
   byte-span behaviour (which needs spans, not just identities) was not built or
   tested.
5. **Cold state.** No page-cache control, and both arms share one warm frame
   cache. Only the warm steady state is measured, as in CDG-EXP-001.
6. **CPU frequency and affinity.** Not pinned, 2 vCPU shared VM. The absolute
   p50 moved 5.7% between two sessions on this host (§4), so no claim is made on
   absolute time against another host or another session.
7. **Statistical interval.** No bootstrap or test is reported; the per-pass range
   and the measured null ratio are given instead.

## 9. Reproduction

```bash
python3 -m venv .venv-exp002
.venv-exp002/bin/pip install zstandard==0.25.0 pytest

.venv-exp002/bin/python research/cdg-exp-002/equality.py          # must print EQUAL
.venv-exp002/bin/python research/cdg-exp-002/profile_tokenizer.py --process 1
.venv-exp002/bin/python research/cdg-exp-002/profile_tokenizer.py --process 2
.venv-exp002/bin/python research/cdg-exp-002/profile_tokenizer.py --process 3
.venv-exp002/bin/python research/cdg-exp-002/displaced_costs.py
.venv-exp002/bin/python research/cdg-exp-002/summarize.py
.venv-exp002/bin/python -m pytest -q tests/integrated/test_tokenizer.py \
    tests/integrated/test_oracle.py tests/integrated/test_engine.py
git diff 000b276847fecc9d7f82fe0c10f170e776eee028 -- cdg/engine.py   # must be empty
```

`equality.py` exits non-zero on any token, harness-replica, oracle or engine-source
mismatch, so a mismatch ends the experiment before a clock is read.
`profile_tokenizer.py` aborts if the harness phrase step disagrees with the
engine, or if the two arms disagree on any answer during the timed run. Raw
outputs in `results/` (`equality.json`, `paired-1..3.json`,
`displaced_costs.json`) are authoritative; `results/summary.json` holds the
aggregates quoted here. The three timing processes and the cost script finish in
well under a minute on this host, so the whole comparison fits the ten-minute CPU
budget with room to spare.

## 10. Scope statement

No product change: `cdg/engine.py` is byte-identical to the base commit, the
default tokenizer is the same module and function, and `cdg/tokenizer_fast.py` is
marked as an experiment module that nothing in `cdg` imports. No corpus byte
changed (the files in `data/` are byte-identical copies of the CDG-EXP-001 corpus
and are digest-checked). No frozen protocol, evidence file or threshold was
touched. The CDG discovery campaign stays closed and CDG-FB-003 stands as a
bounded negative result. No PR. The only file changed outside this experiment is
`.gitignore`, which gained the local virtual environment `.venv-exp002/`.
