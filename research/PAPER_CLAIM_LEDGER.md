# Paper claim ledger

Every sentence the paper is allowed to say, with the artefact that entitles it to say so, the
baseline it is measured against, and the reason a reviewer might refuse it. A claim that is not
in this table does not appear in the paper.

Status: **MET** — verified against committed output. **NOT MET** — measured and failed; the
failure is reported. **QUALIFIED** — true only with the stated restriction. **REFUTED** — an
earlier claim the evidence contradicts. Every row names a committed file; `python
experiments/round-206/audit.py` re-derives the numeric rows and writes
[`FINAL_RESULTS.json`](FINAL_RESULTS.json).

## Correctness

| # | claim | evidence | status |
|---|---|---|---|
| C1 | Every reconstructed source is byte-identical to the original for every revision in the evaluated set. | R173–R176 `source_checks` in every arm; R179 recomputation over 119 arms; R206 621 + 609 reconstructions per arm on two unseen histories. | MET |
| C2 | Ranking is bit-identical to native FTS5 at every cutoff. | R181 `score_error`/`tie_order_differences`/`rank_mismatches` zero for 6 arms × 2 corpora; R206 320 native comparisons per arm × 4 arms × 2 corpora; R206 drift 192 + 144 independent-oracle comparisons, zero mismatches. | MET |
| C3 | No query returns a false-negative candidate set. | R181 pair filters: every survivor re-verified exactly; rejection removes only candidates that provably lack a stored pair. `test_rejection.py`. | MET |
| C4 | An approximate filter never determines a BM25 score. | Filters produce an allow-set; only FTS5/position decoding produces scores. `test_rejection.py::test_scores_come_from_verification`. | MET |
| C5 | Corrupt filter data fails closed. | `read_varints` count check plus a truncation test. | MET |
| C6 | Corrupt source frames are rejected, not silently decoded. | `test_formal.py::test_corrupted_source_frame_is_rejected_not_silently_decoded` (bit flip inside a frame raises; an unrelated frame still decodes exactly). | MET |
| C7 | A tampered receipt body is rejected. | `test_formal.py::test_tampered_receipt_body_is_rejected`. | MET |
| C8 | An interrupted append leaves the previously committed state visible and retryable. | `test_formal.py::test_interrupted_append_leaves_the_previous_state_visible` (process dies at the source stage; audit still sees 1 generation; the old receipt replays; a retry succeeds). | MET |
| C9 | Identical contents are stored once and still reconstruct per revision. | `test_formal.py::test_repeated_identical_contents_are_stored_once_and_recover_exactly` (one catalog frame, four identical revisions). | MET |
| C10 | Quotient indexing counts active revision multiplicity, not distinct contents. | `test_formal.py::test_quotient_index_counts_active_revision_multiplicity`; R150/R152 df equivalence. | MET |

## Measurement

| # | claim | evidence | status |
|---|---|---|---|
| M1 | The estimated payload budget is not a physical storage budget. | R179: structural overhead median 19.2%, max 71.7% over 76 arms. | QUALIFIED — every budget is reported as measured file bytes. |
| M2 | Latency and IO numbers are warm and process-accounted, not physical device traffic. | No page-fault or device counters; `/proc/self/io` `read_bytes` are page-cache misses; `POSIX_FADV_DONTNEED` is advisory. | QUALIFIED — no cold-cache claim is made anywhere. |
| M3 | Corpus arms are measured on one identical shuffled query plan, so comparisons are paired. | R181/R206 identical query plan per arm, plan digest recorded in every file. | MET |
| M4 | Archived hosted-CI results were not read in this sprint. | No `gh` CLI or token; the artefact endpoint returns 401. | QUALIFIED — every number above is recomputed locally. |
| M5 | Correctness counts are exhaustive re-verifications, not independent samples. | 168,746 reads = all revisions × arms; 320 rank checks per arm = 4 cutoffs × 80 queries. | **corrected in this sprint** — no sampling error is implied. |
| M6 | Two CI runners are a re-execution, not an independent reproduction. | R132 ran the same code on Intel/AMD runners. | **corrected in this sprint** — the phrase "independent runner replication" is withdrawn. |

## Compression and archive

| # | claim | evidence | status |
|---|---|---|---|
| P1 | The best complete archive saves ≥25% against the matched native positional baseline. | R173 AP: 20,631,552 vs 20,684,800 B. | **NOT MET** — 0.26%. The 25% figure holds only for the index region; source storage dominates. |
| P2 | Block-coded positional storage beats external flat codecs on the index region. | R179: −5.68% / −7.50% vs SIMD-BP128 and delta-varint, payload+directory only. | QUALIFIED — index region only, never a global win. |
| P3 | A lower-byte arm dominates a faster arm. | R179: 1,256 dominance and 2,237 trade-off pairs. | **REFUTED** — trade-offs are the common case. |
| P4 | Bounded marginal source coding cuts the complete archive by 33–42% on unseen real histories. | R206: 11,779,776→6,834,858 B (41.98%, Django docs); 5,070,188→3,383,025 B (33.28%, Flask docs), matched snapshot vs marginal, same index and receipts. | **MET — new** |
| P5 | The complete archive saving is bounded by the source share of the archive, not by codec quality. | R206 region split: FTS index 5,361,664 B vs marginal payload 1,018,506 B (Django); 2,199,552 vs 818,897 (Flask). | **MET — new**; the mechanism behind P1 and P4 |
| P6 | Content-quotient indexing does not reduce the complete archive on documentation histories. | R206: +0.96% (Django) and +2.30% (Flask) complete-archive cost; R160: increases on Git/BIPs/K8s, slight decrease on CPython; R150 CLARK +1.51%. | **MET, negative** — retained; the storage case for quotient is news-like redundancy, not documentation. |
| P7 | Native Git packfiles produce smaller archives than the bounded policy. | R206: depth 1 is 9.80% / 15.68% smaller; depth 50 is 13.18% / 27.18% smaller than CDG bounded on the matched schema. | **MET** — a baseline the paper must state plainly. |
| P8 | Native Git packs do not bound worst-case reconstruction; the bounded policy does. | R206 max decode: 2.1076×/2.3223× (CDG) vs 2.8127×/4.9020× (d1) and 25.5357×/23.2800× (d50). | **MET — new**; reproduces R134/R142 on unseen corpora |

## Rejection and selection

| # | claim | evidence | status |
|---|---|---|---|
| R1 | A query-independent adjacency filter improves p95 over the frozen workload by more than 2× at a ~5% matched storage budget. | AP 388,344→105,639 µs (3.7×, +4.9%); CLARK 168,171→72,078 µs (2.3×, +4.3%). | MET on both corpora; whole workload, not held-out |
| R2 | A query-independent document-frequency positional block does not achieve this at the same budget. | AP 269,475 µs (1.44×) with source reads unchanged at 168,996; CLARK 159,467 µs (1.05×). | MET — the central comparison; both arms query-independent |
| R3 | The complete pair index is the strongest but unaffordable option. | AP 20,322 µs at +119.1%; CLARK 7,400 µs at +148.2%. | MET |
| R4 | 64-bit document fingerprints are useless for phrase rejection at this scale. | 0.5% of candidates rejected; CLARK arm dominated. | MET — negative |
| R5 | Pair selection is submodular and greedy is near-optimal. | No submodularity proof; `exact_gap` covers only the top 12 terms. | **NOT CLAIMED** |
| R6 | "Held-out" means held-out queries, not held-out corpora — and R181 has none. | R180 froze protocol A (identity split) and B (family holdout); only R182/R183 report them. R181 evaluated the complete manifest, and R174's own split is the only fitted-policy collapse. | **corrected twice (A6, A16)** — R206 is the only genuinely unseen-corpus test. |
| R7 | Rejection benefit does not depend on corpus-specific tuning. | Identical structure, budget rule and direction on AP (news revisions) and CLARK (dated articles), and it needs no training pass at all. | QUALIFIED — two English news corpora, plus R206's two documentation corpora for the archive arm |

## Execution and selection algorithms

| # | claim | evidence | status |
|---|---|---|---|
| E1 | The planner never chooses a mode it cannot execute. | `test_planner.py`: no positions without full coverage; no pair promises from an unindexed pair in a selective index; zero survivors for a missing pair in a complete index. | MET |
| E2 | Planned execution beats a fixed strategy at equal storage. | R182: planner wins 3 of 10 splits, loses up to 24% elsewhere. | **NOT MET** — negative result |
| E3 | Phrase-level joint selection beats per-term selection. | R183: `joint_coverage` wins 1 of 6 cells. | **REFUTED** — one disclosed token already rejects, so a "≥2 tokens" objective undercounts |
| E4 | Better positional objectives beat the R174 policy on held-out queries. | R183: 20% budget → 11,053 µs CLARK (15.2×), 57,009 µs AP (6.8×). | MET, with simpler objectives than the one proposed |
| E5 | Greedy is within a stated ratio of the optimum. | R183 `exact_gap` over 12 terms: 0.329 / 1.000 / 1.000 (CLARK), 0.856 / 0.992 (AP). | QUALIFIED — measured gap on a reduced problem |
| E6 | Joint storage/decode optimisation beats the strongest existing baseline. | R196/R205 | **NOT CLAIMED** — see `POSTER_FIGURES/README.md` |

## Historical evidence drift

| # | claim | evidence | status |
|---|---|---|---|
| D1 | Replaying a citation against current content frequently loses the cited line. | R206: 7.34%→1.37% (Django) and 65.54%→31.66% (Flask) of **extractable cited spans** absent from the latest revision (213/325 at Flask's first cutoff, from 328 cited occurrences; 37/504 at Django's). Both denominators are printed. | **MET — new** |
| D2 | It can also lose the document from the top ten. | R206 Flask: 131/328, 107/325, 71/325 historical top-10 documents absent from the current top-10; Django 19/507, 16/507, 9/513. | **MET — new** |
| D3 | Historical ranking differs from current ranking even when documents survive. | R206: 27–48 of 48–64 queries reorder; 27–48 of 64 (Django), 41–45 of 48 (Flask). | **MET — new** |
| D4 | The archive recovers the exact historical evidence that current content lost. | R206 Flask: 165/165 hit sources byte-exact through the marginal/quotient archive; all 159 extractable spans present. | **MET — new** |
| D5 | These queries are observational user queries. | Selected from the first cutoff's own vocabulary by salted SHA256. | **NOT CLAIMED** — source-derived synthetic probes |

## Claims that must not appear

* "25% archive savings" without "for the index region".
* "Submodular", "greedy is optimal within (1−1/e)", or any approximation guarantee.
* Any cold-cache, page-fault or physical-device IO statement.
* Any figure from the AP-100,000 or 74,364-revision scale point that is not a committed local result.
* "Independent replication" for CI reruns, or "independent samples" for exhaustive re-verification counts.
* "Answer accuracy", "hallucination reduction", or "semantic relevance" from gold-token coverage.
* "CDG is smaller than Git packs" — the opposite is measured on every corpus.
* Any poster claim sourced to R194–R196, which do not exist in the repository.
* "Zero false negatives" as a whole-system property: it is a property of the filter, conditional
  on exact verification.
