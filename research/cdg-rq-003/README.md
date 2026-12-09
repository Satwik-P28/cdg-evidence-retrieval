# CDG-RQ-003 — exact temporal phrase-count differences via alignment-aware signed boundary cancellation

One algorithm, one kill gate. This directory holds the whole campaign: the frozen protocol,
the prior-art analysis, the algorithm and its proof, the code, the exhaustive correctness
sweep, the bounded Stage 2 experiment, the decision, and the correction revision that
repaired the recorded arithmetic.

The line is deliberately narrow. It does not reopen the closed co-access layout direction,
the CDG-RQ-002 stage 0, learned representation selectors, conventional deduplication, extra
codec combinations, or larger repetitions of historical experiments.

## The question

Given two token sequences that are revisions of one document, plus a verified alignment, can
a **compact signed context representation** answer **exact phrase-count difference** queries
more efficiently than recomputing affected windows independently, with cancellation done
**before** query evaluation and work shared across phrase lengths?

Contract: for every phrase `P` with `1 <= |P| <= L`, return the exact signed difference
`C_new(P) - C_old(P)` of overlapping occurrence counts, including zero. No coordinates, no
ranking, no spans, no approximation.

## The answer in one line

**KILL.** The representation is compact — the recorded correction-symbol counter is 83.0%
lower than the signed-trie controls and 54.6% fewer bytes than the conventional signed prefix
trie — but it is larger in bytes than the path-compressed radix trie (+16.8%) and slower at
128 queries: 0.511x pooled and 0.389x median amortized cost against that control, and 0.177x
against direct counting. The second committed-text family could not be collected, so G8
evidence collection is **INCOMPLETE**; the positive hypothesis is **NOT ESTABLISHED**; the
research continuation decision is **KILL**.

`decision.md` carries the gate table and the only permitted wording. `corrected-analysis.json`
carries the corrected arithmetic and the SHA-256 of the unchanged frozen CSV.
`CORRECTIONS.md` maps every repair to its file and line.

## Status summary

| item | status |
|---|---|
| G1 originality | PROVISIONAL |
| G2 exactness | supported by the proof and the recorded tests; execution not independently repeated |
| G3 structural property | proof repaired in this revision (`S <= 3A + 4(L-1)`, a size bound) |
| G4 serialized bytes | FAIL against the corrected selected control E2 |
| G5 construction symbols | narrower metric supported; accounting corrected |
| G6 amortized speed | FAIL (0.511x pooled, 0.389x median) |
| G7 adversarial exactness | supported; complexity qualified |
| G8 both committed-text families | INCOMPLETE |

## Files

| file | what it is |
|---|---|
| `protocol.json` | frozen contract, matrix, metrics, gates, analysis rules, amendments, post-run correction record |
| `prior-art.md` | six prior-art families, with citations, and the provisional originality verdict |
| `algorithm.md` | novelty statement (provisional), pseudocode, separate size and time complexity, limitations |
| `correctness-proof.md` | lemmas and theorem for exactness, the repaired size bound, boundary cases |
| `sbc.py` | the proposed algorithm (alignment verification, interval consolidation, signed blocks, weighted suffix automaton) |
| `oracle.py` | two independent brute-force counting implementations |
| `baselines.py` | arms A, B, C, D, E, E2 |
| `test_sbc.py` | the 1,950,750-distinct-test exhaustive sweep, supplementary sweeps, targeted tests |
| `benchmark.py` | the frozen Stage 2 harness, with the corrected `W(128)` computation |
| `analyze.py` | regenerates `results.json` (gates plus per-L, per-density and per-edit-type breakdowns) from `measurements.csv` |
| `corrected_analysis.py` | recomputes the corrected `W(128)`, gates and families from the frozen CSV |
| `corrected-analysis.json` | the corrected analysis artifact: CSV SHA-256, the erroneous column, corrected tables |
| `CORRECTIONS.md` | the repair record: B1–B8, each mapped to the file and line where it is fixed |
| `measurements.csv` | one row per instance and arm, **unchanged** from the frozen run |
| `results.json` | the frozen run's recorded aggregates; its derived `W(128)` figures are superseded by `corrected-analysis.json`. It carries no elapsed-time field |
| `environment.json` | interpreter, platform, frozen matrix |
| `input-manifest.json` | frozen rules plus file and commit identifiers for committed data |
| `claim-ledger.md` | every claim, its evidence, the counter qualifications, and what is refused |
| `decision.md` | the decision, the gate table, the corrected tables, the permitted wording |

**Missing logs.** The Stage 1 and Stage 2 raw logs are **not in this branch**.
`.gitignore` line 17 excludes `*.log`, so `exhaustive.log` (Stage 1) and `bench.log`
(Stage 2) were written locally during the run and were never committed. The evidence that
does exist is in the test assertions, in `measurements.csv` and in
`corrected-analysis.json`; the commands below regenerate the logs.

## Reproduction

```bash
cd research/cdg-rq-003

# Stage 1: exhaustive correctness (1,950,750 distinct tests, 5,852,250 API calls)
python3 -m unittest test_sbc -v

# Corrected analysis of the frozen CSV (does not rerun the benchmark)
python3 corrected_analysis.py

# Stage 2: the frozen matrix (~33 minutes wall clock, single host, no parallel jobs)
python3 -u benchmark.py --reps 5

# Stage 2 smoke run only (debug; not evidence)
python3 benchmark.py --limit 3 --reps 1 --out-dir /tmp/smoke
```

Stage 1's mandatory sweep is 255 sequences x 255 sequences x 30 phrases = 1,950,750 distinct
tests. The two supplementary sweeps re-test the same pairs and phrases under an empty
alignment and under `L = 8`; their calls are repeat calls, not new coverage. The campaign
totals are 3 x 1,950,750 = 5,852,250 API comparison calls over 1,950,750 distinct tests. Each
test asserts its own 1,950,750, so the total is arithmetic over author-reported assertions;
the reviewer did not re-execute the tests.

Do not overwrite `measurements.csv`. It is the frozen evidence, and
`corrected-analysis.py` refuses to run if its SHA-256 differs from
`19ae74c7eb3e41e26c38beae4695a5c7064530ec996b9484a8c05d1c9022ae83`.
Re-running `benchmark.py` writes new results; run it into a different directory if you only
want a fresh check.

## Pinned base

- commit `1e2f829ebe1905972258d2da5fcac18565fe992c`
- tree `aa02cc53d1a3c3f5abc5ad3b91c022bbb0c8d094`
- date 2026-12-07T23:18:16-05:00

The working checkout's HEAD is the merge of PR #159 into main; the local
`refs/remotes/origin/main` (`09a41f5`) is stale and is an ancestor of HEAD.

## Governance

Nothing under `cdg/`, `tests/`, `experiments/` or any other `research/` directory was
modified. `cdg.temporal` is imported read-only by arm B. The pull request stays open and
unmerged. No force-push, no history rewrite, no deleted evidence, no corpus change, no new
threshold. The measurements were not discarded: `measurements.csv` is byte-for-byte the file
the frozen run produced.
