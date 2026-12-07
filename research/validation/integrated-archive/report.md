# Integrated Archive Claim Validation — report

**Disposition: `CLAIM NARROWED`.** The broad claim fails: no formulation of it reaches the §10
criterion of ≥20% lower complete archive storage against the strongest applicable matched storage
incumbent on two authentic corpus families. A smaller result survives, and it is a deduplication
result rather than a compression one.

**Subordinate status (not the primary disposition): `BLOCKED` on data.** The prospective
confirmation protocol is delivered unexecuted because no authentic corpus, no generated archive and
no compiled FTS5 extension exist in this environment, and acquiring them was not authorized.

| Item | Value |
| --- | --- |
| Base commit | `66642b93c674a4823bd8aff16134228c02399c85` |
| Base tree | `c14ee065451b22a0d936b1fda98e72ff8386ee38` (the approved Phase 0.2A archival tree) |
| Branch | `research/integrated-archive-claim-validation` |
| Head | the commit that adds this report to that branch; SHA reported in the pull request body |
| Assignment | `chatgpt-review-152.md` §§10–12 |
| Merged? | No. Not merged, not self-approved. |

---

## 1. Scope compliance

| Restriction | Status |
| --- | --- |
| No new production algorithm | Honoured. Nothing under `benchmarks/integrated`, `experiments/` or `src/` was modified; the only new code is an offline read-only reconstruction script. |
| No external dataset acquisition | Honoured. No clone, download or network fetch was performed. |
| No paid resources | Honoured. Nothing was purchased or rented. |
| No prospective confirmation campaign | Honoured. The protocol is prepared and frozen, not run. |
| Do not reopen Phase 0.2A | Honoured. Phase 0.2A remains REJECT at `66642b93`; nothing here revisits it. |
| Phase 0.1 archived | Untouched. |
| Do not modify previously submitted papers | Honoured. No file under `research/paper` or `research/proposals` was changed. |
| Do not mix issue #151 maintenance into the result | Honoured. #151 (dependency pinning, host metadata) is referenced only as an observed gap in §6 of this report; no fix was attempted. |
| Coordinate with issue #114 | Honoured. §7 maps every §7 control onto #114's requirements; no new campaign, tracker entry or overlapping experiment was created. |

---

## 2. Method

The assignment says to read the implementations and artifacts rather than the reports. That is what
was done, in this order:

1. **Implementations read in full:** `experiments/round-151/joint_archive.py` (299 lines),
   `experiments/round-129/independent_archive.py` (307), `experiments/round-130/matched_archive.py`
   (352), plus `experiments/round-147/integrated_pack.py` where R147's provenance and the Git
   reference are produced, and the R152/R153/R155 drivers by structure and field names.
2. **Every committed result artifact for R129, R130, R142, R147–R155** was loaded and normalised
   (24 JSON files). Text reports for R150–R156, R129 and R130 were read.
3. **A read-only reconstruction script** (`reconstruct.py`, committed here) restates every byte
   total, delta, percentage, factorial effect and cross-round identity from the committed raw
   counts. It does not rebuild an archive, read a corpus or fetch anything.
4. **The repository's own regression suite was executed** — the only executable evidence available
   here. It exercises the engine's contracts, not the round archives.
5. **§7 baselines were mapped onto existing code**, and the missing controls (C, G) were identified
   rather than implied.

What this method cannot do: re-measure a byte of any archive, re-issue a receipt, or re-time a query.
Every number below is either arithmetic on a committed total or a count reported by the original run.

---

## 3. Findings

### F1 — The 28.63% is real arithmetic, and it is almost entirely index deduplication

R151 is a clean 2×2 factorial (source-frame policy × index policy), and it separates exactly:

| Arm | Source policy | Index | Total bytes | Payload | Overhead (total − payload) | Index rows | Frames |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| A | bounded_anchor | per-revision | 220,334,630 | 52,029,958 | 168,304,672 | 74,364 | 45,715 |
| B | marginal | per-revision | 219,925,031 | 51,804,679 | 168,120,352 | 74,364 | 41,535 |
| C | bounded_anchor | quotient | 157,665,830 | 52,029,958 | 105,635,872 | 41,282 | 45,715 |
| D | marginal | quotient | **157,256,231** | 51,804,679 | 105,451,552 | 41,282 | 41,535 |

- Total effect D − A = **−63,078,399 B = −28.6285%** — the reported 28.63% reproduces exactly.
- Index main effect **−62,668,800 B = 99.35%** of the total effect.
- Source-policy main effect **−409,599 B = 0.65%** of the total effect.
- **Interaction: exactly 0 B.** The quotient saving is identical to the byte (−62,668,800) under both
  source policies; the source saving is identical (−409,599) under both index policies. The two
  factors are additive in this implementation, which is what makes the attribution above safe.
- Payload is **unchanged** by the quotient factor: 52,029,958 B in A and C.
- 99.64% of the effect comes from overhead, 0.36% from payload. The quotient factor removes 33,082
  index rows at **1,894 B per removed row** (62,668,800 / 33,082).

The smaller cohort agrees: 10,009 revisions, 30,525,461 → 21,829,535 = **−28.4875%**, index factor
−8,663,040 (99.62% of the effect), source factor −32,886, interaction 0.

**Why the rows are removable at all:** all arms store the source twice — compressed in the frame
pack, and uncompressed as the FTS5 `docs.body`. Arm A writes one `docs` row per generation; arm D
writes one row per distinct content and maps generations to it through `content_catalog`/`content_map`.
The saving is the second copy of repeated text, plus its index postings.

### F2 — The saving is a property of the corpus, not of the architecture

| Corpus | Revisions | Distinct contents | Duplicate ratio | Quotient index vs per-revision |
| --- | ---: | ---: | ---: | ---: |
| AP | 74,364 | 41,282 | 44.49% | **−45.11%** |
| AP | 10,009 | 5,651 | 43.54% | −43.27% |
| CLARK | 1,161 | 1,157 | 0.34% | **+1.50% (larger)** |

CLARK is the decisive negative: with almost no duplicate content the catalog is pure overhead and the
quotient index is larger. Any statement of the claim must carry the duplicate-content ratio, because
the mechanism is content-addressed deduplication — prior art in Git packfiles, CAS and repetitive-index
literature — not a new compression scheme.

### F3 — The source-compression layer does not beat the strongest matched control

On the two authentic Git histories (R130, nine arms, identical schema and index):

| Policy | CPython bytes | BIPs bytes | Depth | Decode amplification |
| --- | ---: | ---: | ---: | ---: |
| snapshot (A) | 9,166,848 | 7,589,888 | 0 | 1.00 |
| prev_budget / prev1 | 6,881,280 | 5,943,296 | 1 | 1.47 |
| anchor8 | 5,279,744 | 4,849,664 | 1 | 1.81 |
| **bounded_anchor (CDG)** | **5,210,112** | **4,780,032** | **1** | **1.86** |
| prev8 | 5,152,768 | 4,710,400 | 8 | 4.03 |

- vs snapshot: **−43.16% / −37.02%** (the published figures) — but snapshot is the weakest control.
- vs prev_budget: −24.29% / **−19.57%** — one family below the 20% threshold.
- vs anchor8: **−1.32% / −1.44%**.
- vs prev8: **+1.11% / +1.48% — CDG's archive is larger.**

CDG is the smallest **depth-1** archive and is Pareto-non-dominated within its decode bound. It is not
the smallest archive. Whether `prev8` counts as admissible depends on whether bounded decode depth is
part of the contract — a modelling choice, not a measurement, which the protocol now freezes explicitly.

### F4 — The integrated archive does not beat generic version control on storage

R142 recorded Git packs over the same 74,364 revisions and R147 carries them forward:

| Artifact | Bytes |
| --- | ---: |
| `git_pack_depth1` | **214,888,975** |
| `git_pack_depth8` | 215,040,168 |
| `git_pack_depth50` | 214,965,895 |
| R142 `bounded_anchor_coalesced` | 215,190,054 |
| R147/R151 bounded_anchor archive | 220,334,630 |

The depth-1 pack is **2.47% smaller** than the integrated archive. It carries no positional index, no
rank ledger, no receipts and no snapshot metadata, so it is **not a correctness-equivalent incumbent**
and must not be reported as one — but it does show that the source-compression layer on its own adds
nothing over standard delta storage. Any storage claim has to be scoped to "archive that also carries
a positional index and evidence receipts".

### F5 — Latency: the published speedup is a legacy-versus-optimized artifact (required reconciliation)

| Measurement (AP 74,364, same manifest and query plan) | Median | p95 | Batch (64 receipts) |
| --- | ---: | ---: | ---: |
| R151 arm A (legacy `tp.issue`) | 43,127.7 µs | — | 3,380,234 µs |
| R151 arm D (quotient) | 1,558.7 µs | — | 767,601 µs |
| R153 `legacy` | 21,710.8 µs | 25,412 µs | 1,732,000 µs |
| R153 `fast_revision` (optimized incumbent) | **1,103.0 µs** | 6,328.0 µs | 452,519 µs |
| R153 `quotient` | 1,128.3 µs | 5,841.2 µs | 435,356 µs |

- R151's 43.128 → 1.559 ms is **27.67×**; R153's legacy → quotient is **19.24×**.
- Against the optimized revision path, quotient is **+2.30% at the median**, **−7.69% at p95**, and
  **−3.79% on batch replay**.

The large ratios compare a path that loads the full rank ledger with a path that does not. R152's own
report already flags the 27.67× as confounded by ledger loading. **The legacy-to-quotient speedup must
not be carried forward as an inherent quotient-index advantage.** What survives is narrow: the quotient
path pays ~2.3% more median latency and buys ~7.7% lower p95 and ~3.8% faster batch replay.

### F6 — Fragment and posting compaction is negative or corpus-specific

| Round / cohort | Arm | vs compact raw index |
| --- | --- | ---: |
| R154 AP 74,364 | cdc64 / cdc32 / fixed32 | +21.63% / +58.41% / +136.85% |
| R154 AP 10,009 | cdc64 | +28.17% |
| R154 CLARK | cdc64 | +65.34% |
| R155 AP 74,364 | halo64 / bridge128 / bridge64 | **−4.89%** / −0.88% / +10.52% |
| R155 AP 10,009 | halo64 | +0.79% |
| R155 CLARK | halo64 | +32.53% |

The single positive (`halo64`, 4.89% below the compacted raw index on full AP) costs **2.20× median**
and **4.44× p95** query latency (378 → 832 µs; 3,095 → 13,737 µs) and reverses sign on both other
cohorts. That is a storage/latency trade-off on one cohort, not a storage result.

### F7 — Correctness evidence is strong but was not re-executed

Zero exactness mismatches are reported everywhere: R151 74,364 source readbacks + 256 rank checks +
64 batch replays + 16 pinned checks per arm; R129 355/395 readbacks and 320 receipt checks per policy;
R130 nine policies with per-policy `max_score_error = 0`; R153 768 checks; R152 960 per policy at
74,364. Every receipt is bound to cutoff, phrases, op, `df`, active counts, chained ledger prefix and
per-hit source digest.

This is the best-supported part of the evidence base and it is the part least affected by the storage
argument. It is nevertheless grade **A**: the counters were produced by the original runs and the
receipt bodies were never persisted, so no third party can re-derive them from the committed JSON.

### F8 — The two accounting bases are not reconciled anywhere, and the gap is quantifiable

| Quantity | Bytes |
| --- | ---: |
| R151 arm D complete-archive overhead (total − payload) | 105,451,552 |
| R152 AP `raw` quotient index-only total | 79,261,696 |
| Residual = provenance/metadata present in R151 but not in R152's build | **26,189,856** |
| Residual per revision (74,364) | **352.2 B** |

R151's complete archive decomposes approximately as 79,261,696 (index basis) + 26,189,856
(provenance/metadata) + 51,804,679 (compressed source pack) ≈ 157,256,231 B, with a 184,320 B residual
from catalog/page differences. This is a reconciliation of two different builds, not an identity — and
no round has ever published it. It matters because an index-only number (R152's 45.11%) and an
archive number (R151's 28.63%) have been discussed in the same breath.

### F9 — Deriving the missing control shows how little of the headline is source compression

Control C (quotient index over independent compressed snapshots) was never built as an arm. Because the
factorial is exactly additive, it can be estimated:

- snapshot payload (R148) 77,308,655 B + quotient overhead 105,451,552 B = **182,760,207 B**;
- versus arm A 220,334,630 B → **−17.05%**, with no source compression at all;
- versus arm D 157,256,231 B → +16.22%.

So roughly 17 of the 28.6 percentage points are available to anyone who deduplicates the index,
independently of CDG's source-frame work. This estimate is labelled as an estimate and must be measured
before any claim rests on it.

---

## 4. Review of the §10 acceptance criteria

| # | Criterion | Evidence | Verdict |
| --- | --- | --- | --- |
| 1 | ≥20% lower complete archive storage vs the strongest applicable matched incumbent, on ≥2 authentic families | Best authentic-family results: −1.32%/−1.44% vs anchor8; **larger** than prev8; one family at 19.57% vs prev_budget. The 43%/37% figures use the depth-0 snapshot. | **NOT MET** |
| 2 | Zero observed exactness mismatches in source reconstruction, retrieval outputs and evidence binding | Zero reported everywhere across ~76k readbacks and >2k rank checks; not re-executed. | **MET as observed** |
| 3 | Full accounting of source, indexes, revision mappings, metadata, receipts, sidecars | Complete-archive totals include them, but R151 has no per-table breakdown and the 352 B/rev provenance layer is unreconciled between R151 and R152. | **PARTIAL** |
| 4 | Query-latency and ingestion comparison against the strongest optimized paths, not legacy | R153 provides `fast_revision`; quotient is 2.30% slower at the median. | **MET** (reported against the optimized path) |
| 5 | Explicit reporting of tail latency, memory, decoded amplification, dependency depth | Tail latency ✔ (R153 p95), amplification ✔ (mean/max), depth ✔ (asserted ≤1, R130 depth counts). **Memory: no round records peak RSS or any memory metric.** | **PARTIAL** |
| 6 | Independent reproduction with pinned manifests and experiment dependencies | Manifests are pinned and cross-round consistent; **no reproduction was performed**, and no dependency pin exists for these rounds (cf. issue #151 item 1). | **NOT MET** |
| 7 | A storage advantage with latency degradation is a trade-off, never dominance | Every result here is presented as a trade-off; no dominance claim is made. | **SATISFIED** |

Criterion 5's memory gap and criterion 6's absence of reproduction are both recorded rather than
papered over: neither can be closed in an environment without corpora, and neither was assumed.

---

## 5. Verification performed

Every command run for this validation, with its actual result. Failures are included.

| # | Command | Result |
| --- | --- | --- |
| 1 | `git checkout -q -b research/integrated-archive-claim-validation 66642b93…` | branch created at base; `rev-parse HEAD` = `66642b93…`; tree = `c14ee065…` |
| 2 | `wc -l experiments/round-{151,129,130}/*.py` | 299 / 307 / 352 lines |
| 3 | Python introspection of 7 result artifacts (key structure dump) | established field names; confirmed R129/R130 store `sqlite_bytes`+`payload_bytes`, R151 `total_archive_bytes`+`payload_bytes`, R152/R154/R155 `physical_table_bytes` |
| 4 | `reconstruct.py --summary` (1st run) | **failed**: `KeyError: 'index_rows'` — script defect (normaliser omitted the field) |
| 5 | `reconstruct.py --summary` (2nd run) | **failed**: `NameError: name 'g' is not defined` — script defect in the summary builder |
| 6 | `reconstruct.py --summary` (3rd run) | **failed**: `KeyError: 'cpython'` — script defect in the same builder |
| 7 | `reconstruct.py --out /tmp/ir.json` | ran; **26 checks, 24 passed, 2 failed** |
| 8 | inspection of the 2 failures | both were `r130_*_anchor8`: expected `+1.32%`, observed `−1.32%`. The committed bytes show bounded_anchor is 1.32%/1.44% **smaller** than anchor8. The error was in this validation's working summary, not in the artifacts. Expectations corrected. |
| 9 | `.venv/bin/python -m unittest discover -s tests/integrated -p 'test_*.py'` | **177 tests, 2 failures, 1 skipped, exit 1** — both failures `test_baseline_contract.NativeFts5Contract`, raised because no compiled FTS5 extension is available |
| 10 | `CDG_ALLOW_MISSING_NATIVE=1` + same suite | **177 tests, OK (skipped=3), exit 0** |
| 11 | `git log -1 --format=… -- <each artifact>` | all round artifacts and implementations entered in `e420d47` |
| 12 | digest extraction from R129/R152/R154/R155 artifacts | BIPs manifest `4108f00c…`, CLARK `1567b6c7…`, AP-10009 `2788f97b…` (three fabricated placeholder digests in a draft of `confirmation-protocol.json` were replaced with these committed values) |
| 13 | `reconstruct.py --out …/independent-reconstruction.json --summary` (final) | **26 checks, 26 passed, 0 failed, 0 unavailable**, exit 0 |

The suite result is the documented environment condition, not a contract violation:
`tests/integrated` fails closed so a missing native baseline cannot pass silently, and the run
reproduces R156's recorded outcome (177 tests; 2 failures without the extension, OK with it). It
exercises the engine's contracts, **not** any archive from R129–R155.

Reproduce the reconstruction with:

```bash
.venv/bin/python research/validation/integrated-archive/reconstruct.py \
  --out research/validation/integrated-archive/independent-reconstruction.json --summary
```

---

## 6. Evidence that could not be found

| Missing | Consequence | Recorded in |
| --- | --- | --- |
| Authentic corpora (CPython, BIPs; CLARK) | No archive can be rebuilt, no receipt re-issued, no query re-timed. All authentic-family numbers are restatements. | `artifact-inventory.json` → `corpora` |
| AP cohort | Same. Also non-authentic, so it could not satisfy the two-family requirement even if present. | same |
| Generated archive databases | No surviving artifact can be re-audited or re-measured. | `artifact-inventory.json` → `archives` |
| Compiled `cdgfts` extension | Two baseline-contract tests fail closed; no index can be built. Source (`cdgfts.c`) is present. | `artifact-inventory.json` → `extension` |
| R151 per-table byte breakdown | The 105.5 MB overhead can only be split as "index + metadata", not by table. R152/R154/R155 have `physical_table_bytes`; R151 does not. | `independent-reconstruction.json` → `availability.missing` |
| Per-observation timing arrays, receipt bodies, crash records | Distributions and individual checks cannot be re-derived; only scalars exist. | same |
| Peak memory of any arm | Acceptance criterion 5 (memory) cannot be evaluated for any round. | same |
| GitHub Actions artifacts / job logs | Referenced by R152 (`a933b49e`, run 45881355795) but not retrievable here and not downloaded (no new storage/compute authorized). | same |
| R142 Git pack construction details | The 214,888,975 B reference cannot be re-derived; no pack files, no recorded git command/version. | same |

No authentic-data substitute was used, and no synthetic cohort was promoted into the authentic set.

---

## 7. Coordination with issues #100, #114, #115, #151

- **#114** (matched compressed-index baselines; static snapshot vs versioned retention; freeze
  tokenization, hashes, cost, exactness, recall) is the issue this work belongs to. `baseline-contract.md`
  §7 maps every control A–G onto existing executable code and states which are missing (C, G). The
  protocol in `confirmation-protocol.json` is the smallest run that would answer #114's question for the
  archive direction, and it deliberately does **not** add a new campaign or tracker entry.
- **#100** (exact column interning, RQ-CDG-001) is a different sub-project on a different branch; it was
  read for scope and not duplicated. Its negative/positive status is unchanged by this validation.
- **#115** (Dec 3–4 campaign) is a coordination plan, not evidence; no experiment was resumed or
  duplicated here.
- **#151** (SciPy pinning, host metadata vs measurements, stale prose, estimator statement) is *not*
  mixed into this result. Its item 1 is cited once, in §4 criterion 6, because the absence of dependency
  pins is a real obstacle to independent reproduction of R129–R155. No fix was attempted.
- **No previously submitted paper, proposal or archived artifact was modified.**

---

## 8. Resource use

| Resource | Used |
| --- | --- |
| Monetary cost | **$0** — no paid API, compute, storage or service |
| External data downloads | **0 bytes** — no clone, no dataset fetch, no Actions artifact |
| New dependencies installed | none (existing `.venv`, Python 3.12.x, SQLite 3.45.1) |
| Compute | ~5 minutes wall clock: two 177-test suites (~71 s each) plus 7 reconstruction runs (<1 s each) |
| Storage written | ~60 KB of deliverables plus the reconstruction script |
| Network | none |

This is within the authorization: no prospective campaign was run, so the whole cost is reading,
arithmetic and the repository's own test suite.

---

## 9. Disposition

### Per §12: `CLAIM NARROWED`

> The broad claim fails, but a smaller defensible result survives.

**Why the broad claim fails.** The claim as specified requires ≥20% lower complete archive storage
against the strongest applicable matched storage incumbent on ≥2 authentic corpus families. On the only
authentic families available, the advantage over the strongest matched controls is 1.32%/1.44% (best
depth-1 control), one family misses 20% against a same-gate predecessor control (19.57%), and CDG's
archive is *larger* than the best admissible depth-8 chain and larger than a plain Git depth-1 pack. The
43%/37% figures that do clear 20% are measured against a depth-0 snapshot, which §7 and §10 both
disallow as the incumbent. The 28.63% headline is measured on a corpus whose chronology is synthetic and
whose duplicate-content ratio (44.49%) is what produces the effect; it was never measured on an authentic
family at all.

### The smaller result that survives

1. **A deduplication result with a measured mechanism split.** On a 74,364-revision corpus with 44.49%
   repeated content, replacing a per-revision positional index with an exact-content quotient index
   reduced the complete archive from 220,334,630 B to 157,256,231 B (−28.63%), with the source payload
   unchanged by that factor, the 2×2 interaction exactly zero, and 99.35% of the effect attributable to
   index deduplication. The source-frame contribution is 0.65%.
2. **A Pareto statement, not dominance, on authentic histories.** Bounded-anchor source compression is
   the smallest depth-1 archive in a nine-arm matched comparison: 1.32% (CPython) and 1.44% (BIPs) below
   the best depth-1 anchor control, 24.29%/19.57% below an immediate-predecessor delta, while a depth-8
   chain is 1.11%/1.48% smaller at 2.2× the decoded amplification.
3. **A latency correction.** Quotient indexing is not a faster query path: +2.30% median, −7.69% p95,
   −3.79% batch against the optimized revision path. The reported 19×–28× figures are legacy-versus-
   optimized and are withdrawn as evidence of a quotient advantage.

**What must not be claimed** (detailed in `claim-ledger.md` → "Claims that must not be made"): a 20%+
reduction on two authentic families; that the 28.63% is compression; that quotient indexing is 19–28×
faster; that the quotient index generalises (CLARK is +1.50%); that the archive beats Git on storage
(it is 2.47% larger); that fragment compaction lowers storage (3 of 4 arms larger); that index-only
savings transfer to complete archives (352 B/rev unreconciled).

### Subordinate status: prospective confirmation `BLOCKED`

The smallest experiment that could falsify the narrowed claim is specified and frozen in
`confirmation-protocol.json` — two authentic families, two arms, one incumbent, fixed thresholds, fixed
stopping rules, declared modelling choices. It cannot be executed here because the corpora, the archives
and the extension are absent, and acquiring them is not authorized. The smallest acquisition request is
recorded (two public repositories at already-pinned commits, ~65 MB download estimate, ~400 MB storage,
~1 CPU-hour, **$0**, no external service); it is a request, not an action taken.

Note that the frozen protocol would not rescue the broad claim even if run: it declares `anchor8` as the
incumbent under a depth-≤1 contract, and the committed evidence already shows a 1.3%–1.4% advantage
against it. Running it would produce a well-attributed measurement, not a different disposition.

### What would change the disposition

- **To `CLAIM SUPPORTED`:** evidence that on two authentic families the integrated archive is ≥20%
  smaller than an incumbent satisfying O1–O10 *and* the depth contract, with the duplicate-content ratio
  reported, plus the missing memory and reproduction evidence. Nothing in the committed artifacts
  suggests this is close: the best authentic result is 1.4%.
- **To `CLAIM REJECTED`:** a measurement showing the quotient saving vanishes when the source is not
  double-stored (e.g. an FTS5 external-content index over the compressed pack). F9 estimates only ~17 of
  the 28.6 points survive without source compression, and a single-store comparator has never been
  built; this validation did not build one and does not claim the result would vanish.
- **To execution of the protocol:** the acquisition in §6 being authorized.

### Recommended next action

Do not start another algorithm-development phase. Treat the integrated archive as an **engineering
result with a narrowly scoped publication claim** (deduplication of a positional index over a versioned
collection, with an exactness and receipt contract that is genuinely well tested), and, if independent
reproduction is wanted, authorize the two-repository acquisition above. The one experiment most likely to
change the picture is not in the protocol: a single-store comparator that indexes the compressed archive
without duplicating the text, which would measure how much of the 28.63% is an artifact of the current
schema. That is proposed here, not implemented.

---

## 10. Deliverables

| File | Contents |
| --- | --- |
| `claim-ledger.md` | 11 claims × 13 required fields, plus a summary verdict table and a "claims that must not be made" list |
| `baseline-contract.md` | Contract obligations O1–O10, controls A–G, fair-comparison rules, index-only vs complete separation, resolution of the strongest matched incumbent |
| `artifact-inventory.json` | 25 result artifacts with SHA-256, implementations, corpora availability, missing raw records, acquisition request |
| `independent-reconstruction.json` | Machine-checked reconstruction: 26 checks (26 pass), factorial effects, attribution, cross-round identities, availability |
| `confirmation-protocol.json` | Frozen prospective experiment: corpora, controls, thresholds, units, analysis, stopping rules, declared modelling choices, blocker |
| `reconstruct.py` | The read-only script that produces `independent-reconstruction.json` |
| `report.md` | This document |
