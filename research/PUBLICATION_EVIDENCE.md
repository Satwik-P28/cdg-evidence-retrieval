# Publication evidence register (R173–R206)

Every number below is traceable to a committed result JSON, a report in `research/rounds/`,
or a test in `experiments/`. Nothing is projected, interpolated or averaged across
configurations. The machine-readable form of this register is
[`FINAL_RESULTS.json`](FINAL_RESULTS.json); the sentence-level permissions are in
[`PAPER_CLAIM_LEDGER.md`](PAPER_CLAIM_LEDGER.md).

Regenerate everything in this file:

```bash
python experiments/round-206/audit.py       # writes research/FINAL_RESULTS.json
python experiments/round-206/figures.py     # writes research/PAPER_FIGURES/*.svg
```

## 1. What this sprint changed

The sprint audited the manuscript's numbers (Stage 1), re-ran the frozen architecture on two
histories no earlier round had used (Stage 3), reproduced historical evidence drift on real Git
ancestry (Stage 4), and wrote the correctness argument the implementation actually supports
(Stage 5). Sixteen statements changed, were narrowed, or were withdrawn: A1–A6 from the first
audit, A7–A14 from the post-sprint review, A15, which withdraws this sprint's incorrect
conclusion that the poster had no primary evidence, and A16, which corrects two arm labels, the
interpretation of the 13.95% figure, and the unsupported "held-out" / "workload-trained" wording
attached to R181.

| # | earlier statement | status now | why |
|---|---|---|---|
| A1 | R132 §4.8 is "independent runner replication" | **corrected** | Two GitHub Actions runners on different CPUs are a *re-execution*, not an independent reproduction. No second person, no independent implementation, no independent machine outside CI. Renamed "runner re-execution" everywhere. |
| A2 | Counts such as 168,746 exact readbacks are evidence of statistical reliability | **corrected** | They are exhaustive re-verifications of the same revisions under several arms, not independent samples. They establish exactness, not sampling error. The register now says "exhaustive re-verification". |
| A3 | "55.90% reduction" (R136) is an archive saving | **narrowed** | It is a *source-only* SQLite saving on 74,364 revisions. The complete archive saving on the same corpus is 28.60% (R138) and 28.63% with marginal + quotient (R151). Both numbers are correct; they measure different objects. |
| A4 | R159 process `read_bytes` describe storage behaviour | **narrowed** | `/proc/self/io` `read_bytes` counts page-cache misses, not device sectors, and `POSIX_FADV_DONTNEED` does not establish a cold cache. All IO statements are "process-accounted", never "cold" or "physical". |
| A5 | R138/R141 retrieval results describe answer quality | **corrected** | Both measure gold-token / annotated-evidence presence and ranking replay. Neither measures answer correctness, hallucination rate, or semantic relevance. |
| A6 | "Held-out" in R181–R183 means held-out corpora | **corrected, then narrowed again** | Held-out means held-out *queries* within AP and CLARK; the corpora were seen during design, and R206 adds genuinely unseen histories. But R181 has no held-out split at all: it evaluated all 1,439 AP / 1,320 CLARK templates of the frozen R180 manifest and reports whole-workload medians. Held-out *split* numbers exist only in R182/R183 (protocol A identity split, protocol B family holdout) and in R174's own 60/20/20 split. |
| A7 | Drift percentages are of "cited lines" | **corrected denominators** | The absent-span counts were divided by *cited document occurrences*, not by the spans in which a matching line could be extracted. Flask at cutoff 38: **213 absent of 325 extractable spans (65.54%)**, out of **328 cited occurrences**. Django at 159: **37 of 504 spans (7.34%)**, out of 507. Both denominators are now printed in every table and sentence. |
| A8 | Changed source bytes are evidence drift | **corrected** | 396 of 507 Django citations had changed bytes in the latest revision, but only 37 lost the cited line. A byte-changing edit is not a missing evidence span; the table separates the two columns and no sentence substitutes one for the other. |
| A9 | BM25 score sign and sort order | **clarified** | The scorer computes a positive magnitude and sorts by `(-score, docid)` ascending. SQLite FTS5's `bm25()` reports the negated magnitude so that *its* ascending order is best-first; the conventions are equivalent, and parity is asserted on the produced order (320 native comparisons per arm). See D8 in `FORMAL_CORRECTNESS.md`. |
| A10 | "≤2.33× worst case" is the guarantee | **corrected** | 2.1076× and 2.3223× are *measured maxima on this evaluation*. The guarantee is the admission inequality enforced per request: logical decoded bytes ≤ **2.5×** and activated compressed-frame bytes ≤ **1.5×** (`experiments/round-149/tests/test_recipes.py` asserts both). Wording now separates the bound from the observation. |
| A11 | This sprint is "R184" | **renumbered R206** | Round 184 already belongs to `research/round-165-r184-certified-corrections` (signed correction windows), which must not enter the paper. The sprint is R206: `experiments/round-206/`, `research/rounds/round-206/`. |
| A12 | Git pack results describe the integrated archive | **scope corrected** | The pack control runs on the frozen R132 schema (source + receipt sidecars, no positional index, no quotient) and is never compared with R159/R160/R206 integrated totals. Separate tables, separate sentences, no transferred percentage. |
| A13 | The R181 `positions-X%` arm is "workload-trained" | **withdrawn — it is query-independent** | The arm's terms are chosen by `cost_selection.score_terms(terms, ids, "df", {})` then a greedy budget fit: a document-frequency rule that never reads a query (`experiments/round-181/rejection.py`). Calling it workload-trained credited it with a fitted policy it does not have. Only R174's original selection was query-derived. |
| A14 | References and receipt trust | **verified / corrected** | WikECD metadata verified: A. Verma, S. Setia, G. Demartini, *Scalable Methods for Storing and Retrieving Wikipedia Revision Histories for Large-Scale Analysis*, ACM Trans. Web 20(3):1–27, 2026, DOI 10.1145/3787449. Receipts are digest commitments: they detect tampering against an externally retained head digest (R144), and v1 receipts without external retention prove internal consistency, not authenticity. |
| A16 | The `marginal / quotient` label, "feature-matched quotient effect 13.95%", and R181 "held-out" comparatives | **corrected** | The paper's §2 column printed `marginal / quotient` over the `marginal / revision` totals (6,834,858 B Django, 3,383,025 B Flask); relabelled, and the four frozen arms are now named explicitly. Decomposing the AP four-arm set gives source coding 25,487,592 B (10.39% at fixed revision index, **13.95%** at fixed quotient index) and quotient indexing 62,668,800 B (25.54% / 28.50%) — so 13.95% is a **source-encoding** saving with quotient indexing held fixed, not a quotient effect; the small-cohort 14.14% was the same mistake. R181 wording that called the positions arm workload-trained or its medians held-out is removed (A6, A13). |
| A15 | "The poster has no primary evidence" | **withdrawn** | False. R95 and R98 exist on `research/round-95-dual-binding-byte-budget` (ef5556d) and `research/round-98-qasper-dual-binding` (8396de8); R194–R196 on their own branches (7e1f022, ef209a4, dd40c3b). Five hosted JSON artefacts and two aggregate reports were recovered and re-audited. The earlier check listed locally fetched remote-tracking refs, not the remote namespace. See `POSTER_FINAL_EVIDENCE.md`. |

The audit itself (36 recomputed claims, 8 located, 0 mismatches) is in
[`FINAL_RESULTS.json`](FINAL_RESULTS.json). A *recomputed* claim is re-derived from the raw
result file; a *located* claim only proves the published integer is present in a committed
artefact. The tiers are never merged.

## 2. New-corpus validation (R206)

Two real first-parent Git histories that no earlier round used. Selection is the frozen R132
rule (last *W* commits that touch the pathspec, salted-SHA256 cohort from the baseline tree,
paths missing from any observed snapshot excluded and reported) — it is not chosen per outcome.
Source bytes are the actual Git blobs, verified against Git SHA-1 object identities and
SHA-256.

| | djangodocs | flaskdocs |
|---|---|---|
| repository | `django/django` | `pallets/flask` |
| pin | `c896b3e536e55ca6cf55515b236ba11cfda072b0` | `49943b5a94413a530761350f04e896f76e8d620e` |
| pathspec / window / cohort | `docs/**,*.txt` / 900 / 160 | `docs/**,*.rst` / 400 / 60 |
| documents / revisions | 159 / 621 | 38 / 609 |
| raw source bytes | 20,301,109 | 7,117,786 |
| independent Zstd-6 bytes | 5,978,813 | 2,549,223 |
| manifest SHA-256 | `840b3744…9efe` | `afd3f992…e588` |
| Git-tree path checks | 2,703 over 17 snapshots | 608 over 16 snapshots |
| excluded (deleted) paths | 1 | 22 |
| timestamp regressions | 0 | 0 |

### 2.1 Integrated archive: four frozen configurations

Complete finalized archive bytes (SQLite file + source sidecar, after VACUUM, WAL checkpointed).
`quotient` is the content-quotient index; `revision` is the revision index. Both share the same
scorer, ledger and receipt contract.

| arm | djangodocs B | flaskdocs B |
|---|---:|---:|
| snapshot / revision | 11,779,776 | 5,070,188 |
| snapshot / quotient | 11,845,312 | 5,148,012 |
| marginal / revision | **6,834,858** | **3,383,025** |
| marginal / quotient | 6,900,394 | 3,460,849 |

* Marginal source coding cuts the complete archive **41.98%** (Django) and **33.28%** (Flask)
  against matched snapshot coding.
* Quotient indexing **costs** 0.96% (Django) and 2.30% (Flask) here. It does not pay on
  documentation histories. This reproduces the R160 result (quotient increased size on three
  of four corpora) on two corpora it never saw, and it is retained as a negative result.
* Region split for marginal/revision: FTS index 5,361,664 B + metadata 421,888 B + payload
  1,018,506 B (Django); 2,199,552 + 331,776 + 818,897 (Flask). **The index, not the source,
  is the larger object** — the reason source-only savings never become archive savings.

Verification per arm: 621 (or 609) byte-exact source reconstructions, 320 native ranking
comparisons, 80 receipt replays, zero observed score error, identical receipt commitment
digests across all four arms (`19943eef…dce3` / `5459d17e…2d08`).

### 2.2 Native Git packfile control (matched schema)

**Scope.** This comparison is run on the frozen R132 collector schema: sources plus receipt
sidecars, **no positional FTS index, no quotient encoding**. Both sides share that schema, so the
percentages below describe *source archives only*. They must not be applied to the integrated
archive of §2.1 or to R159/R160, whose totals include a positional index and quotient encoding.
The paper reports the two families in separate tables for exactly this reason.

Run through the frozen R134 harness, stock `git pack-objects`
(`--window=10 --depth=D --compression=9`), entry headers charged, read back through
`git cat-file`.

| arm | djangodocs B | flaskdocs B |
|---|---:|---:|
| snapshot | 12,746,752 | 6,045,696 |
| bounded anchor (CDG) | 7,344,128 | 3,776,512 |
| git pack depth 1 | 6,624,082 | 3,184,306 |
| git pack depth 8 | 6,380,199 | 2,758,620 |
| git pack depth 50 | 6,375,930 | 2,750,129 |

| metric | CDG bounded | git d1 | git d8 | git d50 |
|---|---:|---:|---:|---:|
| Django max logical decode | **2.1076×** | 2.8127× | 11.3548× | 25.5357× |
| Flask max logical decode | **2.3223×** | 4.9020× | 10.8220× | 23.2800× |
| Django mean decode | **1.8739×** | 1.9897× | 3.5257× | 5.5099× |
| Flask mean decode | **1.8589×** | 2.0728× | 4.2972× | 6.2842× |

**Git wins storage on both corpora** (9.80% and 15.68% smaller at depth 1; 13.18% and 27.18% at
depth 50). CDG's *measured* maximum single-request decode is 2.1076× and 2.3223× here, against
2.81–25.54× for packs; the enforced admission guarantees are the 2.5× logical-byte and 1.5×
compressed-frame inequalities, not these observations. This is the same trade-off R134 reported
on four technical corpora and R142 on NewsEdits; it now reproduces on two corpora neither round
saw. No storage superiority is claimed anywhere, and none is claimed against Git as a complete
system.

### 2.3 Costs

| | djangodocs | flaskdocs |
|---|---:|---:|
| append median / p95 (µs) | 2,647.0 / 7,181.2 | 2,029.2 / 4,696.8 |
| source reconstruction median warm (µs) | 66.4 | 61.0 |
| source reconstruction median after reopen+advice (µs) | 287.1 | 274.7 |
| historical rank median warm (µs) | 688.8 | 568.5 |
| historical rank median after reopen+advice (µs) | 2,174.8 | 2,154.0 |
| process peak RSS (KiB) | 180,448 | 51,208 |
| ingestion `write_bytes` (marginal) | 124,547,072 | 87,896,064 |

Single execution, one runner, warm cache. Descriptive only. `peak RSS` is the process maximum at
arm end, not an isolated per-arm measurement, and is reported that way.

## 3. Historical evidence drift (R206, Stage 4)

Real commit ancestry, not a synthetic ordinal schedule. Queries are lexical probes selected
deterministically from the first cutoff's own vocabulary — **source-derived synthetic probes,
never observed user queries and never relevance labels**. The evidence-span rule is R138's
frozen rule (first non-empty line containing an exact casefolded phrase under word boundaries).

| corpus | cutoff | cited occurrences | extractable cited spans | spans absent from latest | revisions with changed source bytes | queries reordered | historical docs outside current top-10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| djangodocs | 159 | 507 | 504 | 37 (7.34%) | 396 (78.1%) | 48/64 | 19 (3.7%) |
| djangodocs | 379 | 507 | 504 | 14 (2.78%) | 311 (61.3%) | 48/64 | 16 (3.2%) |
| djangodocs | 488 | 513 | 510 | 7 (1.37%) | 297 (57.9%) | 27/64 | 9 (1.8%) |
| flaskdocs | 38 | 328 | 325 | 213 (65.54%) | 328 (100%) | 45/48 | 131 (39.9%) |
| flaskdocs | 199 | 325 | 320 | 175 (54.69%) | 325 (100%) | 43/48 | 107 (32.9%) |
| flaskdocs | 426 | 325 | 319 | 101 (31.66%) | 285 (87.7%) | 41/48 | 71 (21.8%) |

The two denominators are different objects and are never interchanged: 328 Flask citations
contain 325 spans in which the frozen rule can locate a line at all, and 213 of *those* are
absent from the latest revision.

Independent-oracle control: 192 (Django) and 144 (Flask) `(cutoff, query)` rankings were
recomputed on a *second, independently rebuilt* native active index; **0 mismatches**.

Archive resolution: on Flask, 36 receipts replayed through the marginal/quotient archive
recovered **165 of 165 hit sources byte-exactly**, and all 159 hits with an extractable span
contained it. The 6 remaining hits have no single line matching the phrase under the frozen
rule; they are counted, not hidden.

Reading: drift is a function of edit pressure, not of corpus size. Flask's docs were rewritten
wholesale (100% of cited revisions differ from current, 65.5% of extractable cited spans gone);
Django's docs mostly grow by adding files, so only 1.4–7.3% of spans disappear even though
58–78% of cited revisions changed bytes — changed bytes are not missing evidence. A system that
resolves citations against current content loses the cited line in both cases and loses the
*document* in up to 39.9% of Flask's historical top-10 citations.

## 4. Claim-evidence table

| # | Claim | Evidence | Status |
|---|---|---|---|
| E1 | Block-addressable positions decode only candidate blocks and never change a rank or a reconstructed byte | R173 `probe.py`, 27 tests | Established |
| E2 | Block positions cost 2.03 B/occurrence at b512/`best`/Zstd, versus 3.21 worst codec | R173 `storage_sweep` | Established, positions only |
| E3 | Charging both sides, the best block layout is 5.1% smaller than an uncompressed SIMD-BP128 layout of the same data | R176 | Established, size only |
| E4 | Frequency index is 27.3% smaller than the best uncompressed external layout on the same postings | R176 | Established, size only |
| E5 | Cost-based selection beats document-frequency selection at equal storage | R174 | Established **in-distribution only** |
| E6 | The selective positional point does not dominate a query-independent pair filter | R181 whole frozen workload; see §5 | **Refuted as stated** |
| E7 | A query-independent adjacent-pair filter beats a query-independent document-frequency positional block over the frozen workload at matched storage | R181: AP 388,344→105,639 µs at +4.9%; CLARK 168,171→72,078 µs at +4.3%, against 269,475 / 159,467 µs for the positions arm | Established, two corpora, whole workload; **no held-out claim** (A16) |
| E8 | Every rejection produces zero ranking, tie-order and df discrepancies | R181: 6 arms × 2 corpora, all zero | Established |
| E9 | 64-bit document pair fingerprints are useless at this scale | R181: 0.5% rejected | Established, negative |
| E10 | The estimated payload budget is not a physical storage budget | R179: median 19.2%, max 71.7% structural overhead over 76 arms | Established |
| E11 | Marginal source coding cuts the complete archive on two unseen histories | R206: −41.98% (Django), −33.28% (Flask) | **New, established** |
| E12 | Content-quotient indexing does not pay on documentation histories | R206: +0.96% / +2.30%; R160: 3 of 4 corpora | **New, negative, established** |
| E13 | Native Git packs are smaller but have unbounded worst-case reconstruction | R206: 9.80–27.18% smaller; 2.11×/2.32× vs 2.81–25.54× | **New, established** |
| E14 | Citations replayed against current content lose the cited line, and sometimes the document | R206 drift: 1.4–65.5% of cited lines absent; up to 131/328 historical top-10 documents absent | **New, established** |
| E15 | The archive reconstructs every cited historical source exactly | R206: 165/165 exact, 0 oracle mismatches | **New, established** |
| E16 | Archive bytes are deterministic; latencies are not | R174 (byte-identical arms), R206 formal test `test_archive_bytes_are_deterministic_across_builds` | Established |

## 5. The strongest defensible thesis

> In a versioned archive that must answer exact historical keyword queries **and** reconstruct
> any historical source byte, the binding constraint is the retrieval index, not the source
> payload. On two previously unused real histories, bounded marginal source coding halves the
> source payload yet removes only 33–42% of the complete archive, because a full-detail
> positional index is 2–3× the payload. Storage-optimal external coders (native Git packs) are
> 10–27% smaller than the bounded policy but expose 2.8–25.5× worst-case reconstruction against
> its 2.1–2.3× bound. For the retrieval side, a query-independent adjacent-pair filter buys
> 2.3–3.7× on the frozen workload at ~5% storage, where a document-frequency positional block
> buys 1.05–1.44×. Both retrieval arms are query-independent; R181 does not test a fitted
> policy on held-out queries, and no such claim is made.

What the thesis does **not** claim: general compression superiority, latency superiority,
answer correctness, cold-cache behaviour, or novelty of temporal retrieval, delta compression,
quotient indexing, or BM25.

## 6. Not verified, and therefore not claimed

* **AP at 74,364 revisions** was not re-executed in this sprint; only its committed JSON was audited.
* **Hosted CI artefacts** cannot be downloaded here (no token). CI status is quoted, never re-derived.
* **Cold-cache / device-sector IO** requires instrumentation unavailable without root.
* **Independent human reproduction** does not exist; every rerun is automated.
* **PISA / FastPFor / full TimIR service / WikECD service parity** were not executed in this sprint.
  xdelta3 3.0.11 and VCDIFF are reported from R131 as source-only screens, not re-run here.
* **Poster evidence R194–R196 is present and recomputed** (see §5 and
  [`POSTER_FINAL_EVIDENCE.md`](POSTER_FINAL_EVIDENCE.md)); the earlier sentence here claiming it
  was absent is withdrawn as A15. What remains unverified is the R205 hosted adaptive planner,
  which has only a transcribed aggregate.
* **Generalisation beyond English technical documentation and news** is not established.

## 7. Figures

`python experiments/round-206/figures.py` regenerates all of them from committed JSON, with no
plotting dependency and no network.

| figure | content | source |
|---|---|---|
| `PAPER_FIGURES/fig1-complete-archive.svg` | complete archive by arm, both schema families, both corpora | R206 |
| `PAPER_FIGURES/fig2-worst-case-decode.svg` | max single-request decode amplification, CDG vs pack depths | R206 |
| `PAPER_FIGURES/fig3-evidence-drift.svg` | share of cited lines absent from current content, by cutoff | R206 drift |
| `PAPER_FIGURES/fig4-rejection-speedup.svg` | p95 speedup from phrase rejection over the frozen workload (not held-out) | R181 |
| `POSTER_FIGURES/poster-fig1-storage-vs-payload.svg` | payload versus complete archive | R206 |

## 5. Poster evidence (restored)

An earlier version of this register concluded that the poster had no primary evidence. That was
false — the rounds exist on separate remote branches — and it is withdrawn as A15. The consolidated
package is `POSTER_FINAL_EVIDENCE.md`, audited by `experiments/round-206/poster_metrics.py`
(60 assertions, 0 failures).

| round | artefact here | tier |
|---|---|---|
| R95 SciFact bound budgets | `research/rounds/round-95/report.md` | transcribed aggregate (CI 44457395997) |
| R98 QASPER bound budgets | `research/rounds/round-98/report.md` | transcribed aggregate (CI 44458788401) |
| R194 decode-constrained accessibility | `research/rounds/round-194/hosted-qasper.json` | recomputed (CI 46183348983) |
| R195 bounded partitions | `research/rounds/round-195/hosted-qasper.json` | recomputed (CI 46183598115) |
| R196 three simultaneous caps | four `hosted-19[67]-*.json` | recomputed (CI 46183860963) |

Recomputed poster results, in one place:

* **Capacity (R95, R98)**: +10.11 and +13.48 points Recall@10 at 6 and 8 MiB on SciFact; +6.91 and
  +5.11 points on QASPER paper-balanced. Storage savings 36.58% and 18.82% on the full corpora.
* **Collapse (R194)**: the top-ten candidate list is fixed, so every layout retrieves the same
  664 of 888 gold paragraphs. At 4,096/8,192 bytes, group-8 blocks cost 10.80% fewer archive bytes
  than group-1 and **materialize** 126 fewer of the 594 reachable hits; whole-paper blocks
  materialize 13 and leave 986 of 1,005 queries empty. Retrieval and materialization are separate
  numbers and are reported separately (A16).
* **Bounded gain (R195)**: against the same 664/888 retrieval ceiling, DP 4096 penalty 4 matches
  the matched-schema individual arm at 594/888 materialized hits for 7.56% fewer bytes and 47.56%
  more decoded bytes.
* **Loss (R196)**: the compact independent layout beats every grouped layout at both caps
  (514.5/589 vs at most 512/586.5); paired, the best grouped arm wins 1, ties 1, loses 6 of 8.

**Do not mix these into the paper.** The poster rounds are a separate empirical study; the signed
correction-window research on `research/round-165-r184-certified-corrections` must not enter either
document.

The `.json` result files written before the renumbering still contain `"round": 184`. They were not
edited: the data are unchanged, and rewriting an evidence file to match a later label is worse than
recording the mismatch.
