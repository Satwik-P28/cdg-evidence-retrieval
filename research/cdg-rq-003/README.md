# CDG-RQ-003 — exact temporal phrase-count differences via alignment-aware signed boundary cancellation

One algorithm, one kill gate. This directory holds the whole campaign: the frozen
protocol, the prior-art analysis, the algorithm and its proof outline, the code, the
exhaustive correctness sweep, the bounded Stage 2 experiment, and the decision.

The line is deliberately narrow. It does not reopen the closed co-access layout
direction, the CDG-RQ-002 stage 0, learned representation selectors, conventional
deduplication, extra codec combinations, or larger repetitions of historical
experiments.

## The question

Given two token sequences that are revisions of one document, plus a verified
alignment, can a **compact signed context representation** answer **exact
phrase-count difference** queries more efficiently than recomputing affected windows
independently, with cancellation done **before** query evaluation and work shared
across phrase lengths?

Contract: for every phrase `P` with `1 <= |P| <= L`, return the exact signed
difference `C_new(P) - C_old(P)` of overlapping occurrence counts, including zero.
No coordinates, no ranking, no spans, no approximation.

## The answer in one line

**KILL.** The mechanism is exact and its correction representation is 54.6% smaller in bytes
and 83.0% fewer materialized symbols than a conventional signed prefix trie, but it is
*slower* at 128 queries: 0.635x pooled amortized cost, 0.50x median per instance, and no
phrase-length or density slice reaches the pre-registered 1.25x. The second committed-text
family could not be collected at the pinned commit. `decision.md` carries the gate table;
`results.json` carries the numbers that produced it.

## Files

| file | what it is |
|---|---|
| `protocol.json` | frozen contract, matrix, metrics, gates, analysis rules, amendments |
| `prior-art.md` | six prior-art families, with citations, and the closest prior art |
| `algorithm.md` | novelty statement, pseudocode, complexity, proven size bound, limitations |
| `correctness-proof.md` | lemmas and theorem for exactness, plus boundary cases |
| `sbc.py` | the proposed algorithm (alignment verification, interval consolidation, signed blocks, weighted suffix automaton) |
| `oracle.py` | two independent brute-force counting implementations |
| `baselines.py` | arms A, B, C, D, E, E2 |
| `test_sbc.py` | the 1,950,750-comparison exhaustive sweep, supplementary sweeps, targeted tests |
| `benchmark.py` | the frozen Stage 2 harness |
| `analyze.py` | regenerates `results.json` (gates plus per-L, per-density and per-edit-type breakdowns) from `measurements.csv` |
| `exhaustive.log` | raw Stage 1 test log |
| `bench.log` | raw Stage 2 run log |
| `measurements.csv` | one row per instance and arm |
| `results.json` | pooled aggregates, gate evaluation, family breakdown |
| `environment.json` | interpreter, platform, frozen matrix |
| `input-manifest.json` | frozen rules plus file and commit identifiers for committed data |
| `claim-ledger.md` | every claim, its evidence, and what is not claimed |
| `decision.md` | PASS / KILL / INCOMPLETE with the gate table |

## Reproduction

```bash
cd research/cdg-rq-003

# Stage 1: exhaustive correctness (5,851,250 comparisons across three sweeps)
python3 -m unittest test_sbc -v

# Stage 2: the frozen matrix (~30 minutes, single host, no parallel jobs)
python3 -u benchmark.py --reps 5

# Stage 2 smoke run only (debug; not evidence)
python3 benchmark.py --limit 3 --reps 1 --out-dir /tmp/smoke
```

Stage 1's mandatory sweep is 255 sequences x 255 sequences x 30 phrases =
1,950,750 comparisons against `oracle.py`. The two supplementary sweeps add the same
number again each: one with an empty alignment, one with `L = 8`.

## Pinned base

- commit `1e2f829ebe1905972258d2da5fcac18565fe992c`
- tree `aa02cc53d1a3c3f5abc5ad3b91c022bbb0c8d094`
- date 2026-12-07T23:18:16-05:00

The working checkout's HEAD is the merge of PR #159 into main; the local
`refs/remotes/origin/main` (`09a41f5`) is stale and is an ancestor of HEAD.
Nothing under `cdg/`, `tests/`, `experiments/` or `research/` outside this directory
was modified. `cdg.temporal.SharedIndex` is imported read-only by arm B.

## Scope that is explicitly out of bounds

No corpus download, no new paid resources, no scheduled workflows, no force-push, no
history rewrite, no rebase of `main`, no production behaviour change, no merge of the
pull request. The PR stays open for independent review of the diff.
