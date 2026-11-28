# Publication evidence register (R173–R184)

Every number below is traceable to a committed result JSON, a report in `research/rounds/`,
or a test in `experiments/`. Nothing is projected, interpolated or averaged across
configurations. The machine-readable form of this register is
[`FINAL_RESULTS.json`](FINAL_RESULTS.json); the sentence-level permissions are in
[`PAPER_CLAIM_LEDGER.md`](PAPER_CLAIM_LEDGER.md).

Regenerate everything in this file:

```bash
python experiments/round-184/audit.py       # writes research/FINAL_RESULTS.json
python experiments/round-184/figures.py     # writes research/PAPER_FIGURES/*.svg
```

## 1. What this sprint changed

The sprint audited the manuscript's numbers (Stage 1), re-ran the frozen architecture on two
histories no earlier round had used (Stage 3), reproduced historical evidence drift on real Git
ancestry (Stage 4), and wrote the correctness argument the implementation actually supports
(Stage 5). Six claims changed or were narrowed.

| # | earlier statement | status now | why |
|---|---|---|---|
| A1 | R132 §4.8 is "independent runner replication" | **corrected** | Two GitHub Actions runners on different CPUs are a *re-execution*, not an independent reproduction. No second person, no independent implementation, no independent machine outside CI. Renamed "runner re-execution" everywhere. |
| A2 | Counts such as 168,746 exact readbacks are evidence of statistical reliability | **corrected** | They are exhaustive re-verifications of the same revisions under several arms, not independent samples. They establish exactness, not sampling error. The register now says "exhaustive re-verification". |
| A3 | "55.90% reduction" (R136) is an archive saving | **narrowed** | It is a *source-only* SQLite saving on 74,364 revisions. The complete archive saving on the same corpus is 28.60% (R138) and 28.63% with marginal + quotient (R151). Both numbers are correct; they measure different objects. |
| A4 | R159 process `read_bytes` describe storage behaviour | **narrowed** | `/proc/self/io` `read_bytes` counts page-cache misses, not device sectors, and `POSIX_FADV_DONTNEED` does not establish a cold cache. All IO statements are "process-accounted", never "cold" or "physical". |
| A5 | R138/R141 retrieval results describe answer quality | **corrected** | Both measure gold-token / annotated-evidence presence and ranking replay. Neither measures answer correctness, hallucination rate, or semantic relevance. |
| A6 | "Held-out" in R181–R183 means held-out corpora | **corrected** | Held-out means held-out *queries* within AP and CLARK. The corpora themselves were seen during design. R184 adds genuinely unseen histories, and the language now distinguishes the two. |

The audit itself (34 recomputed claims, 8 located, 0 mismatches) is in
[`FINAL_RESULTS.json`](FINAL_RESULTS.json). A *recomputed* claim is re-derived from the raw
result file; a *located* claim only proves the published integer is present in a committed
artefact. The tiers are never merged.

## 2. New-corpus validation (R184)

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

Run through the frozen R134 harness on the R132 schema, so both sides of this table share one
schema. This is the closest faithfully reproducible external baseline in the sprint: stock
`git pack-objects` (`--window=10 --depth=D --compression=9`), entry headers charged, read back
through `git cat-file`.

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
depth 50) and CDG bounds worst-case reconstruction (≤2.33× versus up to 25.5×). This is the same
trade-off R134 reported on four technical corpora and R142 on NewsEdits; it now reproduces on
two corpora neither round saw. No storage superiority is claimed anywhere.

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

## 3. Historical evidence drift (R184, Stage 4)

Real commit ancestry, not a synthetic ordinal schedule. Queries are lexical probes selected
deterministically from the first cutoff's own vocabulary — **source-derived synthetic probes,
never observed user queries and never relevance labels**. The evidence-span rule is R138's
frozen rule (first non-empty line containing an exact casefolded phrase under word boundaries).

| corpus | cutoff | citations | cited line absent from latest | source bytes changed | queries reordered | historical docs outside current top-10 |
|---|---:|---:|---:|---:|---:|---:|
| djangodocs | 159 | 507 | 37 (7.3%) | 396 (78.1%) | 48/64 | 19 |
| djangodocs | 379 | 507 | 14 (2.8%) | 311 (61.3%) | 48/64 | 16 |
| djangodocs | 488 | 513 | 7 (1.4%) | 297 (57.9%) | 27/64 | 9 |
| flaskdocs | 38 | 328 | 213 (65.5%) | 328 (100%) | 45/48 | 131 |
| flaskdocs | 199 | 325 | 175 (54.7%) | 325 (100%) | 43/48 | 107 |
| flaskdocs | 426 | 325 | 101 (31.7%) | 285 (87.7%) | 41/48 | 71 |

Independent-oracle control: 192 (Django) and 144 (Flask) `(cutoff, query)` rankings were
recomputed on a *second, independently rebuilt* native active index; **0 mismatches**.

Archive resolution: on Flask, 36 receipts replayed through the marginal/quotient archive
recovered **165 of 165 hit sources byte-exactly**, and all 159 hits with an extractable span
contained it. The 6 remaining hits have no single line matching the phrase under the frozen
rule; they are counted, not hidden.

Reading: drift is a function of edit pressure, not of corpus size. Flask's docs were rewritten
wholesale (100% of cited revisions differ from current, 65.5% of cited lines gone); Django's
docs mostly grow by adding files, so only 1.4–7.3% of cited lines disappear even though 58–78%
of cited revisions changed bytes. A system that resolves citations against current content loses
the cited line in both cases and loses the *document* in up to 40% of Flask's historical top-10.

## 4. Claim-evidence table

| # | Claim | Evidence | Status |
|---|---|---|---|
| E1 | Block-addressable positions decode only candidate blocks and never change a rank or a reconstructed byte | R173 `probe.py`, 27 tests | Established |
| E2 | Block positions cost 2.03 B/occurrence at b512/`best`/Zstd, versus 3.21 worst codec | R173 `storage_sweep` | Established, positions only |
| E3 | Charging both sides, the best block layout is 5.1% smaller than an uncompressed SIMD-BP128 layout of the same data | R176 | Established, size only |
| E4 | Frequency index is 27.3% smaller than the best uncompressed external layout on the same postings | R176 | Established, size only |
| E5 | Cost-based selection beats document-frequency selection at equal storage | R174 | Established **in-distribution only** |
| E6 | The trained selective point does not dominate a query-independent pair filter | R181; see §5 | **Refuted as stated** |
| E7 | A query-independent adjacent-pair filter beats a workload-trained positional selection on held-out phrase queries at matched storage | R181: AP 388,344→105,639 µs at +4.9%; CLARK 168,171→72,078 µs at +4.3% vs 269,475 / 159,467 | Established, two corpora, held-out queries |
| E8 | Every rejection produces zero ranking, tie-order and df discrepancies | R181: 6 arms × 2 corpora, all zero | Established |
| E9 | 64-bit document pair fingerprints are useless at this scale | R181: 0.5% rejected | Established, negative |
| E10 | The estimated payload budget is not a physical storage budget | R179: median 19.2%, max 71.7% structural overhead over 76 arms | Established |
| E11 | Marginal source coding cuts the complete archive on two unseen histories | R184: −41.98% (Django), −33.28% (Flask) | **New, established** |
| E12 | Content-quotient indexing does not pay on documentation histories | R184: +0.96% / +2.30%; R160: 3 of 4 corpora | **New, negative, established** |
| E13 | Native Git packs are smaller but have unbounded worst-case reconstruction | R184: 9.80–27.18% smaller; 2.11×/2.32× vs 2.81–25.54× | **New, established** |
| E14 | Citations replayed against current content lose the cited line, and sometimes the document | R184 drift: 1.4–65.5% of cited lines absent; up to 131/328 historical top-10 documents absent | **New, established** |
| E15 | The archive reconstructs every cited historical source exactly | R184: 165/165 exact, 0 oracle mismatches | **New, established** |
| E16 | Archive bytes are deterministic; latencies are not | R174 (byte-identical arms), R184 formal test `test_archive_bytes_are_deterministic_across_builds` | Established |

## 5. The strongest defensible thesis

> In a versioned archive that must answer exact historical keyword queries **and** reconstruct
> any historical source byte, the binding constraint is the retrieval index, not the source
> payload. On two previously unused real histories, bounded marginal source coding halves the
> source payload yet removes only 33–42% of the complete archive, because a full-detail
> positional index is 2–3× the payload. Storage-optimal external coders (native Git packs) are
> 10–27% smaller than the bounded policy but expose 2.8–25.5× worst-case reconstruction against
> its 2.1–2.3× bound. For the retrieval side, a query-independent adjacent-pair filter buys
> 2.3–3.7× at ~5% storage on held-out phrase queries, where a workload-trained positional
> selection buys 1.05–1.44×.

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
* **Poster evidence (R194–R196) is absent from the repository.** See
  [`POSTER_FIGURES/README.md`](POSTER_FIGURES/README.md). The poster must not cite those rounds
  until they exist.
* **Generalisation beyond English technical documentation and news** is not established.

## 7. Figures

`python experiments/round-184/figures.py` regenerates all of them from committed JSON, with no
plotting dependency and no network.

| figure | content | source |
|---|---|---|
| `PAPER_FIGURES/fig1-complete-archive.svg` | complete archive by arm, both schema families, both corpora | R184 |
| `PAPER_FIGURES/fig2-worst-case-decode.svg` | max single-request decode amplification, CDG vs pack depths | R184 |
| `PAPER_FIGURES/fig3-evidence-drift.svg` | share of cited lines absent from current content, by cutoff | R184 drift |
| `PAPER_FIGURES/fig4-rejection-speedup.svg` | held-out p95 speedup from phrase rejection | R181 |
| `POSTER_FIGURES/poster-fig1-storage-vs-payload.svg` | payload versus complete archive | R184 |
