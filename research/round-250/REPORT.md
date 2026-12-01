# R250: final evaluation, workload shift, and verdict

Parent `01a516f`. Protocol `research/round-248/PROTOCOL.md`. Raw results
`raw/main-ap.json`, `raw/timing-ap.json`, `raw/holdout-git.json` under
`research/round-248/`; measured by the same driver.

## 1. Verdict

**No.** Residue certificates combined with exact sparse postings and selective source
reconstruction do not improve the complete storage-versus-query-cost Pareto frontier
on this workload, and they are dominated on both axes by two exact baselines. The
acceptance conditions other than an improvement are met: zero incorrect exact outputs,
reproducible measurements, complete byte accounting and a matched-baseline comparison.

## 2. Mechanism responsible for the only improvement observed

The certificate is a bounded-size summary of a position set: `sum(M)` bits replaces a
per-posting position list whose cost grows with term frequency.  The effect is exactly
where the theory says it should be — dense postings:

| configuration | CDG positional payload | vs exact CDG |
|---|---:|---:|
| `cdg-exact-b128` | 609,787 B | — |
| `13+19`, K=8 | 520,093 B | −14.7% |
| `13+19`, byte-predicted rule | 487,838 B | −20.0% |
| `13`, K=8 | 497,789 B | −18.4% |

So the representation does what it claims *on positional bytes*.  The mechanism is
`tf × (payload per occurrence)` → `sum(M)/8` bytes, which wins precisely when a term
is frequent in a document, and the winning configuration is the one that switches to
masks earliest (`K=4`, or byte-prediction).

## 3. Why it does not survive the strongest baseline

Three independent reasons, each measurable in `raw/main-ap.json`.

**(a) The positional saving is smaller than what exact baselines already achieve.**
Gap varints store the same exact positions in 204,661 B — 2.4× *less* than the best
residue arm's 487,838 B — with zero fallback, because gap coding exploits the local
regularity that a residue mask throws away.

**(b) The saving is paid for with source reads.** The certificate arm cannot certify a
positive, so it decodes sources: 3.0–5.8 MB of serialized source and 7.0–13.7 MB of
decompressor output per 216-query plan, against zero for exact positional indexes. Its
complete archive is 1.18–1.29 MB against FTS5's 462,848 B and gap's 594,253 B.

**(c) It is slower.** Five paired, counterbalanced warm repetitions, AP, 216 queries:

| arm | median ms/query | min | max |
|---|---:|---:|---:|
| baseline-fts5-pos | **0.1751** | 0.0826 | 0.4210 |
| cdg-exact-b128 | 0.2314 | 0.2262 | 0.4271 |
| baseline-gap-varint | 0.7756 | 0.7027 | 0.8903 |
| baseline-freq-only | 4.5164 | 4.4730 | 5.9223 |
| cdg-13+19-b128-K8 | 5.4047 | 5.3261 | 6.1886 |

The certificate arm is 31× slower than FTS5 and 7× slower than gap. The cost is
dominated by whole-document Zstandard decoding plus Python tokenization in the
fallback path — 1,729 fallbacks for 216 queries, i.e. the certificate is too weak to
reject most surviving candidates, exactly as R247's fallback/precision ratio predicted.

So the frontier is: FTS5 (smallest, fastest) < gap varints (small, exact, 4.4× slower)
< CDG exact blocked (larger, 0.23 ms) < certificates (larger *and* slower). The
certificate arm occupies no point that is not dominated.

## 4. Workload shift

The holdout is a different corpus family — this repository's own commit history
(`raw/holdout-manifest.json`, 142 document versions, 132 evaluation queries under the
disjoint final salt `CDG-R250-final-v1|`).  Every arm is exactly correct there too
(17 arms, 0 mismatches), and the ordering is unchanged: gap 591,938 B and FTS5
483,328 B remain below `cdg-exact-b128` 1,299,464 B and every certificate arm
(1,125,049–1,237,090 B).  The best certificate arm on the holdout is
`cdg-13+19-b128-K4` at 1,125,049 B, still 90% above gap varints.  The conclusion
therefore survives the workload shift; only the margin of the certificate arm's
positional saving moves.

`baseline-adaptive-bitmap` explodes on both corpora (7.8 MB and 23.6 MB) because a
per-document bitmap costs `dl` bits for every posting regardless of its frequency; it
is recorded as a dominated configuration, not removed.

## 5. Did temporal certificate reuse contribute?

Yes, and it is the one clearly positive result in this round. On 868 AP version blobs:

| strategy | fraction of full-snapshot bytes | final-version read |
|---|---:|---:|
| `dedup` | 0.4471 | 211,935 B |
| `sparse` | 0.4628 | 216,301 B |
| `xor` | 0.4640 | 222,613 B |
| `checkpoints` k=4 | 0.5685 | 212,455 B |
| `full` | 1.0000 | 211,435 B |

Correction storage removes 53–55% of the certificate archive at a 1–5% increase in the
bytes a query must read.  The `dedup` advantage is partly an artifact of the corpus's
own content addressing, so the defensible claim is `sparse`/`xor` at ~46% of
independent snapshots.  See `research/round-249/REPORT.md`.

## 6. R246 indexed patch projection

Implemented, unit-tested and **never engaged** in the snapshot comparison: at a single
active revision the parent version of every document is outside the active set, so no
delta record can be formed and all source records are independent frames. The
projection arms are byte-identical to the non-projection arm. This is a negative result
about composing patch projection with a snapshot archive, and the projection code is
retained only because the temporal layout, where chains exist, is the configuration in
which it could be measured.

## 7. Resource envelope and deviations

Declared: 4 workers, 8 GB RAM, 5 GB new storage, 90 minutes, 40 configurations. The VM
provided **2 cores and 3 GB RAM** (recorded in every raw file). 24 configurations were
evaluated on AP, 21 on the stdlib pilot, 17 on the holdout, 5 timed — 24 distinct
configurations in total, inside the cap. The 90-minute wall-clock budget was
**exceeded**: harness defects consumed the margin, and the AP scale was held at 1,000
revisions rather than the full 10,009 cohort. The full cohort is acquirable — the
database hash matches the frozen cohort exactly — so this is a scale limitation, not a
data-availability one.

## 8. Limitations

* One host, warm in-process timings. **No cold-device I/O is claimed**; no cache-drop
  or page-fault measurement was attempted.
* AP at 1,000 revisions (183 articles), not 10,009. Effects that only appear with a
  larger vocabulary are not excluded.
* The holdout split is recorded but not prospectively registered.
* The FTS5 control's bytes read are not observable at page granularity; its activation
  is charged at row granularity and its archive at file size.
* The oracle and the `cdg-exact` arm share a kernel; FTS5 independently reproduces the
  oracle's counts on every query, which bounds but does not eliminate shared-kernel
  risk.
* `6` of R247's `13+19` claim — that a second modulus improves rejection at matched
  raw size — reproduces in R247 but not against `32` at K=8 on AP.

## 9. Reproduction

```sh
python3 -m venv .venv && .venv/bin/pip install rapidfuzz zstandard
.venv/bin/python experiments/round-248/test_core.py          # 13/13 pass
.venv/bin/python experiments/round-248/run.py repro
.venv/bin/python experiments/round-248/run.py pilot
.venv/bin/python experiments/round-248/run.py main     --ap-revisions 1000 --per-class 24
.venv/bin/python experiments/round-248/run.py temporal --ap-revisions 1000
.venv/bin/python experiments/round-248/run.py holdout  --git-commits 60 --per-class 12
.venv/bin/python experiments/round-248/run.py timing   --ap-revisions 1000 --per-class 16 --reps 5
```

AP acquisition: `python3 validation/acquire_ap.py` (needs `gdown`) or the equivalent
Google Drive `usercontent` fetch; the decompressed database must hash to
`005cf42b35f6b42700e16bf69d9a9e7cbd541d74faa0cd3b4c5b666e5c319e1e` before any number
in this report is meaningful.
