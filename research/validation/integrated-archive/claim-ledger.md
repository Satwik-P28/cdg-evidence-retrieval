# Claim–evidence ledger: integrated versioned evidence archive

Scope: the integrated archive claim family — complete archive storage reduction, exact source
reconstruction, historical rank and count parity, evidence-receipt correctness, recovery after
interrupted writes, bounded decode and dependency amplification, and query/ingestion performance.
Every entry below is derived from committed artifacts or from the implementation that produced them;
no experiment was executed for this ledger except the repository's own regression suite (see
`report.md` §5).

**Reconstruction status legend**

| Code | Meaning |
| --- | --- |
| **R** | Recomputed here from committed raw byte counts by `reconstruct.py`; result is arithmetic on the artifact. |
| **C** | Cross-checked against an independently produced artifact from another round (build identity). |
| **A** | Asserted by the original run and recorded as a count; **not** re-executed and not independently verifiable from the committed JSON. |
| **–** | Not available in this environment. |

Base commit for this ledger: `66642b93c674a4823bd8aff16134228c02399c85`
(main tree `c14ee065451b22a0d936b1fda98e72ff8386ee38`). All round artifacts and their
implementations entered the repository in `e420d47`. Rounds that name their own run head are
recorded in the table below; R152's own report names run `a933b49e` (Actions run 45881355795).

| Round | Artifact | Artifact commit | Run head named by the round |
| --- | --- | --- | --- |
| R129 / R130 | `experiments/round-129|130/results-*.json` | `e420d47` | not recorded |
| R142 (Git pack reference) | `experiments/round-142/results-74364.json` | `e420d47` | not recorded |
| R147 / R148 / R149 | `experiments/round-147|148|149/results-*.json` | `e420d47` | not recorded |
| R151 / R152 / R153 | `experiments/round-151|152|153/*` | `e420d47` | R152: `a933b49e` |
| R154 / R155 | `experiments/round-154|155/*` | `e420d47` | not recorded |
| R156 (Phase 0.1) | `research/rounds/round-156/report.md` | `66642b93` | not recorded |

Reading rule used throughout: **"archive" means the complete committed on-disk artifact**
(SQLite database after `VACUUM` plus the side frame pack where one exists). "Index-only" results
(R152, R154, R155) are always labelled as such and are never added to or compared with complete-archive
totals. Percentages are relative to the named comparator, not to raw source bytes.

---

## Summary

| # | Claim | Verdict | Grade |
| --- | --- | --- | --- |
| C1 | Integrated archive is 28.63% smaller than the same archive with a per-revision index (AP 74,364) | Sound as stated, but **99.35% of it is index deduplication** | R, C |
| C2 | Source-frame selection contributes materially to that result | **Rejected** — it contributes 0.65% of the effect | R, C |
| C3 | Exact source reconstruction and receipt checks pass with zero mismatches | Supported as *observed counts*; not re-executed | A |
| C4 | Quotient indexing is the faster query path | **Rejected** — it is 2.3% slower at the median than the optimized revision path | R |
| C5 | Complete archive is 43.16% / 37.02% smaller on CPython / BIPs | True **against the snapshot control only** | R |
| C6 | CDG wins storage against matched controls on authentic corpora | **Rejected as dominance** — survives only as a Pareto position | R |
| C7 | Quotient index generalises across corpora | **Rejected** — +45.11% on AP, **−1.50% (larger) on CLARK** | R |
| C8 | Fragment/posting compaction lowers archive storage | **Rejected** — 3 of 4 arms larger; the one positive costs 2.2× latency | R |
| C9 | Co-access-aware joint layout improves the objective | Already **rejected** by R156 (0.0042 pp) | – |
| C10 | The archive beats generic version control on storage | **Rejected** — a Git depth-1 pack is 2.47% smaller | R |
| C11 | Recovery after interrupted writes is exercised | Supported as 10 fault stages per policy; not re-executed | A |

**Consequence.** No formulation of the claim meets the §10 criterion (≥20% lower complete archive
storage against the strongest applicable matched storage incumbent on ≥2 authentic corpus families).
C1 is real but is a deduplication result on one corpus with 44.5% repeated content; C5's magnitudes
come from a depth-0 snapshot comparator that is not the strongest matched control; C6–C8 and C10 are
negative. The defensible residue is C1 scoped to its corpus and mechanism, plus the Pareto statement
in C6. See `report.md` for the disposition.

---

## C1 — Integrated complete-archive reduction (headline)

| Field | Value |
| --- | --- |
| Exact claim | An integrated versioned archive that keeps exact source bytes, a native positional index, revision identities and provenance receipts stores **28.63%** fewer bytes than the same archive indexing every revision. |
| Source commit | `e420d47` (implementation `experiments/round-151/joint_archive.py`, artifact `results-74364.json`) |
| Experiment / artifact | R151 four-arm 2×2 factorial: source-frame policy {bounded_anchor, marginal} × index policy {per-revision, quotient}. One build per arm, one runner, sequential. |
| Dataset manifest | AP cohort, 74,364 revisions, manifest `e12f3c397333e78a5ab3394dbb119bbab95985161e53dadf9eef71b6b5508319`. 41,282 distinct source contents (44.49% of revisions repeat an earlier blob). Small cohort 10,009 revisions, manifest `2788f97b…`. |
| Comparator | Arm A = bounded_anchor source frames + per-revision positional FTS5 (`docs` rowid = generation). **The comparator is the same code with one factor changed**, so tokenizer, query semantics, receipt format, ledger and durability assumptions are identical by construction. |
| Output contract | Exact original source bytes per revision; identical revision identities and generations; identical `cdg_token_count`/`cdg_count` tokenizer; exact overlapping phrase counts; equivalent historical snapshot selection (`active_stats`, `validity`); identical receipt format (`pv.FORMAT`) and chained rank ledger. |
| Measured effect | A = 220,334,630 B → D = 157,256,231 B. Δ = **−63,078,399 B = −28.6285%** (recomputed). Cohort 10,009: 30,525,461 → 21,829,535 = **−28.4875%**. |
| Independently reconstructed? | **Yes.** Every byte figure restated from committed totals; the 2×2 interaction is **exactly zero** (factors additive), and the quotient saving is **identical to the byte** under both source policies (−62,668,800 B). Cross-round: R151 arm A equals R148 `bounded_anchor` exactly (220,334,630) and R151 arm B payload equals R149 `marginal` payload exactly (51,804,679). |
| Independently reproduced? | **No.** Corpus, generated archives and the `cdgfts` extension are absent from this workspace; no archive was rebuilt. |
| Known confounders | (1) **Attribution**: 99.35% of the effect is the index factor, 0.65% the source-frame factor (see C2). (2) **Corpus**: AP chronology is synthetic (R151's own limitation list) and 44.49% of revisions are exact repeats — the saving is a function of that redundancy. (3) **Double storage**: all arms store the source twice, compressed in the frame pack and uncompressed as the FTS5 `docs.body`; the index factor removes the second copy for repeated revisions, so the headline partly measures an artefact of storing text in the index at all. (4) **Accounting**: R151 records only totals, payload and row counts — no per-table breakdown (`physical_table_bytes`), no query plans, unlike R152/R154/R155. (5) Single runner, arms built sequentially, no randomization. (6) 256 rank checks over 4 cutoffs, not a workload. |
| Relevant negative results | CLARK 1,161 revisions: quotient index is **1.50% larger** (R152). AP small cohort: same sign and similar magnitude, so the effect is stable across cohort size — but only on AP. On authentic corpora the source-frame layer is beaten by a depth-8 chain (C6) and by a Git pack (C10). |
| Closest prior art | Content-addressed deduplication (Git packfiles, CAS); index compression (Suel et al., WSDM 2006); repetitive-collection indexing (He, Zobel & Vines; universal indexes); native positional FTS5 itself. The quotient schema is a textbook content-addressed index over a versioned collection, not a new mechanism. CDG's own R150/R152 already measured the same factor at index-only scope. |
| Maximum defensible wording | "On an AP news corpus of 74,364 revisions in which 44.5% of revisions repeat an earlier source blob, replacing a per-revision positional index with an exact-content quotient index reduced the complete archive from 220,334,630 B to 157,256,231 B (−28.63%). Source payload was unchanged by the factor (52,029,958 B in both arms). The reduction is index deduplication of repeated content, not source compression, and it reversed sign on the one low-redundancy corpus tested." |

---

## C2 — Source-frame selection as a contributor

| Field | Value |
| --- | --- |
| Exact claim | Local marginal source-frame selection (`choose_marginal`) accounts for a material part of the integrated reduction. |
| Source commit | `e420d47` — `choose_marginal`, `append` in `experiments/round-151/joint_archive.py` |
| Experiment / artifact | R151 factor 2; R149 `marginal` vs `baseline` source-only; R148 `bounded_anchor` vs `snapshot`. |
| Dataset manifest | AP 74,364 (`e12f3c39…`); AP 10,009 (`2788f97b…`). |
| Comparator | `bounded_anchor` = the R147/R148 policy: choose among at most 4 prior anchors under the same gates; both arms share `frame_catalog` content-addressed frame reuse. |
| Output contract | Identical (same writer, same frames, same receipts); depth ≤ 1 and `2·activated ≤ 3·full`, `2·decoded ≤ 5·raw` are asserted for both arms. |
| Measured effect | Payload 52,029,958 → 51,804,679 (**−0.43%**); frames 45,715 → 41,535 (−4,180); archive 220,334,630 → 219,925,031 (**−0.186% of arm A**). Main effect **−409,599 B = −0.2167%**, i.e. **0.6493% of the headline effect**. Mean decode ratio 1.642834 → 1.337043; max decode ratio unchanged at 2.487654. |
| Independently reconstructed? | **Yes** (arithmetic; payload equality with R149 confirmed byte-for-byte). |
| Independently reproduced? | **No.** |
| Known confounders | Candidates are restricted to the last 4 literal anchors of the same article (no cross-article or cross-revision recipe search), so the measured effect bounds a *weaker* policy than the name "marginal selection" suggests. Four compressibility gates suppress candidates; the score function prefers catalog hits over size. |
| Relevant negative results | R130: on authentic Git histories a depth-8 predecessor chain is **1.11% (CPython) / 1.48% (BIPs) smaller** than bounded_anchor, and anchor8 is only 1.32%/1.44% larger. R142: a Git depth-1 pack is 2.47% smaller than the R147 archive on AP. R155: all fragment arms larger. |
| Closest prior art | Delta/patch chains in version control (Git pack deltas, xdelta/zstd patch-from); anchor-delta compression in R115; the R130 `prev*`/`anchor*` families are the project's own matched controls. |
| Maximum defensible wording | "Local marginal frame selection over at most four prior anchors reduced the compressed source payload by 0.43% and the complete archive by 0.19% relative to the bounded-anchor policy, while lowering mean decoded amplification from 1.643 to 1.337. It did not exceed a depth-8 predecessor chain or a standard Git pack on storage." |

---

## C3 — Exact reconstruction, rank parity and receipt correctness

| Field | Value |
| --- | --- |
| Exact claim | The archive reconstructs every retained source byte exactly and replays rank/count receipts exactly, with bounded decode amplification and dependency depth. |
| Source commit | `e420d47` |
| Experiment / artifact | R151 `audit_frames`/`audit`/`issue`/`batch`; R129 `append_policy`/`assert_origin`/`replay`; R130 `crash_audit`; R153 `fair_receipt.py`. |
| Dataset manifest | As C1; R129/R130 CPython pin `60403a5409ff2c3f3b07dd2ca91a7a3e096839c7`, BIPs pin `0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814`. |
| Comparator | None needed — these are internal-consistency obligations of the archive contract. |
| Output contract | Byte-exact source; exact overlapping phrase counts; rank parity against an independently rebuilt native oracle at every cutoff; receipt digest stability across pinned snapshot, final archive, `VACUUM` and reopen; origin rows audited against the pinned manifest. |
| Measured effect | R151: **74,364** source readbacks per arm, **256** rank checks, **64** batch receipts, **16** pinned checks, `max_score_error = 0` in all four arms. R129: 355 (CPython) / 395 (BIPs) readbacks per policy, **320** receipt checks, `max_score_error = 0`. R130: nine policies, `max_score_error = 0`, depth asserted ≤ policy depth. R153: **768** rank checks, 0 error. R152: **960** rank checks per policy at 74,364; **11,520** native comparisons reported across four configurations. |
| Independently reconstructed? | Counts read from the artifacts and arithmetically consistent; **the checks themselves were not re-executed** (grade A). |
| Independently reproduced? | **No.** The only executed evidence here is the repository regression suite (177 tests; see `report.md` §5), which exercises the engine's contracts, not these archives. |
| Known confounders | `max_score_error` is reported as a single scalar per arm, so a single failing query is indistinguishable from many; receipt bodies are asserted byte-identical to a reference list but were not persisted. `audit` for the quotient arm validates the content catalog against `docs` and the ledger chain, which is strong but is not an independent oracle — the oracle is `h.native` over a separately built `active_oracle`. |
| Relevant negative results | None against correctness. No round reports an exactness mismatch. This is the strongest part of the evidence base and the part least affected by the storage argument. |
| Closest prior art | Standard reproducibility/durability contracts (SQLite integrity check, Git object digests, signed receipts); nothing novel is claimed. |
| Maximum defensible wording | "Across the recorded runs, zero exactness mismatches were observed in 74,364 source reconstructions, 256 rank checks and 64 receipt replays per R151 arm, and in 320 receipt checks per R129 policy, with decoded amplification bounded by the asserted gates. These are counts reported by the original runs and were not re-executed for this validation." |

---

## C4 — Latency: R151 versus the stronger R153 baseline (**required reconciliation**)

| Field | Value |
| --- | --- |
| Exact claim (as sometimes stated) | Quotient indexing makes historical rank-receipt retrieval ~19–28× faster than a revision index. |
| Source commit | `e420d47` — `results-74364.json` (R151), `experiments/round-153/fair_receipt.py`, `results-74364.json` (R153) |
| Experiment / artifact | R151 per-arm `rank_receipt` medians; R153 three policies — `legacy`, `fast_revision`, `quotient` — on the same manifest and query plan, three warm interleaved repetitions. |
| Dataset manifest | AP 74,364, `e12f3c39…` (identical in R151/R152/R153/R154/R155 — verified). |
| Comparator | R153 `fast_revision` is the **strongest optimized revision query path**, built specifically because R151's non-quotient arm still loaded the full rank ledger. |
| Output contract | Same receipts, same `k = 10`, same scorer and cutoff set; all three R153 policies return identical bodies and digests. |
| Measured effect | R151: A `rank_receipt` median **43,127.7 µs**, D **1,558.7 µs** → 27.67×. R153: `legacy` **21,710.8 µs**, `fast_revision` **1,103.0 µs**, `quotient` **1,128.3 µs**. Quotient vs optimized revision: **+2.30% median**, **−7.69% p95** (5,841.2 vs 6,328.0 µs), **−3.79% batch** (435,356 vs 452,519 µs, 64 receipts). |
| Independently reconstructed? | **Yes.** Ratios restated from committed distributions; R153 has 768 checks with zero error. |
| Independently reproduced? | **No.** |
| Known confounders | **The 27.67× and 19.24× figures compare a legacy path with an optimized one.** R151's non-quotient arm calls `tp.issue`, which loads the full ledger; the quotient arm's `quotient_rank` does not decode per hit. R152's own report already flags the 27.67× as confounded by ledger loading. Timing is single-runner, warm, after reopen; no cold-cache or device-I/O measurement; p95 has few samples. |
| Relevant negative results | The quotient path's **median is worse** than the optimized revision path. Its advantage is confined to p95 and batch replay. |
| Closest prior art | Standard practice in IR systems evaluation: compare against the optimized incumbent, not a strawman. |
| Maximum defensible wording | "Quotient indexing is not a faster query path. Against the strongest optimized revision path on the same corpus and query plan, median rank-receipt latency is 2.3% higher (1.128 ms vs 1.103 ms), p95 is 7.7% lower and batch replay of 64 receipts is 3.8% faster. The previously reported 19×–28× speedups compare a legacy ledger-loading path with an optimized one and must not be attributed to quotient indexing." |

---

## C5 — Complete-archive reduction on authentic Git histories (R129)

| Field | Value |
| --- | --- |
| Exact claim | Bounded-anchor source compression reduces the complete archive by 43.16% (CPython) and 37.02% (BIPs). |
| Source commit | `e420d47` — `experiments/round-129/independent_archive.py` |
| Experiment / artifact | Two corpora, two policies (`snapshot`, `bounded_anchor`), identical R120 schema, identical full positional FTS5, identical ledger/validity/origin tables, after `VACUUM` and `integrity_check`. |
| Dataset manifest | CPython `60403a5…`, `Doc/library` first-parent window 400, 80 baseline paths, 355 revisions, `b385e695…`; BIPs `0d99ffd…`, 395 revisions. Both manifests carry repo, pin, salt, cohort rule, excluded deleted paths, commit rows with timestamps, and per-origin blob SHA-1 + source SHA-256. |
| Comparator | **Independent compressed source snapshots** — the depth-0 control: every revision stored as a full compressed frame, with content-addressed reuse of identical blobs. |
| Output contract | Exact source, exact counts, receipts, crash-recovery stages; both arms identical except the source-frame policy. |
| Measured effect | CPython 9,166,848 → 5,210,112 (**−43.16%**); payload 4,406,056 → 745,283. BIPs 7,589,888 → 4,780,032 (**−37.02%**); payload 3,051,292 → 568,414. Decode amplification 1.0 → 1.8557 / 1.8559; depth 0 → 1. |
| Independently reconstructed? | **Yes** (both percentages restated from committed `sqlite_bytes`). |
| Independently reproduced? | **No.** |
| Known confounders | **The snapshot comparator is the weakest control in the family**, and §10 forbids treating a weak control as the incumbent. R130 re-ran the same two corpora with seven matched controls and the picture changes (C6). Both corpora are 80-path cohorts from a 400-commit window — small (355/395 revisions) and unrepresentative of a full history. |
| Relevant negative results | R130: the same archives are 1.3%/1.4% from `anchor8` and **larger** than `prev8`. |
| Closest prior art | Versioned delta storage (Git), snapshot-vs-delta archive comparison. |
| Maximum defensible wording | "Against independent compressed snapshots with an identical positional index schema, bounded-anchor source compression reduced two complete authentic archives by 43.16% (CPython) and 37.02% (BIPs). This comparator stores no deltas; it is not the strongest matched control, and the advantage over the strongest depth-1 control is 1.3%–1.4%." |

---

## C6 — Matched-control comparison on authentic corpora (R130)

| Field | Value |
| --- | --- |
| Exact claim | CDG's bounded-anchor archive is the storage winner among matched controls. |
| Source commit | `e420d47` — `experiments/round-130/matched_archive.py` |
| Experiment / artifact | Nine arms on the frozen R129 manifests: `snapshot`, `prev1`, `prev2`, `prev4`, `prev8`, `anchor4`, `anchor8`, `prev_budget`, `bounded_anchor`; `VACUUM` + `integrity_check`; same receipts and oracle; `r129_manifest_and_query_plan_match: true` on both corpora. |
| Dataset manifest | Same pins and manifests as C5, verified equal to R129 by the round itself. |
| Comparator | `prev8` (best storage, depth 8), `anchor8` (best depth-1 anchor control), `prev_budget` (same gates, immediate predecessor). |
| Output contract | All arms carry the identical schema, index, ledger and receipts. |
| Measured effect | CPython: bounded_anchor 5,210,112; anchor8 5,279,744 (**−1.32%** vs CDG); prev8 5,152,768 (**CDG +1.11%**); prev_budget 6,881,280 (**−24.29%**). BIPs: 4,780,032; anchor8 4,849,664 (**−1.44%**); prev8 4,710,400 (**CDG +1.48%**); prev_budget 5,943,296 (**−19.57%**). Amplification: CDG 1.8557/1.8559 at depth 1; prev8 4.0278/4.0162 at depth 8; anchor8 1.8148/1.8119 at depth 1. `pareto_policies` includes bounded_anchor on both corpora; `bounded_anchor_dominated_by` is empty. |
| Independently reconstructed? | **Yes.** All six comparisons and the depth/amplification pairs restated from committed bytes; this also corrected an error in the working summary, which had the anchor8 sign reversed. |
| Independently reproduced? | **No.** |
| Known confounders | **`prev8` is smaller and is a legitimate matched storage control**: it satisfies the same source-exactness contract, at depth 8 and ~2.2× the decoded amplification. Whether that trade-off disqualifies it depends on whether bounded decode is part of the contract — a modelling choice, not a measurement. `prev_budget` is byte-identical in total to `prev1` on both corpora (6,881,280 and 5,943,296), so the "matched budget" arm does not identify a distinct operating point by size in these runs. |
| Relevant negative results | CDG is **larger** than `prev8` on both corpora; `anchor8` is within 1.3%–1.4%; the 43%/37% figures from C5 evaporate against matched controls. |
| Closest prior art | Git delta depth tuning; the project's own R115/R129 arms. |
| Maximum defensible wording | "Among the nine matched arms on two authentic Git histories, bounded-anchor is the smallest **depth-1** archive: 1.32% smaller than the best depth-1 anchor control on CPython and 1.44% on BIPs, and 24.29% / 19.57% smaller than an immediate-predecessor delta. A depth-8 predecessor chain is 1.11% / 1.48% smaller at 2.2× the decoded amplification. This is a Pareto position, not storage dominance." |

---

## C7 — Generality of the quotient index (R152)

| Field | Value |
| --- | --- |
| Exact claim | Exact-content quotient indexing reduces index storage across corpora. |
| Source commit | `e420d47`; run head named by the round: `a933b49e` |
| Experiment / artifact | Index-only, three arms (`revision`, `raw` quotient, `token` quotient), same active-statistics/mapping schema, same materialized phrase-match SQL, same expanded BM25 scorer; three shuffled repetitions. |
| Dataset manifest | AP 74,364 and 10,009 (`e12f3c39…`, `2788f97b…`), CLARK 1,161, synthetic variant cohort 11,753. |
| Comparator | Per-revision index with identical schema and query path. |
| Output contract | Exact native ranks, scores and `df` against the native oracle; complete SQLite bytes. **Index-only** — no source archive, no receipts, no transactional integration. |
| Measured effect | AP 74,364: 144,404,480 → 79,261,696 (**−45.11%**); token quotient 78,897,152 (−45.36%, a further 0.46%). AP 10,009: 19,660,800 → 11,153,408 (−43.27%). **CLARK 1,161: 2,736,128 → 2,777,088 (+1.50%, larger)**; 1,161 revisions, 1,157 distinct contents. Query medians AP: 947.2 / 557.7 / 533.0 µs; CLARK 218.9 / 223.3 µs (quotient slower). 960 checks per policy at 74,364, zero error. |
| Independently reconstructed? | **Yes**; and R151's quotient `index_rows` (41,282) equals R152's `raw` `index_rows`, confirming the two rounds deduplicate identically. |
| Independently reproduced? | **No.** |
| Known confounders | The saving is exactly the duplicate-content ratio. The synthetic variant cohort (11,753 revisions, −50.3% token-vs-revision in committed bytes) is labelled by R152 as not representative of a real corpus and is **excluded** from every claim here. |
| Relevant negative results | **CLARK is the decisive negative**: with near-zero duplicate content the quotient index is larger, because the catalog is pure overhead. |
| Closest prior art | Content-addressed index deduplication; cited above in C1. |
| Maximum defensible wording | "At index-only scope, exact-content quotient indexing was 45.11% smaller than a per-revision index on AP (41,282 distinct contents among 74,364 revisions) and 1.50% **larger** on CLARK (1,157 distinct contents among 1,161 revisions). The mechanism's benefit is a function of corpus redundancy, not of the archive design." |

---

## C8 — Fragment and posting compaction (R154, R155)

| Field | Value |
| --- | --- |
| Exact claim | Fragment-level posting compaction lowers the index. |
| Source commit | `e420d47` — `experiments/round-154/…`, `experiments/round-155/compact_fragments.py` |
| Experiment / artifact | R154: `raw`, `fixed32`, `cdc32`, `cdc64`; R155: same base plus `halo64`, `bridge64`, `bridge128` with a page-packing compaction stage. |
| Dataset manifest | AP 74,364 / 10,009, CLARK 1,161; AP query plan `0e02b656…` (R154/R155 identical). |
| Comparator | `raw` exact-content quotient index, same schema and query path. |
| Output contract | Exact ranks/scores vs native oracle; 832 checks per arm, zero error; complete SQLite bytes; R155 additionally records `physical_table_bytes` and `packed_posting_bytes`. |
| Measured effect | R154 AP 74,364: cdc64 **+21.63%**, cdc32 **+58.41%**, fixed32 **+136.85%** (all larger). CLARK: cdc64 +65.34%. AP 10,009: cdc64 +28.17%. R155 AP 74,364: `halo64` **−4.89%** (73,670,656 vs 77,455,360) but **+0.79%** on AP 10,009 and **+32.53%** on CLARK; `bridge128` −0.88%; `bridge64` +10.52%. Query median 378.4 µs (raw) vs 831.6 µs (halo64) = **2.20×**; p95 3,094.9 vs 13,737.1 µs = **4.44×**; prepare cost +2.0%. |
| Independently reconstructed? | **Yes**; R152/R154/R155 raw builds are byte-identical (79,261,696), so the three rounds share one index build. |
| Independently reproduced? | **No.** |
| Known confounders | R155 applies a page-packing step to *all* arms, so its `raw` is 77,455,360 while R152/R154's `raw` is 79,261,696 — the arm is not the same artifact across rounds. `halo64`'s corpus also differs. The single positive is corpus- and cohort-specific. |
| Relevant negative results | 3 of 4 R154 arms larger on every cohort; R155's positive reverses sign on the small AP cohort and on CLARK. |
| Closest prior art | Posting-list compression, Elias-Fano/PForDelta, block packing; PISA as the established external control (not run here). |
| Maximum defensible wording | "Fragment-granularity posting compaction did not yield a storage result that survives cohorts. The single positive, `halo64` at 4.89% below the compacted raw index on AP 74,364, cost 2.2× median and 4.4× p95 query latency and was 0.79% worse on the small AP cohort and 32.53% worse on CLARK." |

---

## C9 — Joint co-access layout (R156, Phase 0.1)

| Field | Value |
| --- | --- |
| Exact claim | Co-access-aware joint layout selection reduces the declared objective beyond conventional frame granularity. |
| Source commit | `66642b93` (`research/rounds/round-156/report.md`) |
| Experiment / artifact | 1,000 seeded synthetic instances across five families, 60 QASPER dev articles, 60 HotpotQA dev questions; exhaustive-vs-ILP agreement on 6,000 problems; fail-closed audit. |
| Dataset manifest | QASPER 0.3 tar `a28fdf96…`, dev member `2ae7ee62…`, content `8dd6860a…`; HotpotQA `e3da074d…`. Both fetched transiently and **not committed**. |
| Comparator | Best acquisition-blind (conventional-layout) decision, and the matched-format ablation. |
| Output contract | Weighted objective `J`; H is an exchange rate, not a latency or I/O measure. |
| Measured effect | Incremental co-access benefit **0.0042 pp** mean (0.0032 pp matched-format), non-zero on 4 of 1,000 instances; QASPER 0.0114 pp; HotpotQA exactly 0. Conventional-only arm captures 12.4333% of the 12.4375% headline; encoding is worth 2.39 pp. |
| Independently reconstructed? | Not recomputed here (its artifacts and corpora are not in this workspace). |
| Independently reproduced? | **No.** |
| Known confounders | Weights are the exchange rate; the 2.0 factor is a cap, not "unconstrained"; deployable arms are simulated predictors. |
| Relevant negative results | The mechanism itself: the co-access family loses 995/1,000 times. |
| Closest prior art | Prior CDG rounds R38/R101/R103 (storage/read amplification); IRCoT, PGM, PISA as adjacent literature. |
| Maximum defensible wording | R156's own quotable form is adopted verbatim: within the evaluated layout families, workloads and objective definitions, co-access-aware joint layout did not demonstrate material incremental benefit beyond conventional frame-granularity selection. |
| Why it is in this ledger | Two reasons. It is the closest *negative* evidence that evidence-structure-aware physical layout is not where the value is, which is exactly the direction the integrated archive would otherwise be extended. And its B4/C1 correction is a direct warning for C1 here: changing the accounting basis for metadata moved the headline from 4.43% to 12.10%, and the matched-format ablation then reduced it to 10.04%. |

---

## C10 — Storage against generic version control (R142 reference, used by R147)

| Field | Value |
| --- | --- |
| Exact claim | The integrated archive is smaller than a standard Git pack of the same revisions. |
| Source commit | `e420d47` — `experiments/round-142/results-74364.json`, referenced by `experiments/round-147/integrated_pack.py:82` |
| Experiment / artifact | Same 74,364-revision AP corpus; `git_pack_depth1`, `git_pack_depth8`, `git_pack_depth50` totals recorded beside CDG arms. |
| Dataset manifest | `e12f3c39…` (asserted equal across R142/R147). |
| Comparator | `git gc`-style packs at delta depths 1, 8 and 50. |
| Output contract | **Not contract-equivalent**: a Git pack carries no positional index, no rank ledger, no receipts and no snapshot-selection metadata. It is a storage-only reference. |
| Measured effect | git_pack_depth1 **214,888,975 B**; depth8 215,040,168; depth50 214,965,895. R142 `bounded_anchor_coalesced` 215,190,054; R147/R151 bounded_anchor **220,334,630**; snapshot 312,521,715. The Git depth-1 pack is **2.47% smaller** than the integrated archive and 0.14% smaller than the coalesced arm. |
| Independently reconstructed? | **Yes** (values read from the committed R142 artifact and compared with R147/R151). |
| Independently reproduced? | **No.** No corpus, so no pack could be rebuilt. |
| Known confounders | Cross-round reference (R142 → R147), recorded by R147's own limitations as "prior-run v2 and Git size references, no cross-run latency comparison". Git's pack is not queryable for the same outputs and does not carry the index, so the comparison is storage-only and must not be presented as an archive-vs-archive result. |
| Relevant negative results | On the dimension Git does compete on — storing the same revision bytes — the integrated archive is **larger**. |
| Closest prior art | Git packfiles and delta chains; this *is* the prior art. |
| Maximum defensible wording | "The source-compression layer alone does not beat generic version control: on the same 74,364 revisions a Git depth-1 pack occupies 214,888,975 B, 2.47% less than the integrated archive's 220,334,630 B. The storage comparison is only meaningful for archives that must also carry a positional index, provenance receipts and snapshot metadata." |

---

## C11 — Recovery after interrupted writes

| Field | Value |
| --- | --- |
| Exact claim | The archive recovers to a consistent state after a fault at any writer stage, with no torn index/source/ledger state. |
| Source commit | `e420d47` — `die()` fault injection in `append` |
| Experiment / artifact | R129/R130 `crash_audit`: 10 stages × each policy (reuse, before_write, partial_write, written, synced, source, index, ledger, meta, commit), each in a subprocess that exits 77 after injecting the fault; then generation, `audit`, origin count, partial index visibility and source readability are checked. |
| Dataset manifest | Fixture-based (`old word`/`new word`), not corpus-derived. |
| Comparator | None; internal durability obligation. |
| Output contract | Pre-commit fault → generation *n*; commit fault → generation *n+1*; no partial visibility in either case. |
| Measured effect | **10 stages passed per policy** (R129: 2 policies × 2 corpora; R130: 9 policies × 2 corpora — 20 and 90 stage-checks respectively). |
| Independently reconstructed? | Counts only (grade A). |
| Independently reproduced? | **No.** |
| Known confounders | Faults are injected by a `die()` hook, not by process kill or power loss; a fixture document is used, not real source; commit ambiguity is modelled by "reconcile after SQLite resolves visibility", which is not tested against an actual crash. |
| Relevant negative results | None recorded. |
| Closest prior art | WAL/atomic-commit durability contracts in SQLite; standard crash-consistency testing. |
| Maximum defensible wording | "Ten injected writer-stage faults per policy were each followed by a consistency, index-visibility and source-read check with the expected generation, using a small fixture rather than real source and an in-process fault hook rather than a process kill or power loss." |

---

## Claims that must not be made

These follow from the records above and are the ones most likely to be repeated by accident.

1. **"CDG reduces complete archive storage by 20%+ on two authentic corpora."** Not supported. The
   43.16%/37.02% figures are against a depth-0 snapshot; against the strongest matched controls the
   advantage is 1.3%–1.4% (depth-1) and negative against a depth-8 chain.
2. **"The 28.63% is a compression result."** It is a deduplication result: 99.35% index factor,
   0.65% source-frame factor, with payload unchanged by the dominant factor.
3. **"Quotient indexing is 19–28× faster."** It is 2.3% slower at the median than the optimized
   revision path; the large ratios are legacy-vs-optimized.
4. **"The quotient index is a general archive improvement."** It is +1.50% on CLARK.
5. **"The archive beats Git on storage."** It does not; a depth-1 pack is 2.47% smaller.
6. **"Fragment compaction lowers storage."** Three of four arms are larger; the single positive
   costs 2.2×/4.4× latency and reverses sign on two cohorts.
7. **"Index-only savings transfer to complete archives."** R152's index-only basis and R151's
   complete-archive basis differ by a 26,189,856 B provenance/metadata layer (352 B/revision) that
   neither round reconciles; see `independent-reconstruction.json` → `cross_round.r151_minus_payload`.
8. **"The archive is independent of corpus redundancy."** Every positive result is monotone in the
   duplicate-content ratio; the low-redundancy corpus is negative.

---

## Reconciliation against the reported literature values

`reconstruct.py` restates 26 figures from committed bytes and compares them with the values reported
by the rounds. All 26 agree; two initial mismatches were errors in this validation's own working
summary (the anchor8 sign), not in the committed artifacts. The per-figure record, including the
exact expected and observed values, is in `independent-reconstruction.json` → `checks`.
