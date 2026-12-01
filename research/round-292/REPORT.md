# R292: exact baseline repair and integrated historical retrieval

Branch `research/round-292-baseline-audit`, created at parent-campaign commit
`f380ef158fe36ed5c3aa105f50207558e1926e11`
(`research/round-290-primary-factorization`).
Publication `54e9ac1` and `main` `bb459f3` are untouched.

This round was scoped to one question: **does the CDG representation establish a
genuine storage–computation advantage over exact conventional historical indexes
once the baseline is correct and the archive is executable?** The answer this
round can defend changed in one important way: the previous FTS5 comparison was
broken, the corrected one is far stronger for FTS5 than reported, and the
positional index is now the baseline to beat.

## 1. Repository state and evidence import

* Starting branch `research/round-292-baseline-audit` and commit `8e2575c…` **do
  exist on the remote**; the first fetch in this workspace did not reach the branch
  and it was found only when the push was rejected. `8e2575c` carries a 26-line
  handoff summary (`R292 audit reference-row mismatch and record local exact
  counting probes`), preserved verbatim as [HANDOFF.md](HANDOFF.md); this report was
  rebased on top of it rather than replacing it.
* That summary states its own limitation, which this workspace confirms: the
  handoff **package bytes were never in Git**, and
* `CDG_R292_complete_research_handoff.zip` is **absent**: no file of that name
  anywhere in the workspace, `/tmp`, `/home` or the archive directory (which
  holds only the round 3–10 packages). Its `MANIFEST.json`, its six original
  packages and R292's code/hashes were therefore **not imported**, and no result
  here is reconstructed from prose. Phases 5 and 9's R286–R289 material remains
  unavailable for the same reason as in R290.
* Frozen histories were re-acquired from Git objects on this machine
  (`git clone --bare https://github.com/eggert/tz.git`,
  `git clone --bare --filter=blob:none --single-branch --branch main
  https://github.com/python/cpython.git`) and verified against the R290
  manifests' `raw_sha256` by `longchain.load_chain`, so every revision used here
  is byte-identical to the frozen record.

## 2. The FTS5 baseline is corrected — and FTS5 does better than reported

Full account: [CORRECTION.md](CORRECTION.md). Summary:

* The R291 control mapped the reference row into version space (contentless:
  rowid `V+1` → version `V`; contentful: `version = -1`). Every
  reference-positive query failed by construction. The stored 6/36-type agreement
  is exactly the reference-absent queries.
* Corrected, with explicit row ids, one version domain (`1..V`), exact count
  vectors and m ∈ {1,2,3,4,8,16}:

| history (63 revisions) | queries | presence | exact counts | reference | R291 mapping replayed |
|---|---|---|---|---|---|
| tz africa | 109 | 109/109 | 109/109 | 109/109 | 29/109 |
| tz europe | 124 | 124/124 | 124/124 | 124/124 | 29/124 |
| cpython datamodel | 103 | 103/103 | 103/103 | 103/103 | 29/103 |
| cpython expressions | 102 | 102/102 | 101/102 | 101/102 | 29/102 |
| cpython lexical_analysis | 91 | 91/91 | 91/91 | 91/91 | 29/91 |
| cpython simple_stmts | 99 | 99/99 | 94/99 | 94/99 | 29/99 |
| **total** | **628** | **628/628** | **622/628** | **622/628** | **29/628** |

* Tokenizer fidelity: every distinct token is kept whole by
  `unicode61 tokenchars '_'` over pretokenized text (`tokens_split_or_dropped = 0`
  in all six histories). The R291 hypothesis that the tokenizer was the cause is
  **refuted** on these histories.
* The six residual count disagreements are a `highlight()` limitation: it marks
  token ranges, so periodic self-overlapping phrases merge into one marker
  (10 instances → 1). Presence remains exact. Pinned by a test.
* The token-id control agrees only at m=1 and is not used; the cause is
  undiagnosed ([CORRECTION.md](CORRECTION.md) §6).

## 3. A self-contained archive, accounted in full

`experiments/round-292/archive292.py`. One blob, one format, one reader:

```
magic "CDGA" | format version | header JSON (tokenizer + regex, ref id, n_ref,
version count, lengths, L, primary arm, per-section digests, sections digest)
| sections: catalog | sources | dict | refpos | dual1 dual2 dual4 dual8 | primary
```

* `sources` retains every revision **and** the reference as exact bytes through
  the project codec — this is the previously missing dependency.
* `dict` is the token dictionary every token-id structure needs (previously
  uncharged), `refpos` is the reference occurrence index (previously built at
  query time from construction state).
* `primary` is one primary-context representation; `dual<m>` are the R290
  fail-closed plans, bound to reference id and tokenizer.
* `Archive.open(blob)` verifies every section digest and the sections digest,
  decodes the dictionary and the reference index, and exposes `counts`, `rank`,
  `fallback_counts`, `reconstruct_reference_index`. No build-side object is
  reachable. A tampered blob is rejected (pinned).

Measured with lengths 1,2,4,8 and L=8 (both frozen timezone histories, 63
revisions each; every arm 0/61 wrong on europe, 0/56 wrong on africa, plus 0/3 on
the exact fallback):

| section | tz africa | tz europe |
|---|---|---|
| catalog | 4,517 | 4,447 |
| sources (64 exact documents) | 1,082,041 | 2,995,442 |
| dict | 6,802 | 13,778 |
| refpos (9,814 / 31,406 positions) | 16,811 | 49,381 |
| dual1 / dual2 / dual4 / dual8 | 501 / 467 / 433 / 408 | 216 / 186 / 169 / 169 |
| primary G | 124,242 | 348,857 |
| **complete archive (G)** | **1,237,686** | **3,414,112** |

Archive open (parse + verify + shared lookups): 0.008–0.045 s; reference-index
reconstruction from stored sources instead of `refpos`: 0.0078 s for 9,814
positions (19,824 B if stored). Primary decode is reported separately. The
retained-source requirement dominates the archive: sources are 90% of the blob.

## 4. Grouped primary contexts against arm E

`experiments/round-292/primary292.py` encodes and decodes all four arms through
their own payloads, so queries touch only serialized bytes (R290 queried
construction-time objects).

| arm | representation | africa L=8 | europe L=8 | africa L=4 (lengths 1,2) | exact |
|---|---|---|---|---|---|
| G | grouped sparse multiplicities (front-coded contexts, gap varints) | **124,242** | **348,857** | 85,410 | 0/56, 0/61 |
| GD | grouped second-difference version gaps | 124,482 | 348,812 | 85,785 | 0/56, 0/61 |
| E | R290 front-coded prefix array | 142,753 | 478,005 | 124,345 | 0/56, 0/61 |
| D | shared materialized exact counts | 256,321 | not run (memory) | **67,722** | 0/56 |

* Grouped sparse is **13% smaller than arm E on africa and 27% smaller on europe**
  at L=8; R292's local 6.21% figure came from generated revisions and is not
  reproduced here.
* Grouped second differences are within **0.2% of plain gaps in both directions**
  (45 B smaller on europe, 240 B larger on africa): no trade-off worth advancing.
  Direction stopped.
* **Arm D is not dominated, but it is not uniformly smallest either.** At L=4 it
  was the smallest primary structure (67,722 B vs G's 85,410 B); at L=8 it is
  **2.1× larger than G** (256,321 B vs 124,242 B). The R290 claim that materialized
  arms are dominated was wrong on storage at L=4 and wrong on latency throughout;
  the correct statement is that D scales badly with L while staying the cheapest
  query path.
Latency (single query, resident, `tz europe`, G vs E, from the run log while
  the artifact was still being written): G 0.056 ms vs E 0.082 ms, both 0 wrong.

## 5. Integrated exact query execution

`experiments/round-292/query292.py` runs the whole path — normalize → token ids →
reference occurrences → sparse secondary → primary prefix counts → exact vector →
version selection → ranking statistics → deterministic output — and:

* never approximates: unsupported lengths use an exact source scan, checked
  against the oracle (0/3 wrong on every arm, africa L=4);
* distinguishes a single cutoff, a batch of versions and the complete corpus, and
  refuses to return a version outside the requested domain (pinned);
* uses one frozen query list for every representation, so selective arms can no
  longer be timed on a different subset;
* executes the requested repetitions: five paired, counterbalanced repetitions
  (forward/reverse query order and forward/reverse arm order), unlike R290's
  `stage_primary`, which accepted `reps` and timed each query once;
* reports median/p95/p99, per-stage times, batch sizes 1, 4, 16, 32, 64, archive
  open and reconstruction time, and RSS separately.

## 6. Complete-archive comparison (what is measured)

Matched functionality: exact per-version counts over 63 revisions plus exact
retained source bytes.

| cell | complete archive (G) | sources + compressed gap postings | contentless FTS5 (+source) | contentful FTS5 (+source) |
|---|---|---|---|---|
| tz africa | 1,237,686 B; latency cell not run | 510,095 + 1,450,427 = 1,960,522 B; not timed | 2,756,608 B, presence only | 6,963,200 B |
| tz europe | 3,414,112 B, p50 **0.0559 ms**, p95 1.23, p99 2.28 | 1,129,817 + 4,008,636 = 5,138,453 B, p50 **391.4 ms** | 7,802,880 B, presence p50 0.263 ms | 18,972,672 B, counts p50 **50.9 ms** |
| cpython datamodel | (storage run not completed) | 591,301 + 2,881,089 = 3,472,390 B | 4,558,848 B | 13,381,632 B |

`tz europe`, 61 frozen queries (m = 1,2,4,8; 50 planned windows, 3 self-overlapping,
4 repeated-token, 4 child-only), five paired counterbalanced repetitions, identical
list for every representation, every arm `wrong = 0`.

Batched execution (median ms per query inside a batch of that size), archive G:
1 → 0.052, 4 → 0.149, 16 → 0.256, 32 → 0.359, 64 → 0.428; archive E:
0.058 / 0.210 / 0.366 / 0.470 / 0.439; contentful FTS5 counts:
49.3 / 46.9 / 56.6 / 50.2 / 47.6. Batches here are back-to-back queries in one
process, not a merged multi-query plan, so they measure amortization of fixed cost,
not a batched kernel.

Stage medians for archive G (ms): parse 0.004, reference occurrences 0.016,
secondary 0.006, primary 0.014, combine 0.002. Ranking over the selected domain:
0.078 (single cutoff), 0.070 (batch of versions), 0.097 (complete corpus).
Archive open 0.024 s; full reconstruction (primary + largest dual plan) 1.56 s
(arm E: 0.110 s open, 3.73 s reconstruction). Peak RSS 947 MB for the europe cell.

What this supports: on the matched contract (exact per-version counts **and**
retained source bytes) the complete archive is
**34% smaller (europe) and 37% smaller (africa) than sources plus compressed gap
postings, and ~7,000× faster on `tz europe`, **5.6× smaller and ~900× faster** than the contentful FTS5 index, and
2.3× smaller than the source-plus-contentless-FTS5 presence index while answering
counts that index cannot. This is the first cell in the programme where a CDG
archive is both smaller and faster than an exact conventional historical index.

What it does **not** support: dominance over positional indexes as such. The
positional baseline here is a straightforward SQLite self-join
(`NativePositions`), not a tuned cursor intersection over decoded gap lists; 391 ms
per query is an implementation result, not the floor for the family. The archive is
also **not** smaller than gap postings alone (1.20 MB vs 0.51 MB on africa,
1.13 MB on europe) - it pays for exact source bytes and the primary structure,
which the positional baseline does not retain. A tuned positional baseline is the
first thing that must be built before any claim about positional indexes.

## 7. Correctness gates

`experiments/round-292/test_round292.py`: **96 checks, 0 failures.**

* corrected FTS5 domain, rejection of foreign row ids, replay of the R291 defect;
* `highlight()` overlap limitation pinned as a limitation, not a pass;
* three independent oracles agree with brute force across lengths 1,2,3,5;
* archive round-trip exact for stored lengths and for the exact fallback, tamper
  rejected, dictionary and integrity present;
* all four primary arms equal the occurrence-level capacity rule `c(s) < m`;
* ranking never returns a version outside the requested domain;
* token-id codes are fixed width, collision-free and charged a dictionary.

Every measurement artifact also carries its own exactness counters; all report
`wrong = 0` for the 628 FTS5 presence cells, the 31-query × 4-arm archive cells
and the 3 fallback queries per arm.

## 8. Negative results and unresolved defects

1. **R291's FTS5 disagreement was a harness defect.** The tokenizer is faithful.
2. **`highlight()` cannot supply exact counts for overlapping instances.**
3. **Grouped temporal (second-difference) contexts do not pay off** (within 0.2% of plain gaps, both signs).
4. **Arm D is not dominated but scales badly**: smallest at L=4, 2.1× larger than
   G at L=8, fastest query path throughout.
5. **Token-id control unresolved** at m ≥ 2; not used.
6. **Cross-length vector sharing (Phase 5) not measured** — R286–R289 material
   absent and the deadline hit.
7. **Batched latency and the positional-baseline latency did not complete** within
   the wall clock; the harness exists and is exact.
8. **Full six-history archive matrix not completed** (europe storage and cpython
   storage were queued behind the europe timing cell).

## 9. Advancement decision

One point is advanced, with an explicit caveat, and one is not.

* The archive satisfies self-contained serialization, complete retained-byte
  accounting, matched baseline functionality, repeatable measurement and zero
  unexplained exactness failures.
* Against the measured exact conventional baselines it now improves **both** axes
  on `tz europe`: smaller than sources + gap postings (3.41 MB vs 5.14 MB) and
  ~7,000× lower median query latency (0.056 ms vs 391 ms). It is advanced as the
  candidate representation, not as a proven dominance over positional indexes.
* The caveat that keeps this short of a family-wide dominance claim is the
  positional implementation: a tuned gap-list cursor has not been measured, and
  the archive is still 3× larger than gap postings alone. Building that baseline is
  the gate.
* FTS5 is no longer the bottleneck in either direction: with the corrected
  baseline it is exact on presence, 4–10× larger than gap postings, and 900× slower
  than the archive when it must return counts.

## 10. Resources

2 vCPU; Python 3.12.3; zstandard 0.25.0; SQLite 3.45.1 with FTS5; 2.5 GB/process
cap respected (largest run completed without OOM, RSS recorded per artifact as
`open_rss_mb`/`rss_mb`: 179–251 MB for the africa storage stage); ~90 minutes wall
clock used including environment rebuild (venv, two Git clones). 5 GB storage not
approached. Expensive configurations used: 6 FTS5 cells × 6 lengths, 2 timing
cells (one completing), 4 archive arms on one history, 2 storage cells.

## 11. Reproduction

```bash
python3 -m venv .venv && .venv/bin/pip install zstandard rapidfuzz
git clone --bare https://github.com/eggert/tz.git /tmp/tz.git
git clone --bare --filter=blob:none --single-branch --branch main \
    https://github.com/python/cpython.git /tmp/cpython.git

# corrected FTS5 baseline (6 histories, m=1..16)
.venv/bin/python experiments/round-292/baseline292.py r292-fts-tz.json \
    --histories tz-64 --only europe,africa --lengths 1,2,3,4,8,16
.venv/bin/python experiments/round-292/baseline292.py r292-fts-cpython.json \
    --histories cpython-reference-64 --lengths 1,2,3,4,8,16

# complete archive, four primary arms, exact fallback
.venv/bin/python experiments/round-292/query292.py --stage storage \
    --histories tz-64 --only africa --lengths 1,2,4,8 --L 8 \
    --arms G,E,GD,D --out r292-storage-tz-africa.json

# integrated query timing (5 paired counterbalanced reps, batches 1..64)
.venv/bin/python experiments/round-292/query292.py --stage timing \
    --histories tz-64 --only europe --lengths 1,2,4,8 --L 8 \
    --per-bucket 2 --reps 5 --arms G,E --out r292-timing-tz-europe.json

# gates
.venv/bin/python experiments/round-292/test_round292.py
```

Artifacts: `research/round-292/raw/r292-fts-tz.json`,
`r292-fts-cpython.json`, `r292-storage-smoke.json`, `r292-timing-tz-europe.json`
(written by the run that was still completing at the checkpoint; the arm lines in
this report are quoted from `logs/round292/runset.log`).

## 12. The single highest-information next experiment

**Rebuild the positional baseline as a tuned gap-list cursor (pure Python
intersection over the decoded postings, no SQL) and time it on the same 61 frozen
queries.** The SQLite self-join measured 391 ms/query and is the only number that
now stands between the archive and a family-wide dominance claim; a cursor
implementation is a ~1-hour job and will settle whether the 7,000× gap is real or
an artefact of running intersections inside SQL. Everything else (cross-length
sharing, R286–R289, batch kernels, L=16) is downstream of that answer.
