# PROTOCOL.md — R240 external baseline reproduction, independent verification and prospective generalization

Status: **FROZEN before measurement.** Frozen 2026-11-30, before any R240 measurement
process was started. Base commit `03257b6c35f94230c39a81a730dd383ebf52dfd8`
(`research/round-238-deadline-repro`), work branch
`research/round-240-external-baseline-verification`, round number **240** (no round
239 exists in the repository).

Any change to this document after freeze is an **amendment** appended to §12 with a
date, the reason, and whether it was written before or after the affected
measurement was observed. Amendments that were written after seeing an outcome are
labelled `POST-HOC` and every affected number is reported as exploratory.

Nothing in this protocol replaces an earlier round. Historical result files are
append-only evidence: R240 writes new files and never edits a committed result.

---

## 1. Research hypotheses

Each hypothesis states what would falsify it. A hypothesis that is not tested in
R240 is listed in §11 as outstanding rather than quietly dropped.

| id | hypothesis | falsifier |
|---|---|---|
| H1 | The published TimIR implementation reproduces the historical ranking it documents (ordered result lists at a cutoff), and its own committed result is exactly reproducible from the pinned source. | Any ordered-list mismatch on the pinned pin that is not attributable to a documented nondeterminism, or a build/run failure that the R140 record claims succeeded. |
| H2 | A *tuned* WikECD frontier exists that is materially smaller than the two settings R135 measured, so R135's "almost entirely literal anchors" outcome is a property of the default heuristic budget, not of WikECD. | No configuration in the declared grid produces non-literal partitions on any corpus, or the best tuned WikECD configuration is not smaller than R135's `wiki_default` artifact on the same corpus. |
| H3 | On matched, fully charged complete-archive bytes, native Git packfiles at some declared depth/window/level combination are smaller than the frozen CDG bounded policy, and CDG's worst-case reconstruction work is lower at every such point. | A pack configuration that is both smaller *and* has lower worst-case decoded amplification than CDG on the same corpus, or a corpus where CDG is smaller than every pack configuration. |
| H4 | The frozen CDG policy at its published `(2.5 decoded, 1.5 activated)` budget lies on the measured storage/work Pareto frontier of the generalized budget family, i.e. no other evaluated budget cell is at least as small and at least as cheap. | A cell that strictly dominates `(2.5, 1.5)` on all reported objectives on at least one corpus. |
| H5 | A separately written reference implementation, sharing no CDG ranking, ledger, quotient, reconstruction, selection or receipt code, agrees with the production system on rank order, document frequency, score sign, tie order and source bytes for externally generated fixtures. | Any disagreement on a fixture that is not explained by a documented semantic difference between the two engines. |
| H6 | The production comparison path **fails closed**: every one of the declared corruptions is detected by the actual comparator/verification function, not by a test-local assertion. | Any corruption that the production path accepts, or a control that cannot be shown to invoke the production path. |
| H7 | The frozen CDG policy generalizes: applied unchanged to previously unused corpora it still reconstructs every revision exactly, is still smaller than matched independent snapshots, and its measured worst-case decoded ratio stays within the published one-hop bound. | A new corpus where reconstruction is inexact, the archive is larger than the matched snapshot control, or the worst-case ratio exceeds the analytic bound. |
| H8 | The archive's correctness and storage results are reproducible outside the original working tree, from a fresh extraction with fresh dependency installation and source compilation. | A check that passes in-tree and fails from the extracted copy, or a required step that only works with inherited state. |

## 2. Non-goals

* No claim of superiority over TimIR, WikECD or Git as complete systems on
  functionality that would have to be added to them (source archival, provenance,
  receipts). Such configurations are labelled **experimental compositions**.
* No claim about answer quality, hallucination, semantic relevance or user
  satisfaction. No LLM is invoked anywhere in R240.
* No cold-cache, page-fault or physical-device IO claim. `POSIX_FADV_DONTNEED` is
  advisory and is never described as guaranteeing a cold cache.
* No approximation guarantee for any greedy policy, and no claim that a finite
  exact-optimization grid implies a general ratio.
* No human-independent-reproduction claim. Automated re-execution by the same
  tooling is not human reproduction.

## 3. External baselines: implementations, versions, pins, licences

| baseline | implementation used | version / pin | licence | availability in R240 environment |
|---|---|---|---|---|
| TimIR | `MoritzStaudinger/TimIR` (Java, Lucene 8.4.1, MonetDB) | commit `90df24ba022f18280c30ffcf68fcbd0f4b7685a6`; paper DOI `10.1007/978-3-031-88717-8_34` (ECIR 2025) and its SIGIR-AP 2024 predecessor | upstream repository licence (see `third_party` notices; not redistributed) | Java/Maven installed from upstream distribution in R240; **MonetDB server not available** — see §11 |
| WikECD | PyPI package `wikecd==0.1.1`, module `WikECD` | `0.1.1`, resolved transitive closure recorded in `research/round-240/raw/wikecd-pip-freeze.txt` | package licence as published on PyPI; not redistributed | installed in an isolated interpreter (`/tmp/venv-baselines`), **executed** |
| Git packfiles | `git` 2.43.0 (`git repack -adf --depth --window --no-reuse-delta`) | git version recorded per run | GPL-2.0 | **executed** |
| VCDIFF | `xdelta3` built from upstream source at the version recorded in the run manifest | see `research/round-240/raw/xdelta3-version.txt` | GPL-2.0 | executed if the source build succeeds, otherwise reported as not executed |
| Zstandard | `zstandard` 0.25.0 (Python binding to libzstd) and the `zstd` CLI | recorded per run | BSD-3-Clause | **executed** |
| content-addressed dedup | reference implementation written for R240 (`sha256` chunk keys) | in-repo | in-repo | **executed** |
| content-defined chunking | reference implementation written for R240 (rolling-hash boundary, parameters frozen in §5) | in-repo | in-repo | **executed** |
| fixed-interval checkpoints | reference implementation written for R240 | in-repo | in-repo | **executed** |
| dataset versioning (optimization framing) | Principles of Dataset Versioning (VLDB 2015), DOI `10.14778/2824032.2824034` | conceptual baseline only; no implementation obtained | — | not executed; cited as the origin of the storage-vs-recreation trade-off |
| constrained version storage | Guo et al., constrained version-storage optimization | conceptual baseline only | — | not executed |
| version-aware positional compression | He & Suel, SIGIR 2017 | conceptual baseline only | — | not executed |

Where a paper-level baseline has no obtainable implementation, the paper says so and
does not substitute a weaker method silently. Conceptual-only baselines are never
counted as measured.

## 4. Corpus selection rules

All corpora are public Git histories or public API histories, pinned by commit or
revision id, selected by the **frozen R129/R132 rule**: last *W* first-parent
path-touch commits at the pin, salted-SHA256 cohort of *C* baseline paths from the
earliest commit's tree, paths missing from any observed snapshot excluded and
counted. No rule is tuned per corpus. Selection is deterministic and is asserted from
the manifest digest before any outcome is measured.

### 4.1 Reused corpora (measurement, not generalization)

| cohort | repository | pin | pathspec | W / C | licence |
|---|---|---|---:|---:|---|
| `cpython` | `python/cpython` | `60403a5409ff2c3f3b07dd2ca91a7a3e096839c7` | `Doc/library` | 400 / 80 | PSF |
| `bips` | `bitcoin/bips` | `0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814` | `bip-*.mediawiki`, `bip-*.md` | 400 / 80 | per-document |
| `flaskdocs` | `pallets/flask` | `49943b5a94413a530761350f04e896f76e8d620e` | `docs/`, `.rst` | 400 / 60 | BSD-3-Clause |
| `gitdocs` | `git/git` | `777489f9e09c8d0dd6b12f9d90de6376330577a2` | `Documentation` | 800 / 160 | GPL-2.0 |

Their manifest digests are the frozen ones in `validation/cohort_manifest.json`
and are re-asserted before R240 uses them. A mismatch aborts the arm.

### 4.2 Native Wikipedia revision histories (WikECD's own corpus family)

Ten English Wikipedia articles frozen by title, newest 100 main-slot revisions each,
fetched through `action=query&prop=revisions` with an enumerated parameter set. The
title list, depth and parameter set are frozen in `experiments/round-240/fetch_wikipedia.py`
before any compression was run. Text stays outside version control (CC BY-SA); only
per-article revision counts and SHA-256 digests are committed. An article that
returns fewer than 10 revisions (e.g. a redirect) is reported with its actual count
and excluded from the tuned frontier if it cannot support a dev/eval split.

### 4.3 Prospective generalization corpora (previously unused)

Verified absent from every earlier round by searching the repository at the R238 head
for the repository name, pathspec and cohort name (`research/round-240/raw/corpus-novelty.txt`).

| cohort | repository | pin (frozen before outcome inspection) | pathspec | W / C | licence |
|---|---|---|---:|---:|---|
| `numpydocs` | `numpy/numpy` | `483470dbe09da4e36e58b2e93f179193d7eec6f3` | `doc/source` | 400 / 80 | BSD-3-Clause |
| `pgsqldocs` | `postgres/postgres` | `e6671a7489e933d5e8a5e0380a9e4fb0602d9141` | `doc/src/sgml` | 400 / 80 | PostgreSQL licence |
| `rustbook` | `rust-lang/book` | `c976903459e37407cfa6964530ea3469957b3549` | `src` | 400 / 60 | MIT/Apache-2.0 |

Pins were resolved by clone before any measurement and are recorded in
`corpora/resolved-pins.txt`. No parameter, threshold or selection rule is changed for
these corpora: the frozen policy and the frozen collector run unmodified.

## 5. Parameter grids (frozen before measurement)

### 5.1 WikECD (`experiments/round-240/wikecd_frontier.py`)

`compress_article(title, revisions, time_budget, solver=, strategy=, eps=, max_states=)`.
Declared grid — 4 solvers × 4 budgets = **16 cells per corpus**, of which at least 12
must be valid on every corpus for the cell set to count:

* `solver ∈ {heuristic, exact}`, `strategy ∈ {auto, greedy, fptas, sparse}`
  (`strategy` is ignored by the exact DP path, so `exact` is measured once per budget
  and the two solvers together yield 5 distinct effective policies per budget);
* `time_budget ∈ {None (upstream default = n²), 2n², 8n², 32n²}` where `n` is the
  number of revisions in the article;
* `eps = 0.1`, `max_states = 100000` (upstream defaults, unchanged).

Development/evaluation split: **odd-indexed articles are development, even-indexed are
evaluation**, assigned by sorted article order *before* any measurement. The best
configuration per corpus is chosen on the development partition by serialized artifact
bytes subject to exact reconstruction, then evaluated once on the evaluation partition.
Tuning is frozen in `research/round-240/raw/wikecd-tuning.json` before the evaluation
partition is measured.

### 5.2 Git packfiles (`experiments/round-240/external_codecs.py`)

* `depth ∈ {1, 2, 4, 8, 16, 50}`
* `window ∈ {10, 50, 250}`
* `compression level ∈ {1, 6, 9}` (`core.compression` / `pack.compression`)
* two availability regimes: **offline** (`repack -adf`, future revisions visible) and
  **causal** (delta only against objects already in the archive; implemented by
  repacking prefixes and charging the incremental bytes, documented as an
  approximation of `git repack` under a causal horizon — it is *not* identical to
  `fetch --depth` in a real server and is labelled as such).

All 6×3×3 = 54 offline cells are measured; causal arms at `window ∈ {10, 250}` ×
`depth ∈ {1, 8, 50}` × level 6.

### 5.3 Other codecs

* xdelta3: previous-revision reference, periodic checkpoint (`k ∈ {1, 5, 20}`),
  greedy byte-budget anchor selection (`budget ∈ {0.25, 0.5, 1.0} × snapshot bytes`).
* Zstandard: per-revision snapshots (level 6, 19); one shared dictionary per corpus,
  trained on the development split only, dictionary bytes charged in full; a
  dictionary trained on the evaluation split is measured and labelled **oracle**.
* Content-addressed dedup: 16 KiB fixed chunks, SHA-256 keys, chunk store + index charged.
* Content-defined chunking: 8 KiB average, min 2 KiB, max 32 KiB, gear-style rolling
  hash with a frozen 64-bit mask; chunk store + index charged.
* Fixed-interval checkpoints: checkpoint every `k ∈ {1, 2, 4, 8}` revisions plus
  per-revision delta against the last checkpoint, `zstd` level 6.

Every arm is charged its complete persistent bytes: payload, index, dictionary,
metadata, offset tables and (where the arm claims it) provenance.

### 5.4 CDG reconstruction-budget frontier (`experiments/round-240/budget_frontier.py`)

* decoded-source budget `α ∈ {1.0, 1.5, 2.0, 2.5, 3.0, 4.0}`
* compressed-activation budget `β ∈ {1.0, 1.25, 1.5, 2.0}`
* 24 cells per corpus, frozen candidate count `k = 4`, frozen frame ratio `0.8`,
  frozen tie-break (smallest delta, then newest anchor), identical index and receipts.

Exact integer admission: `10000·(|b| + |x|) ≤ α_bp·|x|` and
`10000·(|F(b)| + |D(x|b)|) ≤ β_bp·|F(x)|` with `α_bp, β_bp ∈ ℤ`, so no floating-point
comparison can change an admission decision.

The published cell `(α, β) = (2.5, 1.5)` is the **regression control**: it must
reproduce the frozen writer's payload bytes, depth histogram and per-revision parent
assignment exactly, or the generalized module is not trusted and no other cell is
reported.

## 6. Metrics

Primary (storage): complete retained archive bytes, i.e. every byte of every file the
archive needs after finalization (`VACUUM` for SQLite, sidecar/dictionary/index charged
in full), reported next to the matched snapshot control on the same schema.

Primary (work): worst-case logical decoded-source ratio over requests, and
logical decoded-source amplification per corpus. Definitions are fixed as:

* CDG — decoded bytes = bytes of the anchor frame plus the requested delta frame that
  the decoder reads (already the frozen definition in R129/R151).
* WikECD — decoded bytes = UTF-8 bytes of the anchor text plus UTF-8 bytes of every
  `ndiff` line the reconstruction actually replays; **actual decoder traffic**,
  instrumented by re-running the upstream reconstruction path, never a
  partition-prefix estimate.
* WikECD compressed activation = complete serialized artifact bytes of the touched
  article (a gzip JSON object is all-or-nothing); reported separately from JSON
  inflation, which is *not* decoder traffic and is reported only as a diagnostic.
* Git packfiles — decoded bytes = the reconstructed object plus every delta base the
  decoder materializes, plus pack entry headers, matching R134/R142's accounting.

Secondary: encoding latency, decode latency, peak RSS, exact-reconstruction status,
dependency depth, tie-order agreement, document-frequency agreement, receipt
verification, worst-case reconstruction work.

Every ratio is reported with its denominator and numerator in the raw JSON. No
"X% smaller" is reported without both absolute byte counts and the baseline identity.

## 7. Exclusion criteria

An arm is excluded from a comparison, and the exclusion is printed with its reason:

1. Upstream system unavailable in the environment (never replaced by a weaker
   substitute without a `DISCLOSED SUBSTITUTE` label);
2. corpus pin or manifest digest mismatch;
3. a configuration the upstream API rejects, or that cannot reconstruct exactly;
4. non-finite or negative measurement;
5. an arm that silently drops functionality the other arms retain (e.g. no positional
   index) — such an arm is reported in a *separate* table and never in the matched one.

An excluded arm stays in the raw JSON with its status. Nothing is deleted to improve
a summary.

## 8. Resource constraints and environment

Declared for this round: Ubuntu 24.04.5, Linux 7.0.0-38-generic x86_64, 2 vCPU,
3.9 GiB RAM, Python 3.12.3, SQLite 3.45.1, git 2.43.0. No Docker daemon, no MonetDB
server, no ARM64 host. Peak RSS is recorded with `resource.getrusage`. No more than
one measurement process runs at a time.

## 9. Correctness requirements (all must hold, per arm, or the arm fails)

1. Every reconstructed revision is byte-identical to its input, verified by SHA-256.
2. Both pointwise reconstruction constraints hold for every request.
3. Parent indices are in range, point backwards, and depth ≤ the arm's declared depth.
4. Receipt commitments recompute; a replay reissues the same ranks.
5. Historical ranking agrees with an independently rebuilt native oracle at every
   cutoff, with zero score error, zero tie-order difference and zero rank mismatch.
6. Complete retained storage is the post-finalization size of every file the arm needs.
7. A negative control on the comparator must fail for every declared corruption.

## 10. Statistical procedure

* Deterministic quantities (bytes, reconstruction, ranks, depths) are **not** treated
  as samples. They are exhaustive measurements, reported as exact integers, with no
  confidence interval and no p-value. Counting them as "n observations" is prohibited.
* Latency is environment-dependent. When latency is reported: ≥3 randomized,
  interleaved repetitions after reopen, paired by identical workload, reported as
  median and p95 with the sample count, and described as descriptive. No significance
  test is run on latency, and no latency claim survives a hardware change.
* For the small-instance exact optimization, the gap between the greedy policy and the
  exact optimum is reported per instance; the distribution over instances is reported
  as a range, not as an approximation guarantee.
* Any comparison that could be confounded by arm order uses randomized, counterbalanced
  order recorded in the raw JSON.

## 11. Declared limits of what R240 will be able to execute

Recorded before measurement so that a missing row cannot later be read as a pass:

* **TimIR full service** (ingestion + retrieval service) needs a MonetDB server. This
  environment has no Docker daemon and no MonetDB package; a source build is attempted
  and its outcome reported. The *component* gate (unmodified backend build + the
  pinned DAO scoring SQL on MonetDB + Lucene tokenization/norms) is what R140 executed
  in hosted CI, and R240 can only re-verify the build gate locally.
* **Native Wikipedia** histories are fetched at 100 revisions/article, which is much
  smaller than WikECD's published dump-scale evaluation. Scale is a stated limit.
* **Cross-environment**: a container build, ARM64 and a second distribution cannot run
  here. A second *software* environment (fresh interpreter, fresh compiled extensions,
  different compiler flags) and a hosted-runner workflow definition are what R240 can
  produce; a workflow definition that has not run is not a result.
* **Independent human reproduction** cannot be produced by an agent. Status is PENDING
  and stays PENDING until an unaffiliated human executes the artifact and writes their
  own report.

## 12. Amendments

### Amendment 1 — 2026-11-30, after the first Phase 4 pass, before the final Phase 10 documents

Recorded because the protocol's §5 grid could not be executed as written, and because
one baseline needed a disclosed composition. The timing matters and is stated plainly:
the exact-reference problem in item 1 was discovered *by looking at the first Phase 4
output*, which is a measurement. The correction was then fixed before re-running, it is
the more conservative option (it made CDG look no better, and on 65/65 cpython documents
exactly equal), and the superseded output is discarded rather than kept alongside. No
hypothesis was changed, and no acceptance threshold was moved.

1. **Exact optimisation restricted to small histories.** §5 asks for an exhaustive or
exact reference "for small histories". The DP originally written for this round encoded
the last four *revision* decisions as state, which is wrong: the frozen policy's
candidate set is the four most recent *anchor* revisions, which can reach further back
than four revisions. Rather than patch an exact method that was not exact, the reference
is an exhaustive enumeration over every legal assignment for documents with at most six
revisions (`EXACT_MAX_REVISIONS = 6`), and the report states how many documents that
covers (65 of 80 on cpython and bips, 5 of 80 on flaskdocs). Documents above the limit
are outside the exact reference and are not extrapolated.

2. **The pre-amendment DP output is preserved but not used.** Its first results showed
"negative gaps" (greedy beating the "optimum"), which is the signature of an inexact
reference, and those numbers are superseded. The current raw files carry only the
exhaustive results and their `scope` field.

3. **WikECD corrected-planner cells are labelled compositions.** §3 of the protocol asks
for a competitive WikECD frontier and for the R135 weakness to be corrected. Two things
were done: the published grid was run unmodified (24 upstream cells), and a
corrected-planner composition (16 cells, ids `c-*`/`cx-*`) was added. The composition
changes only partition selection; it is **not** upstream WikECD and every file that
contains it says so. It also produced no different outcome, because the rejection of
deltas happens inside the upstream compressor's value model, not in the planner.

4. **An additional disclosed composition was added for the WikECD comparison.** §3 asks
for a competitive frontier that includes configurations where the baseline wins. Because
all upstream cells collapse to a literal-only store, an adjacent-diff composition
("what a repaired value model could reach") was measured as well, is labelled
`hypothetical_adjacent_diff`, and is never reported as an upstream result. It is smaller
than CDG on every corpus and partition at 15–104× worst-case decoded work.

5. **`prefix_sha256` is out of scope for reference agreement.** §6 asks the reference to
reproduce the canonical receipt. The chain rule for `prefix_sha256` is not in the
published specification, so the reference cannot reproduce it and does not claim to;
agreement is required on every other field, and the gap is reported as a specification
defect.

6. **Phase 8 scope reduced by the environment, not by choice.** No Docker daemon, no
second distribution and no ARM64 host were available. Phase 8 therefore executes a
fresh-directory rebuild (no `.git`, no venv, no prebuilt extension) plus a second
toolchain build of the TimIR pin, and records the missing targets as not executed. A CI
workflow is written but **not** executed, and no conclusion is drawn from it.

7. **Phase 1 TimIR scope.** The service could not be started (no MariaDB, no MonetDB, no
Docker, no root). The protocol's allowed fallback is taken: the backend is compiled, the
576 comparisons are recounted from committed raw records, Lucene-side retained bytes are
measured in this environment, and the capability claims are read from the pinned source
with file and line. No full-service number is reported.

### Amendment 2 — 2026-11-30, after the reference and adversarial phases

1. The `nan_score` control exposed a genuine defect in the frozen `rank_replay.verify`
(NaN comparison is `False`, so NaN is accepted). The frozen module is **not** edited
post hoc; a hardened predicate `strict_verify` is added in `adversarial.py`, the control
is re-run against it, and the defect is reported as a defect in
`ADVERSARIAL_VALIDATION_REPORT.md` §2.

2. Partition-matched WikECD comparison was added (`wikecd_partition_cdg.py`) because
comparing a partition total against a whole-corpus total would have overstated CDG
roughly twofold. Both halves are archived separately; the halves are disjoint and do not
sum to the corpus total.
