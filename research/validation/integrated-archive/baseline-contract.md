# Baseline contract for the integrated archive claim

The contract that fixes, **before any confirmation run**, what the claim compares, what obligations a
comparator must meet, what the incumbent is allowed to do, and what would count as a win. Written to
be hard to move after the fact.

Second review cycle. Corrected here: the incumbent resolution (the Git arm is a retrieval-equivalent
archive, not a bare pack), control F's direction, the missing-control estimates, the eligibility
gates, and the cross-build accounting. The O1–O10 obligation set is unchanged in meaning, so
`confirmation-protocol.json`'s references to it remain valid.

Everything derives from the committed implementations and artifacts at base
`66642b93c674a4823bd8aff16134228c02399c85`.

---

## 1. Claim parameters

| # | Parameter | Value |
| --- | --- | --- |
| P1 | **Claim under test** | On at least two authentic document families with real chronology, the complete archive is ≥20% smaller than the strongest applicable matched storage incumbent. |
| P2 | **Unit of measurement** | Total committed on-disk bytes after `VACUUM`: SQLite database + side frame pack + every auxiliary file the design requires. Nothing excluded. |
| P3 | **Invariant across arms** | Source bytes, revision order and identity, tokenizer and analyzer, snapshot/reopen semantics, receipt format and content, query results, durability contract (O1–O10). |
| P4 | **May differ** | Only the storage representation: source frames, index organisation, and their supporting tables. |
| P5 | **Comparator strength** | The strongest applicable matched control, never the weakest. A control that omits deltas entirely is admissible for *source-layer* claims and **not** for the archive claim. |
| P6 | **Corpus authenticity** | Real document histories with true revision order. Synthetic sequences may test mechanisms; they may not support the archive claim. |
| P7 | **Execution validity** | The comparison runs only where the native FTS5 extension is present and the contract tests pass; results from a bypassed backend cannot support the claim. |
| P8 | **Reporting** | Every arm reports total, payload, overhead, index rows, decode/activation bounds and depth; every latency figure names its comparator and its statistic. |

---

## 2. Contract obligations (O1–O10)

A comparator is **correctness-equivalent** only if it satisfies O1–O10. A comparator satisfying a
strict subset is reported separately and is never described as a correctness-equivalent incumbent.

| # | Obligation | Operationally | How the project tests it |
| --- | --- | --- | --- |
| **O1** | Identical original source bytes | Every retained revision reconstructs byte-for-byte from the archive alone. | SHA-256 per revision in `versions.digest`; full readback per generation (`audit`), plus `origin.blob_sha1` re-derived with the Git header against the pinned manifest. |
| **O2** | Identical retained revisions | Same generation sequence, same path identity, same ordinal; nothing dropped to save bytes. | Row counts equal generation count; ordinal contiguity; `validity` and `active_stats` recomputed independently. |
| **O3** | Identical document and revision identities | Queries identify the same revisions by the same ids, not by a surrogate that changes the answer. | `issue` returns `g, article, ordinal, source_sha256`; receipt bodies compared across arms for exact equality. |
| **O4** | Equivalent tokenizer and query semantics | Same token boundaries, same phrase definitions, exact overlapping counts (not `highlight()`'s merged ranges). | `cdg_token_count`/`cdg_count`; `tests/integrated/test_baseline_contract.py` pins overlapping counts and a deliberate negative; unicode61 diacritics pinned. |
| **O5** | Equivalent historical snapshot selection | As-of-generation semantics identical: an inactive revision must not appear at a cutoff and must appear at every later one until superseded. | `validity(start_g, end_g)` and `active_stats` recomputed in `audit`; queries at all four observed cutoffs. |
| **O6** | Exact overlapping phrase counts | `df`, per-document term frequency and document length equal the oracle's. | `active_oracle` rebuild + `native()` brute force at every cutoff; `max_score_error` per arm; 256–11,520 checks per configuration. |
| **O7** | Equivalent ranking where supported | Same scorer, `k`, scores to floating-point exactness, tie-break order. | `verify()` compares `(g, score)` lists exactly; floats transported as hex. |
| **O8** | Original byte evidence spans where claimed | Any span an evidence receipt claims maps to original bytes at a stated offset in the reconstructable source. | R156 spans are span-level; archive rounds bind at revision granularity (whole source digest), **not** span granularity — gap G1, and unaffected by the Git correction. |
| **O9** | Equivalent receipt and provenance obligations | Receipt binds cutoff, phrases, op, `k`, phrase `df`, active counts, ledger prefix hash, per-hit source digest and origin commit/timestamp/blob; verifiable after `VACUUM`, reopen and from a pinned snapshot. | `issue` → `pv.FORMAT`; `batch` replays and asserts byte-identical bodies/digests; `verify_batch`; R129/R130 replay at pinned, fresh and reopened states. |
| **O10** | Equivalent durability and recovery assumptions | Same atomic-commit boundary, same ambiguous-commit reconciliation, same post-fault consistency. | `die()` fault injection at 10 writer stages per policy in subprocesses, then generation/audit/origin/visibility/readability checks. |

Two obligations are **not** in the contract and must not be assumed by either side: publisher
authentication (receipts bind a caller-supplied digest, not a signature) and tamper-evidence of the
index (no untrusted-index completeness proof; R151's limitation list says so).

---

## 3. Incumbent resolution — corrected

The first version treated the Git arm as a bare pack, which made the incumbent look 2.47% worse and
made a cross-build comparison look valid. Both errors are corrected here.

**What the Git arm actually is.** `experiments/round-142/news_native_pack.py` copies the finalized
archive, replaces the source representation with Git SHA-1 pointers, drops `pack_state`, and charges
the pack, its index and aux, **plus the retained historical retrieval SQLite**:

| Component | Bytes | Share |
| --- | ---: | ---: |
| Git pack (depth 1) | 50,095,467 | 23.31% |
| Git pack index | 1,156,968 | 0.54% |
| Git auxiliary | 165,180 | 0.08% |
| Retrieval SQLite | 163,471,360 | 76.07% |
| **Total** | **214,888,975** | 100% |

Git version **2.56.1**; pack construction in `experiments/round-134/pack_archive.py`, imported by
`experiments/round-142/news_native_pack.py` (the first correction cycle cited a non-existent
`round-142` path). That module runs `git pack-objects --window=10 --depth=<d> --compression=9
--threads=1 --delta-base-offset --no-reuse-delta --no-reuse-object`. The component sum equals the
recorded total exactly.

**Resolution.** The incumbent is **the Git-sourced archive against the same-round CDG coalesced
comparator**: 214,888,975 B vs 215,190,054 B. Git is **0.1399% smaller** (301,079 B). Any statement
using R151's 220,334,630 B as the comparator is invalid — that is a transactional build with a
different frame layout, and R142's own round is the only like-for-like pair.

**What the incumbent does and does not satisfy.** O1–O7 and O9 are met in substance, because the
retrieval database, ledger and receipts are retained. It does not exercise O8 (neither side binds at
span granularity) and it does not exercise O10 (the arm is read-only after construction, so writer
fault injection has no analogue). It therefore is not a full correctness-equivalent incumbent; it is
the **strongest applicable** one for storage, and its 0.14% margin is irrelevant to a 20% threshold
while settling the shape of the comparison.

**Both arms in this comparison are read-only finalized representations.** The Git arm's own module
docstring (`experiments/round-134/pack_archive.py`) declares a "static/finalized baseline" with "no
claim of equivalent incremental update or crash semantics", and R142's limitations say the same of
the coalesced CDG layout. Transactional append parity is therefore held by **neither** side here; it
is a property of the other CDG archive configurations (R147/R151), which this comparison deliberately
does not use because their builds differ.

**Why 0.14% settles nothing, and what it does settle.** It is two orders of magnitude below 20%, so
it neither supports nor refutes the claim. It does fix the incumbent's character: at near-identical
storage Git decodes up to **32.589655×** against CDG's **2.487654×** and permits offline
cross-document/future-object delta selection, which CDG's same-article anchors cannot use. That is a
finalized-storage and retrieval trade-off; it is **not** an append-capability trade-off, because
neither arm is transactional. A confirmation run must win on **storage**, not by beating a strawman
pack.

**Consequence for any run.** The incumbent arm must be permitted:

1. exact-content index deduplication, so the difference under test is the source representation;
2. a single stored copy of the source, so CDG's `docs.body` duplication is not silently monetised;
3. the strongest delta policy its own contract allows within the agreed depth bound.

Without (1) the experiment re-measures the known dedup advantage on a high-redundancy corpus (44.49%
of AP's revisions duplicate an earlier source) and answers nothing about CDG's design. Without (2) the most interesting real
difference — CDG stores the source twice — is excluded from the measurement.

---

## 4. Control set (A, B1–B3, C–G)

Letters match `confirmation-protocol.json`.

| Control | Source representation | Index | Role | Status |
| --- | --- | --- | --- | --- |
| **A** | Independent compressed snapshots (blob dedup) | Per-revision | Depth-0 control; correct comparator for *source-layer* claims only | Measured, R148/R129 |
| **B1** | Immediate-predecessor budgeted delta (`prev_budget`/`prev1`) | Per-revision | Island-hopping control | Measured, R130 |
| **B2** | Anchor-8 depth-1 delta (`anchor8`) | Per-revision | Strongest depth-1 source control | Measured, R130 — CDG **1.32%/1.44% smaller** |
| **B3** | Depth-8 predecessor chain (`prev8`) | Per-revision | Depth-8 sensitivity | Measured, R130 — **1.11%/1.48% smaller than CDG**, decode 9.43 |
| **C** | Independent compressed snapshots | **Quotient** | **The missing control** | **Not measured — §5** |
| **D** | Marginal frame selection | Quotient | Integrated optimised arm (with A/B as R151's other factorial arms) | Measured, R151 |
| **E** | Optimized revision query path | — | Required latency comparator | Measured, R153 |
| **F** | **Git depth-1 pack over the retrieval-equivalent archive** (read-only finalized, like the coalesced arm) | Retained SQLite (equivalent) | Incumbent per §3 | Measured, R142 — Git **0.1399% smaller** |
| **G** | PISA partitioned Elias-Fano / SIMD-BP128 | — | External compressed index | Not present; needs a pinned build and a machinery accounting rule |

**The B-family decides the source component of the archive claim**, and the first version reported it
backwards. Corrected: bounded_anchor is 1.32%/1.44% **below** `anchor8` and **1.11%/1.48% above**
`prev8` on CPython/BIPs. `prev8` is depth 8 with mean decoded amplification 4.03/4.02 against CDG's
1.86 and max decode 9.43, so it is an eligible *sensitivity* and not an eligible arm under §7; the
choice between B2 and B3 is a depth/amplification policy question, not a storage win. R130 reports
`bounded_anchor_dominated_by` empty on both corpora, which is why "Pareto" and not "dominated".

Control **C decides the integrated claim** and has never been measured; §5 gives both estimates and
shows the arm is cheap. Control **F decides what the storage claim is measured against**, and it is
0.14% — see §3.

---

## 5. Estimates, not measurements (control C)

Control C was never built as an arm. Two counterfactuals follow from committed bytes; **neither is an
archive**, and any report of them must call them estimates.

| Estimate | Assumption | Value | vs arm A |
| --- | --- | ---: | ---: |
| **Effect transfer** | The −62,668,800 B quotient saving observed under both bounded_anchor and marginal transfers unchanged in bytes to R148's complete snapshot archive (245,412,623 B). | **182,743,823 B** | −17.06% |
| **Policy-independent overhead** | R148's snapshot payload (77,308,655 B) plus arm D's measured overhead (105,451,552 B): the quotient overhead does not depend on the source policy. | 182,760,207 B | −17.05% |

Difference between the estimates: 16,384 B. They rest on incompatible assumptions and cannot both be
right. The observed **zero interaction** between bounded_anchor and marginal does **not** transfer to
the snapshot policy: a snapshot arm has one full frame per revision, so its catalog, mapping and page
behaviour differ structurally from an anchor-delta arm. Neither estimate may be reported as "the
result of control C".

**The arm is cheap.** `experiments/round-151/joint_archive.py` already accepts `policy="snapshot"`
independently of `quotient`, and `append()` branches to a full compressed frame for that policy. Only
the four-element arm list in `run()` omits the combination. Building control C requires adding
`("snapshot", True)` to that list plus its validation assertion — a harness change, not a new
algorithm. It is deliberately **not** done in this PR, which is documentation-and-verification only.

**What it would and would not settle.** It would establish how much of the 28.63% survives a
non-deduplicating source policy, which is the number a fair comparison needs. It would not, by
itself, establish the archive claim against the incumbent, because it remains an index-plus-frames
comparison rather than a single-store comparison (see §9).

---

## 6. Fair-comparison rules

1. **Same artifacts, same run.** Arms compared for a claim must come from the same code and dataset
   instance. Cross-round comparison is inadmissible when the build differs (coalesced vs
   transactional).
2. **Both arms at their best legal configuration.** The incumbent gets its strongest admissible index
   and delta policy; CDG gets its best legal policy. A tuned CDG arm against an untuned incumbent is
   not a comparison of designs.
3. **Charge complete on-disk bytes after compaction.** `VACUUM`, `journal_mode=DELETE`,
   `wal_checkpoint(TRUNCATE)`, then `file size + side pack`. Never compare post-`VACUUM` with
   pre-`VACUUM` (R155's `raw` 77,455,360 ≠ R152/R154's 79,261,696 for the same build).
4. **Charge provenance and metadata to every arm.** Rank ledger, origin rows, validity intervals,
   active statistics, frame catalog, content catalog and mapping are archive bytes, per O9.
5. **Charge the index the arm actually needs.** A comparator without a positional index is
   storage-only and the omission must be stated, not netted out.
6. **Index-only results are labelled and never summed with archive results.** The gap is currently
   **26,189,856 B unallocated** (§8).
7. **Latency claims name the comparator and the statistic.** Median, p95 and batch are different
   claims; a win at p95 is not a win at the median (R153: +2.30% median, −7.69% p95).
8. **Ingestion is reported separately from query.** R151 gives −17.10% median append under either
   source policy; that is an ingestion result and does not imply a query result.
9. **Percentages name their base.** A payload percentage is not an archive percentage (R148: −32.70%
   payload vs −10.22% archive).
10. **Attribution is per factor.** A total difference must be decomposed into factorial terms, and an
    attribution of one difference must not be restated as a property of the design in general.
11. **No post-hoc cohort selection.** All cohorts with committed measurements are reported, including
    ones where the effect reverses (CLARK).

---

## 7. Eligibility gates for a confirmation run — corrected

The first version's gate was depth ≤ 1 **and max activation ≤ 1.5**. That gate is unsatisfiable by
the control it was meant to admit:

| Policy | Corpus | Max decode | Max activation | Depth |
| --- | --- | ---: | ---: | ---: |
| `anchor8` | CPython | 2.036047 | 1.152332 | 1 |
| `anchor8` | BIPs | 2.299215 | **1.652967** | 1 |
| `prev8` | CPython | 8.998580 | 1.689758 | 8 |
| `prev8` | BIPs | 9.425780 | 1.689758 | 8 |
| `bounded` | CPython | 2.036047 | 1.158337 | 1 |
| `bounded` | BIPs | 2.069587 | 1.207702 | 1 |

`anchor8` exceeds 1.5 activation on BIPs, so under the old gate the strongest depth-1 control was
inadmissible while CDG's own arm passed — a gate that guarantees the incumbent loses.

**Corrected gates:**

1. **Depth ≤ 1** for both arms unless the claim explicitly includes deeper chains; if `prev8` is
   admitted, it must be reported with its amplification and the depth question decided in the
   contract, not after seeing the bytes.
2. **Maximum decode ratio ≤ 2.5** for both arms. `bounded`/`bounded_anchor` meet it (2.04–2.49);
   `anchor8` on BIPs (2.299215) meets it; `prev8` (9.425780) does not and is a reported sensitivity,
   not an eligible arm.
3. **Activation is reported, not gating.** It is recorded for every arm and excludes none, because it
   does not affect storage, which is what the claim measures.
4. **Native FTS5 present and contract tests passing** (P7).

---

## 8. Cross-build accounting — corrected

| Quantity | Bytes |
| --- | ---: |
| R151 arm D overhead | 105,451,552 |
| R152 AP `raw` index-only total | 79,261,696 |
| **Unallocated cross-build overhead** | **26,189,856** |
| per revision (74,364) | 352.1846 |

The identity is exact: `79,261,696 + 26,189,856 + 51,804,679 = 157,256,231`.

The 26,189,856 B is **not** a measured provenance layer. R151 keeps no per-table breakdown, so the
term may contain provenance tables, frame and content catalogs, the rank ledger, mapping difference,
page allocation or unrelated schema difference, and cannot be apportioned from committed data.
Separately, the **184,320 B** difference between arms A and B's overhead (168,304,672 − 168,120,352)
belongs to the source factor, not to this identity; the corresponding payload difference is 225,279 B
(52,029,958 − 51,804,679).

Consequence: index-only percentages (R152's −45.11%) and archive percentages (R151's −28.63%) sit on
different bases, and no report may present one as an explanation of the other.

---

## 9. What this contract cannot settle

- **Memory.** No round records peak memory for any arm, so the acceptance set's memory criterion
  cannot be evaluated from committed evidence at all.
- **Authentic integrated behaviour.** Control C is estimated, not measured, and the integrated
  mechanism has never run on an authentic family.
- **Independent reproduction.** Nothing here substitutes for a second party rebuilding both arms.
- **Corpus opportunity.** The manifest screen gives 1.29%/0.16% exact-duplicate byte incidence on the
  authentic cohorts; that removes the prior reason to run and does not itself prove a run would fail.

---

## 10. Acquisition

No acquisition is authorized or requested by this document. Any future request must:

1. retrieve **the exact pinned objects** named in the manifests (15,653,966 B CPython, 10,814,604 B
   BIPs raw) or otherwise demonstrate sufficiency — a `--filter=blob:none --depth 401` clone does not
   guarantee 400 path-touch first-parent commits and is not a valid sufficiency argument;
2. state the bytes and the count before downloading;
3. run only after P7 is satisfied (native extension present, contract tests green).

---

## 11. Regression suite recorded for this validation

```
.venv/bin/python -m unittest discover -s tests/integrated -p 'test_*.py'
CDG_ALLOW_MISSING_NATIVE=1 .venv/bin/python -m unittest discover -s tests/integrated -p 'test_*.py'
```

| Run | Result |
| --- | --- |
| default (native FTS5 required) | **177 tests, 2 failures, 1 skipped**, exit **1**; both failures are `test_baseline_contract.NativeFts5Contract`, because no compiled extension is available |
| `CDG_ALLOW_MISSING_NATIVE=1` | **177 tests, OK, 3 skipped**, exit **0** |

The failure is the documented environment condition, not a contract violation: the suite fails
closed so a missing native baseline cannot pass silently. It exercises the *engine's* contracts, not
any archive from R129–R155.
