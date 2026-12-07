# Claim–evidence ledger: integrated versioned evidence archive

Second review cycle. The first version's C1 (over-generalised attribution), C2 (conflated source
compression with marginal selection), C5 (latency only) and C10 (Git baseline misdescribed) are
corrected here; C3 and C12 are new. Every entry derives from committed artifacts or the
implementation that produced them. Nothing in this cycle was executed except the repository's own
regression suite and read-only arithmetic.

**Evidence grades**

| Code | Meaning |
| --- | --- |
| **R** | Recomputed here from committed raw counts by `reconstruct.py` (47 checks, all passing). |
| **C** | Cross-checked against an independently produced artifact from another round. |
| **A** | Asserted by the original run and recorded as a count; not re-executed, not independently verifiable from committed JSON. |
| **–** | Not available in this environment. |

Base commit: `66642b93c674a4823bd8aff16134228c02399c85` (tree `c14ee065451b22a0d936b1fda98e72ff8386ee38`).
All round artifacts and implementations entered the repository in `e420d47`; R152 names its own run
head `a933b49e` (Actions run 45881355795) and R142 records `git version 2.56.1`.

Reading rule: **"archive" = the complete committed on-disk artifact** (SQLite after `VACUUM` plus
the side frame pack). "Index-only" results (R152, R154, R155) are always labelled and never summed
with complete-archive totals. Percentages are relative to the named comparator.

---

## Summary

| # | Claim | Verdict | Grade |
| --- | --- | --- | --- |
| C1 | Integrated archive is 28.63% smaller than the same archive with a per-revision index (AP 74,364) | Sound; **index factor is the dominant incremental cause** | R, C |
| C2 | Choosing among four anchors (marginal) contributes materially to that result | **Rejected** — 0.65% of the A→D reduction | R, C |
| C3 | Bounded-anchor source compression reduces the compressed source payload vs compressed snapshots | **Supported** — 32.6984% on AP 74,364 | R |
| C4 | Exact source reconstruction and receipts pass with zero mismatches | Supported as observed counts | A |
| C5 | Quotient indexing is the faster query path | **Rejected** (+2.30% median); ingestion is 17.10% cheaper | R |
| C6 | Complete archive is 43.16% / 37.02% smaller on CPython / BIPs | True **against the snapshot control only** | R |
| C7 | CDG wins storage against matched controls on authentic corpora | **Rejected as dominance**; survives as Pareto | R |
| C8 | Quotient index generalises across corpora | **Rejected** — −45.11% AP, **+1.50% CLARK** | R |
| C9 | Fragment/posting compaction lowers storage | **Rejected** — 3 of 4 arms larger | R |
| C10 | CDG's archive beats the Git-sourced archive on storage | **Rejected** — Git is 0.1399% smaller at near-identical size, with 13.1× worse decode | R |
| C11 | Recovery after interrupted writes is exercised | Supported as 10 stages per policy | A |
| C12 | The authentic confirmation cohorts offer credible redundancy for the dominant mechanism | **Rejected** — 1.29% / 0.16% duplicate bytes | R |

**Consequence.** No formulation meets the §10 criterion. C1 is real but is the incremental effect of
deduplication on a corpus where 44.49% of revisions repeat an earlier source; C3 is a genuine source-compression result
against a compressed-snapshot comparator; C6's magnitudes come from a depth-0 control; C7–C10 are
narrow or negative; C12 removes the credible motivation for a two-family confirmation on the only
authentic cohorts available. Disposition: **CLAIM NARROWED, no further experiment justified**.

---

## C1 — Integrated complete-archive reduction (headline)

| Field | Value |
| --- | --- |
| Exact claim | On a 74,364-revision corpus in which 44.49% of revisions repeat an earlier source blob, replacing a per-revision positional index with an exact-content quotient index reduced the complete archive by 28.63%, with the source payload unchanged by that factor. |
| Source commit | `e420d47` — `experiments/round-151/joint_archive.py`, `results-74364.json` |
| Experiment / artifact | R151 2×2 factorial, one build per arm, one runner, sequential. |
| Dataset manifest | AP 74,364, `e12f3c397333e78a5ab3394dbb119bbab95985161e53dadf9eef71b6b5508319`; 41,282 distinct contents. Small cohort 10,009, `2788f97b…`. AP chronology is synthetic (R151's own limitation list). |
| Comparator | Arm A: same code, same frames, same receipts — only the index rows differ. |
| Output contract | Identical source bytes, revisions, identities, tokenizer, snapshot semantics, receipt format and ledger. |
| Measured effect | A 220,334,630 → D 157,256,231 B: **−63,078,399 B = −28.6285%**. Index factor **−62,668,800 B (99.35% of this reduction)**; source factor **−409,599 B (0.65%)**; interaction **0 B**. Cohort 10,009: −28.4875%, index factor 99.62%. |
| Independently reconstructed? | **Yes.** Exact additivity; identical quotient saving under both source policies; cross-round identities (R151 A ≡ R148; R151 B payload ≡ R149; quotient rows ≡ R152). |
| Independently reproduced? | **No.** |
| Known confounders | (1) **Attribution scope**: 99.35%/0.65% describe the A→D difference only, not CDG's storage results in general — see C3. (2) The **1,894.35 B per removed row** is a net average (62,668,800 / 33,082 removed rows), bundling FTS storage, catalogs, mappings and page allocation; it is not a measured posting-row size. (3) **Double storage**: every arm keeps the source compressed in the pack and uncompressed in `docs.body`; the index factor removes the second copy for repeated revisions. (4) **No per-table breakdown** in R151 (unlike R152/R154/R155), so the overhead cannot be decomposed. (5) Single runner, sequential arms, 256 rank checks. |
| Relevant negative results | CLARK +1.50% (C8); authentic cohorts 1.29%/0.16% redundant (C12); fragment arms larger (C9). |
| Closest prior art | Anick & Flynn 1992; He/Yan/Suel 2009; He/Zeng/Suel 2010; He & Suel 2012; Bille et al. 2016 (see §"Prior art"). |
| Maximum defensible wording | "On a 74,364-revision corpus with 44.49% exact-content duplication, deduplicating the positional index by source content reduced the complete archive from 220,334,630 B to 157,256,231 B (−28.63%) with payload unchanged. The reduction is index deduplication of repeated content; the source-frame policy contributed 0.65% of it, and the effect reversed sign on the one low-redundancy corpus tested." |

---

## C2 — Marginal anchor selection as a contributor

| Field | Value |
| --- | --- |
| Exact claim | Local marginal frame selection (`choose_marginal`) contributes materially to the integrated reduction. |
| Source commit | `e420d47` — `choose_marginal`, `append` |
| Experiment / artifact | R151 factor 2; R149 `marginal` vs `baseline`. |
| Dataset manifest | AP 74,364 / 10,009. |
| Comparator | `bounded_anchor` (at most four prior anchors, same gates); both share `frame_catalog` reuse. |
| Output contract | Identical writer, frames, receipts, depth ≤ 1 and the same activation/decode assertions. |
| Measured effect | Payload 52,029,958 → 51,804,679 (−0.43%); frames 45,715 → 41,535; archive −409,599 B (**−0.186% of arm A**, 0.6493% of the A→D effect); mean decode 1.642834 → 1.337043. |
| Independently reconstructed? | **Yes** (payload equality with R149 confirmed). |
| Independently reproduced? | **No.** |
| Known confounders | Candidates restricted to the last four literal anchors of the same article; no cross-article or cross-revision recipe search. Four compressibility gates suppress candidates. |
| Relevant negative results | On authentic corpora a depth-8 chain is 1.11%/1.48% smaller (C7); R155 fragment arms larger; R142 Git representation 32.59× decode but 0.14% smaller (C10). |
| Closest prior art | Git pack delta chains; anchor-delta work in R115; the R130 `prev*`/`anchor*` family. |
| Maximum defensible wording | "Marginal selection over at most four prior anchors improved the archive by 0.19% relative to the bounded-anchor policy and lowered mean decoded amplification from 1.643 to 1.337. It is not the source-compression result, and it does not beat stronger delta controls." |

---

## C3 — Source compression against compressed snapshots (**new; restores the result the first version buried**)

| Field | Value |
| --- | --- |
| Exact claim | Bounded-anchor delta compression reduces compressed source payload substantially relative to independent compressed snapshots. |
| Source commit | `e420d47` — R148 `matched_final.py`, `results-74364.json`; policy implemented in R130 `choose` |
| Experiment / artifact | R148 on AP 74,364: `snapshot` (full compressed frame per revision, content-addressed reuse of identical blobs) vs `bounded_anchor`. |
| Dataset manifest | AP 74,364, `e12f3c39…` (asserted equal across R142/R147/R148/R151). |
| Comparator | Independent compressed snapshots — the depth-0 control, which is the correct comparator *for this claim* even though it is the weakest comparator for the archive claim. |
| Output contract | Identical full positional index, ledger, provenance and receipts; only the source representation differs. |
| Measured effect | Payload 77,308,655 → 52,029,958 B = **−32.6984%**; complete archive 245,412,623 → 220,334,630 B = **−10.2187%**. |
| Independently reconstructed? | **Yes.** |
| Independently reproduced? | **No.** |
| Known confounders | The snapshot arm already deduplicates identical blobs, so this is delta compression, not dedup. AP chronology is synthetic. Complete-archive effect (10.22%) is much smaller than payload effect (32.70%) because the index dominates the archive. |
| Relevant negative results | Against stronger controls the same layer is 1.32%/1.44% (C7) and loses to `prev8`. |
| Closest prior art | Git delta chains; He et al. versioned index compression. |
| Maximum defensible wording | "Against independent compressed snapshots with an identical index and receipt schema, bounded-anchor source compression reduced compressed source payload by 32.70% and the complete AP archive by 10.22%. Against stronger delta controls the same layer's advantage falls to 1.3–1.4%." |

**Why this claim is separate.** R151's 0.65% measures *marginal selection on top of* bounded-anchor
compression. It says nothing about bounded-anchor compression itself. The first version's phrasing
("source compression contributes 0.65%") conflated the two and has been withdrawn.

---

## C4 — Exact reconstruction, rank parity and receipts

| Field | Value |
| --- | --- |
| Exact claim | The archive reconstructs every retained source byte exactly and replays rank/count receipts exactly, within bounded decode amplification and dependency depth. |
| Source commit | `e420d47` |
| Experiment / artifact | R151 `audit_frames`/`audit`/`issue`/`batch`; R129 `append_policy`/`replay`; R130 `crash_audit`; R153 `fair_receipt.py`. |
| Dataset manifest | As C1; R129/R130 pins `60403a5…` (CPython), `0d99ffd…` (BIPs). |
| Comparator | None; internal contract obligation. |
| Output contract | Byte-exact source, exact overlapping counts, rank parity vs an independently rebuilt oracle, receipt stability across pinned/final/reopened states, origin audit vs manifest. |
| Measured effect | R151: 74,364 readbacks per arm, 256 rank checks, 64 batch replays, 16 pinned checks, `max_score_error = 0` in all arms. R129: 355/395 readbacks, 320 receipt checks, 0 error. R130: nine policies, 0 error. R153: 768 checks, 0 error. R152: 960 per policy; 11,520 comparisons across four configurations. |
| Independently reconstructed? | Counts read and consistent; **not re-executed** (grade A). |
| Independently reproduced? | **No.** |
| Known confounders | `max_score_error` is a scalar per arm; receipt bodies were not persisted; the quotient audit checks the catalog against `docs` and the chain, which is strong but not an independent oracle. |
| Relevant negative results | None against correctness. |
| Closest prior art | Standard integrity/durability contracts; nothing novel claimed. |
| Maximum defensible wording | "In the recorded runs, zero exactness mismatches were observed across 74,364 source reconstructions, 256 rank checks and 64 receipt replays per R151 arm, and 320 receipt checks per R129 policy, with amplification inside the asserted gates. These are counters reported by the original runs and were not re-executed here." |

---

## C5 — Latency and ingestion (**corrected: ingestion added**)

| Field | Value |
| --- | --- |
| Exact claim (as often stated) | Quotient indexing makes historical retrieval 19–28× faster. |
| Source commit | `e420d47` — R151 `results-74364.json`; R153 `fair_receipt.py` |
| Experiment / artifact | R151 per-arm `rank_receipt`/`append`; R153 three policies, three warm interleaved repetitions. |
| Dataset manifest | AP 74,364, `e12f3c39…` (identical across R151–R155). |
| Comparator | R153 `fast_revision` — the strongest optimized revision path. |
| Output contract | Identical receipts, `k = 10`, scorer, cutoffs; all three R153 policies return identical bodies. |
| Measured effect | Query: quotient vs `fast_revision` **+2.2959% median** (1,128.311 vs 1,102.988 µs), **−7.6928% p95** (5,841.181 vs 6,327.981), **−3.7929% batch** (435,355.909 vs 452,519.388). **Ingestion** (R151 median append): 1,287.011 → 1,066.911 µs under bounded_anchor and 1,330.963 → 1,103.355 µs under marginal, i.e. **−17.10% under either matched source policy** (74,364 samples). |
| Independently reconstructed? | **Yes.** Legacy ratios (27.67×, 19.24×) confirmed but withdrawn as evidence. |
| Independently reproduced? | **No.** |
| Known confounders | Single runner, warm, after reopen; arms sequential in R151 (append), interleaved and randomized in R153 (query); p95 has few samples; no cold-cache or device-I/O measurement. |
| Relevant negative results | The quotient path is **slower at the median**; only p95 and batch replay improve. |
| Closest prior art | Standard practice: compare against the optimized incumbent. |
| Maximum defensible wording | "Quotient indexing is not a faster query path: +2.30% median, −7.69% p95, −3.79% batch against the optimized revision path. It is, descriptively, 17.10% cheaper to ingest under either matched source policy. The 19–28× figures compare a legacy ledger-loading path with an optimized one and are withdrawn as evidence of a quotient advantage." |

---

## C6 — Complete archive reduction on authentic Git histories vs snapshots

| Field | Value |
| --- | --- |
| Exact claim | Bounded-anchor source compression reduces the complete archive by 43.16% (CPython) and 37.02% (BIPs) relative to compressed snapshots. |
| Source commit | `e420d47` — `experiments/round-129/independent_archive.py` |
| Experiment / artifact | Two corpora, two policies, identical schema/index/ledger; after `VACUUM` and `integrity_check`. |
| Dataset manifest | CPython `60403a5…` `b385e695…` (355 revisions); BIPs `0d99ffd…` `4108f00c…` (395). Both carry per-origin blob SHA-1, source SHA-256 and byte counts. |
| Comparator | Independent compressed snapshots (depth 0). |
| Output contract | Exact source, exact counts, receipts, 10 crash stages; identical except the source policy. |
| Measured effect | CPython 9,166,848 → 5,210,112 (**−43.16%**); BIPs 7,589,888 → 4,780,032 (**−37.02%**); amplification 1.0 → 1.8557/1.8559. |
| Independently reconstructed? | **Yes.** |
| Independently reproduced? | **No.** |
| Known confounders | The snapshot comparator stores no deltas, so this is not the strongest matched control — see C7. Cohorts are small (355/395 revisions, 80 paths) and unrepresentative of full histories. |
| Relevant negative results | C7: the same archives are 1.3%/1.4% from `anchor8` and larger than `prev8`. |
| Closest prior art | Git delta storage; versioned index compression. |
| Maximum defensible wording | "Against independent compressed snapshots under an identical index and receipt schema, bounded-anchor source compression reduced two complete authentic archives by 43.16% and 37.02%. That comparator stores no deltas; against the strongest depth-1 control the same layer's advantage is 1.3–1.4%." |

---

## C7 — Matched controls on authentic corpora

| Field | Value |
| --- | --- |
| Exact claim | CDG's bounded-anchor archive is the storage winner among matched controls. |
| Source commit | `e420d47` — `experiments/round-130/matched_archive.py` |
| Experiment / artifact | Nine arms on the frozen R129 manifests, `VACUUM` + `integrity_check`, same receipts and oracle; `r129_manifest_and_query_plan_match: true`. |
| Dataset manifest | As C6. |
| Comparator | `prev8` (smallest, depth 8), `anchor8` (best depth-1 anchor), `prev_budget` (same gates, immediate predecessor). |
| Output contract | Identical schema, index, ledger and receipts across arms. |
| Measured effect | CPython: bounded_anchor 5,210,112; anchor8 5,279,744 (**−1.32%**); prev8 5,152,768 (**CDG +1.11%**); prev_budget 6,881,280 (**−24.29%**). BIPs: 4,780,032; anchor8 4,849,664 (**−1.44%**); prev8 4,710,400 (**CDG +1.48%**); prev_budget 5,943,296 (**−19.57%**). Decode: CDG 1.8557/1.8559 at depth 1; prev8 4.0278/4.0162 at depth 8; anchor8 1.8148/1.8119. `bounded_anchor_dominated_by` empty on both. |
| Independently reconstructed? | **Yes.** This also corrected a sign error in the first version's working summary (anchor8). |
| Independently reproduced? | **No.** |
| Known confounders | **R130 tests the source layer only** — the integrated source-plus-quotient mechanism has never run on these corpora. `prev8` satisfies the same source-exactness contract at depth 8 and ~2.2× decoded amplification, so whether it is admissible depends on whether bounded depth is part of the contract. `prev_budget` is byte-identical in total to `prev1` on both corpora, so it does not identify a distinct operating point by size. |
| Relevant negative results | CDG is larger than `prev8`; `anchor8` is within 1.4%; the 43%/37% figures collapse against matched controls. R156 (Phase 0.1) independently found co-access-aware joint layout worth 0.0042 pp, a negative for the adjacent layout direction. |
| Closest prior art | Git delta-depth tuning; R115/R129 arms. |
| Maximum defensible wording | "Among nine matched arms on two authentic Git histories, bounded-anchor is the smallest **depth-1** archive: 1.32%/1.44% below the best depth-1 anchor control and 24.29%/19.57% below an immediate-predecessor delta, while a depth-8 chain is 1.11%/1.48% smaller at 2.2× decoded amplification. This is a Pareto position, not dominance, and it concerns the source layer only." |

---

## C8 — Generality of the quotient index

| Field | Value |
| --- | --- |
| Exact claim | Exact-content quotient indexing reduces index storage across corpora. |
| Source commit | `e420d47`; run head `a933b49e` |
| Experiment / artifact | R152 index-only, three arms, same schema and query path, three shuffled repetitions. |
| Dataset manifest | AP 74,364 / 10,009; CLARK 1,161; synthetic variants 11,753 (**excluded**). |
| Comparator | Per-revision index, identical schema and query path. |
| Output contract | Exact ranks, scores and `df` vs native oracle; complete SQLite bytes; **index-only**. |
| Measured effect | AP 74,364: 144,404,480 → 79,261,696 (**−45.1113%**); token quotient −45.36%. AP 10,009: 19,660,800 → 11,153,408 (−43.27%). **CLARK: 2,736,128 → 2,777,088 (+1.4970%, larger)**. 960 checks per policy, zero error. |
| Independently reconstructed? | **Yes**; R151 quotient rows equal R152 `raw` rows (41,282). |
| Independently reproduced? | **No.** |
| Known confounders | Saving equals the duplicate-content ratio; index-only basis excludes the source archive and receipts (see F8 in the report). |
| Relevant negative results | CLARK is decisive: near-zero redundancy makes the catalog pure overhead. |
| Closest prior art | Anick & Flynn; He et al.; the quotient schema is content-addressed indexing over a versioned collection. |
| Maximum defensible wording | "At index-only scope, quotient indexing was 45.11% smaller on AP (41,282 distinct contents among 74,364 revisions) and 1.50% **larger** on CLARK (1,157 among 1,161). The benefit is a function of corpus redundancy." |

---

## C9 — Fragment and posting compaction

| Field | Value |
| --- | --- |
| Exact claim | Fragment-level posting compaction lowers the index. |
| Source commit | `e420d47` — R154, R155 |
| Experiment / artifact | R154 `raw`/`fixed32`/`cdc32`/`cdc64`; R155 adds `halo64`/`bridge64`/`bridge128` plus page packing. |
| Dataset manifest | AP 74,364 / 10,009, CLARK 1,161; AP plan `0e02b656…`. |
| Comparator | `raw` exact-content quotient index, same schema and query path. |
| Output contract | Exact ranks vs oracle, 832 checks per arm, zero error, complete bytes. |
| Measured effect | R154 AP: cdc64 +21.63%, cdc32 +58.41%, fixed32 +136.85%; CLARK cdc64 +65.34%; AP 10,009 cdc64 +28.17%. R155 AP 74,364: halo64 **−4.89%** but +0.79% (10,009) and +32.53% (CLARK); bridge128 −0.88%; bridge64 +10.52%. halo64 query 831.6 vs 378.4 µs = **2.20×**; p95 13,737.1 vs 3,094.9 = **4.44×**. |
| Independently reconstructed? | **Yes**; R152/R154/R155 raw builds byte-identical (79,261,696 pre-packing). |
| Independently reproduced? | **No.** |
| Known confounders | R155 packs pages for all arms, so its `raw` (77,455,360) is not R152/R154's `raw` (79,261,696); the arm is not the same artifact across rounds. |
| Relevant negative results | 3 of 4 arms larger everywhere; the positive reverses sign on two cohorts. |
| Closest prior art | Posting-list compression, Elias-Fano/PForDelta, block packing; PISA is the established external control (not run). |
| Maximum defensible wording | "Fragment-granularity compaction did not survive cohorts: the one positive (halo64, −4.89% on AP 74,364) cost 2.2× median and 4.4× p95 query latency and was worse on the small AP and CLARK cohorts." |

---

## C10 — The Git-sourced archive (**corrected: it is not a bare pack**)

| Field | Value |
| --- | --- |
| Exact claim (first version, wrong) | "A plain Git pack with no positional index is 2.47% smaller than the archive." |
| Source commit | `e420d47` — `experiments/round-142/results-74364.json`, `news_native_pack.py`, `pack_archive.py` |
| Experiment / artifact | R142: the finalized archive is copied, the source representation is replaced with Git SHA-1 pointers, `pack_state` is dropped, and pack + idx + aux are charged. Git version **2.56.1**. |
| Dataset manifest | AP 74,364, `e12f3c39…`; query plan `d458e822…`. |
| Comparator | **Same-round only**: `bounded_anchor_coalesced` (read-only coalesced frames, identical retrieval DB). |
| Output contract | **Finalized retrieval equivalence** (same index, ledger, receipts, origin rows) — *not* transactional append equivalence, which neither read-only arm claims. |
| Measured effect | Total **214,888,975 B** = Git pack 50,095,467 + index 1,156,968 + aux 165,180 + **retrieval SQLite 163,471,360** (76.07%). vs CDG coalesced 215,190,054 → Git **−0.1399%** (301,079 B). Max decode **32.589655** (CDG 2.487654); max activation **19.108179** (CDG 1.5); mean decode 1.397566 (CDG 1.642834). |
| Independently reconstructed? | **Yes** — component sum equals the recorded total exactly; percentages restated. |
| Independently reproduced? | **No.** |
| Known confounders | Cross-round comparison with R151's 220,334,630 B is invalid (transactional build). The Git arm permits offline cross-document and future-object delta selection that CDG's same-article anchors cannot use; CDG retains per-revision parent metadata. |
| Relevant negative results | CDG is 0.14% larger on storage in the same-round comparison; Git decodes up to **13.1×** further (32.589655 / 2.487654). |
| Closest prior art | Git packfiles — this *is* the prior art. |
| Maximum defensible wording | "Against a finalized retrieval archive whose source representation is a Git depth-1 pack, CDG's coalesced frame archive is 0.1399% larger (215,190,054 vs 214,888,975 B) and decodes at most 2.49× against the Git arm's 32.59×. Both arms are read-only finalized representations — neither offers transactional append or crash-equivalent update semantics here — so the trade-off is decode bound against offline cross-document delta selection, not append capability. At near-identical size this is a finalized-storage trade-off, not a storage defeat, and 0.14% is irrelevant to the 20% threshold either way." |

**Withdrawn statements.** "The Git baseline carries no positional index", "the Git version was not
recorded", "the archive is 2.47% larger than generic version control", and "the pack construction
details are unavailable" are all incorrect and are removed from every file in this directory.

---

## C11 — Recovery after interrupted writes

| Field | Value |
| --- | --- |
| Exact claim | The archive recovers to a consistent state after a fault at any writer stage. |
| Source commit | `e420d47` — `die()` fault injection |
| Experiment / artifact | R129/R130 `crash_audit`: 10 stages × each policy in subprocesses exiting 77, then generation/audit/origin/visibility/readability checks. |
| Dataset manifest | Fixture documents, not corpus-derived. |
| Comparator | None; internal durability obligation. |
| Output contract | Pre-commit fault → generation *n*; commit fault → *n+1*; no partial visibility. |
| Measured effect | 10 stages passed per policy (20 stage-checks in R129, 90 in R130). |
| Independently reconstructed? | Counts only (grade A). |
| Independently reproduced? | **No.** |
| Known confounders | In-process `die()` hook, not process kill or power loss; fixture source. |
| Relevant negative results | None recorded. |
| Closest prior art | SQLite WAL atomic-commit contracts. |
| Maximum defensible wording | "Ten injected writer-stage faults per policy were each followed by consistency, visibility and source-read checks with the expected generation, using fixture source and an in-process fault hook rather than a process kill." |

---

## C12 — Manifest-only opportunity screen (**new**)

| Field | Value |
| --- | --- |
| Exact claim | The authentic confirmation cohorts offer credible opportunity for the dominant quotient mechanism. |
| Source commit | `e420d47` — R129/R130 manifests (`source_sha256`, `blob_sha1`, `bytes` per origin) |
| Experiment / artifact | Grouping of every retained origin by exact source digest, from committed manifests only. No corpus read. |
| Dataset manifest | CPython `b385e695…` (355 revisions); BIPs `4108f00c…` (395). |
| Comparator | Not applicable — this is a property of the cohorts, not an arm. |
| Output contract | None; screening statistic with its definition stated. |
| Measured effect | CPython: 355 revisions, 351 distinct digests, 4 duplicates, 201,930 repeated bytes — **1.2900%** of 15,653,966 raw bytes and **1.1268%** of revisions. BIPs: 395, 394, 1, 17,710 bytes — **0.1638%** of 10,814,604 and **0.2532%** of revisions. SHA-1 and SHA-256 groupings produce identical partitions; byte counts are stable within each digest. The index-only cohorts report the revision denominator only: AP 44.4866% and CLARK 0.3445% of revisions, with no repeated-byte share computed. |
| Independently reconstructed? | **Yes**, and cross-checked across both digest columns. |
| Independently reproduced? | **No** — but it uses only committed records, so it is the most reproducible result here. |
| Known confounders | **Two different denominators**: the manifest figures are repeated **bytes** (1.2900%/0.1638%) and are accompanied here by repeated **revisions** (1.1268%/0.2532%), while the index-only figures (AP 44.4866%, CLARK 0.3445%) are revision shares only. They must never be read as one series; the CPython pair differs in both directions, which is enough to show the two measures are independent. **Repeated source bytes are also not a bound on index saving**: posting-list and page costs need not scale with source bytes, and a rewrite that changes few tokens can still move many postings. |
| Relevant negative results | The mechanism's measured benefit on AP comes from 44.49% duplication. Extrapolating AP's −45.11% to these cohorts is invalid and is not done. |
| Closest prior art | Standard corpus-characterisation for dedup-based storage; no prior-art claim. |
| Maximum defensible wording | "By manifest measurement, 1.29% (CPython) and 0.16% (BIPs) of retained source bytes are exact repeats of an earlier revision — 1.13% and 0.25% of revisions — while the corpus where index deduplication was measured reported 44.49% duplicate revisions. The denominators differ, so these are orders of magnitude rather than a ratio. This does not bound physical index saving, but it removes the prior reason to expect a redundancy-driven effect on these cohorts." |

---

## Prior art (verified)

| Work | Relevance |
| --- | --- |
| Anick, P. G., & Flynn, R. A. (1992). *Versioning a Full-text Information Retrieval System.* SIGIR '92, 98–111. doi:10.1145/133160.133183 | Early foundational work on versioned full-text retrieval: index the delta between versions and adjust query processing. (Described as early foundational work, not as the first such scheme — priority is not claimed and is not needed.) |
| He, J., Yan, H., & Suel, T. (2009). *Compact Full-Text Indexing of Versioned Document Collections.* | Organising and compressing inverted indexes across versions; direct ancestor of the quotient idea. |
| He, J., Zeng, J., & Suel, T. (2010). *Improved Index Compression Techniques for Versioned Document Collections.* CIKM '10, 1239–1248. doi:10.1145/1871437.1871594 | Compression techniques exploiting inter-version similarity. |
| He, J., & Suel, T. (2012). *Optimizing Positional Index Structures for Versioned Document Collections.* SIGIR '12, 245–254. doi:10.1145/2348283.2348319 | Positional index organisation for versioned collections — the closest prior art to C1's positional-index claim. |
| Bille, P., Cording, P. H., Gørtz, I. L., Skjoldjensen, F. R., Vildhøj, H. W., & Vind, S. (2016). *Dynamic Relative Compression, Dynamic Partial Sums, and Substring Concatenation.* ISAAC 2016, LIPIcs 64, 18:1–18:13. doi:10.4230/LIPIcs.ISAAC.2016.18 | Relative compression maintained under edits — the theoretical counterpart to anchor-delta maintenance. |
| Bille, P., & Gørtz, I. L. (2020). *Random Access in Persistent Strings.* ISAAC 2020, LIPIcs 173, 48:1–48:16. doi:10.4230/LIPIcs.ISAAC.2020.48 | Compact representation of an edit history with fast random access. |

The quotient index in C1 is an application of this line of work to a versioned archive with an
exactness and receipt contract; it is not a new mechanism, and the ledger should not be read as
claiming one. No priority claim is made for any entry above.

---

## Claims that must not be made

1. **"CDG reduces complete archive storage by 20%+ on two authentic families."** Not established: the
   authentic integrated experiment has never run, and the source layer alone is 1.3–1.4%.
2. **"An authentic experiment has already disproved the integrated claim."** Also wrong — R130 tested
   the source layer. The correct statement is *unestablished, and unpromising by manifest screen*.
3. **"Source compression contributes only 0.65%."** The 0.65% is marginal selection on top of
   bounded-anchor compression; bounded-anchor compression itself is −32.70% payload vs snapshots (C3).
4. **"The 28.63% is compression."** It is index deduplication of repeated content, worth 99.35% of
   that particular difference.
5. **"The 1,894 B per removed row is a posting-row size."** It is a net average over FTS, catalogs,
   mappings and page allocation.
6. **"Quotient indexing is 19–28× faster."** It is 2.30% slower at the median; ingestion is 17.10%
   cheaper.
7. **"The quotient index generalises."** It is +1.50% on CLARK.
8. **"The Git baseline is a bare pack with no positional index / 2.47% smaller."** It is a
   retrieval-equivalent archive, 0.14% smaller in the same-round comparison, with 32.59× decode.
9. **"26.19 MB is a measured provenance layer."** It is unallocated cross-build overhead; the
   184,320 B is the source-policy overhead difference and the identity is exact.
10. **"Index-only savings transfer to complete archives."** Different bases; 26,189,856 B unallocated.
