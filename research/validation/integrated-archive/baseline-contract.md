# Matched retrieval contract and baseline inventory

This document fixes (a) what every comparator must preserve before its bytes may be compared with
the integrated archive, (b) which executable controls already exist in this repository, and (c) how
"the strongest applicable matched storage incumbent" is resolved for each corpus. It is written to be
usable unchanged by the prospective confirmation protocol in `confirmation-protocol.json`.

Everything here is derived from the committed implementations and artifacts at base
`66642b93c674a4823bd8aff16134228c02399c85`.

---

## 1. Contract obligations

A comparator is **correctness-equivalent** only if it satisfies O1–O10. A comparator that satisfies a
strict subset is reported separately and is never described as a correctness-equivalent incumbent.

| # | Obligation | What it means operationally | How the project tests it |
| --- | --- | --- | --- |
| **O1** | Identical original source bytes | Every retained revision reconstructs byte-for-byte from the archive alone; no normalisation, no lossy transcoding. | SHA-256 per revision in `versions.digest`; full readback of every generation (`audit`), plus `origin.blob_sha1` re-derived with the Git header against the pinned manifest. |
| **O2** | Identical retained revisions | Same generation sequence, same article/path identity, same ordinal per document; nothing dropped to save bytes. | `revisions`/`versions`/`heads` row counts equal generation count; ordinal contiguity asserted; `validity` and `active_stats` recomputed independently. |
| **O3** | Identical document and revision identities | Query results identify the same revisions by the same ids, not by a surrogate that changes the answer. | `issue` returns `g, article, ordinal, source_sha256`; receipt bodies compared across arms for exact equality. |
| **O4** | Equivalent tokenizer and query semantics | Same token boundaries, same phrase definitions, exact overlapping-occurrence counts (not `highlight()`'s merged ranges). | `cdg_token_count`/`cdg_count` extension; `tests/integrated/test_baseline_contract.py` pins the overlapping-count contract and a deliberate negative (`highlight()` is never used); unicode61 diacritic behaviour is pinned too. |
| **O5** | Equivalent historical snapshot selection | As-of-generation semantics identical: an inactive revision must not appear at a cutoff, and must appear at every later one until superseded. | `validity(start_g, end_g)` and `active_stats` recomputed from the generation sequence in `audit`; queries issued at all four observed cutoffs. |
| **O6** | Exact overlapping phrase counts | `df`, per-document term frequency and document length equal the oracle's. | Independent `active_oracle` rebuild + `native()` brute force at every cutoff; `max_score_error` reported per arm; 256–11,520 checks per configuration. |
| **O7** | Equivalent ranking where ranking is supported | Same scorer, same `k`, same scores to floating-point exactness, same tie-break order. | `verify()` compares `(g, score)` lists exactly; score floats transported as hex to avoid rounding. |
| **O8** | Original byte evidence spans where claimed | Any span an evidence receipt claims maps back to original bytes at a stated offset in the reconstructable source. | R156 spans are span-level; the archive rounds bind at revision granularity (whole source digest), **not** span granularity — see §5 gap G1. |
| **O9** | Equivalent evidence receipt and provenance obligations | Receipt binds cutoff, phrases, op, `k`, phrase `df`, active counts, ledger prefix hash and per-hit source digest + origin commit/timestamp/blob; verifiable after `VACUUM`, reopen and from a pinned snapshot. | `issue` → `pv.FORMAT` body; `batch` replays a supplied list and asserts byte-identical bodies and digests; `verify_batch` re-scans metadata; R129/R130 replay at pinned, fresh and reopened states. |
| **O10** | Equivalent durability and recovery assumptions | Same atomic-commit boundary, same reconciliation after an ambiguous commit, same post-fault consistency. | `die()` fault injection at 10 writer stages per policy in subprocesses, then generation/audit/origin/visibility/readability checks. |

Two obligations are **not** in the current contract and must not be assumed by either side:
authentication of the publisher (receipts bind a digest supplied by the caller, not a signature), and
tamper-evidence of the index itself (no untrusted-index completeness proof; R151's own limitation
list says so).

---

## 2. Existing executable controls

The repository already contains implementation for every control in §7 except G. "Runnable here"
means runnable in this validation workspace, which has the interpreter and SQLite but **no corpus
data and no compiled `cdgfts` extension**.

| Control | Description | Implementation | Runnable here | Notes |
| --- | --- | --- | --- | --- |
| **A** | Independent compressed source snapshots + native positional FTS5 | `experiments/round-129/independent_archive.py` (`snapshot` policy); R148 `snapshot` arm; `benchmarks/integrated` engine + `tests/integrated` | Code yes, **data no** | The depth-0 control. Compressed full frame per revision with content-addressed reuse of identical blobs. |
| **B** | Bounded predecessor and anchor-delta compression + native positional FTS5 | `experiments/round-130/matched_archive.py` (`prev1/2/4/8`, `anchor4/8`, `prev_budget`, `bounded_anchor`) | Code yes, **data no** | Nine arms, identical schema. This is the family that actually tests the claim. |
| **C** | Exact-source quotient indexing with independent compressed source snapshots | **Not built as an arm.** The quotient factor exists only with bounded_anchor/marginal sources (R151) or standalone (R152 index-only). | **No** | Identified gap G2. Derivable as an estimate (§6), not measured. |
| **D** | Integrated bounded source compression + exact-source quotient indexing | `experiments/round-151/joint_archive.py` arms C and D | Code yes, **data + extension no** | The claim under validation. |
| **E** | Strongest optimized revision query path | `experiments/round-153/fair_receipt.py` (`fast_revision`) | Code yes, **data no** | Required latency comparator. The legacy path must never be used as the incumbent. |
| **F** | Version-aware / repetitive-index controls | `experiments/round-142` (`git_pack_depth1/8/50`); `experiments/round-152` (`revision`/`raw`/`token`); R154/R155 fragment arms | Code yes, **data no** (`git` present) | Git packs are storage-only references (no index, no receipts). |
| **G** | PISA / established external compressed index | **Not present.** No `pisa` dependency, no pinned build, no compatibility layer. | **No** | Identified gap G3. Any use requires a pinned build and an accounting rule for the machinery needed to match O4–O9. |

### Regression suite actually executed for this validation

```
.venv/bin/python -m unittest discover -s tests/integrated -p 'test_*.py'
CDG_ALLOW_MISSING_NATIVE=1 .venv/bin/python -m unittest discover -s tests/integrated -p 'test_*.py'
```

| Run | Result |
| --- | --- |
| default (native FTS5 baseline required) | **177 tests, 2 failures, 1 skipped**, exit **1**. Both failures are `test_baseline_contract.NativeFts5Contract`, raised because no compiled extension is available (`set CDG_FTS_EXTENSION or SQLITE3EXT_INCLUDE, or set CDG_ALLOW_MISSING_NATIVE=1`). |
| `CDG_ALLOW_MISSING_NATIVE=1` | **177 tests, OK, 3 skipped**, exit **0**. |

The failure is the documented environment condition, not a contract violation: `tests/integrated`
deliberately fails closed so a missing native baseline cannot pass silently. This reproduces R156's
recorded result (177 tests; 2 failures without the extension, OK with it). It is the only executable
evidence in this validation and it exercises the *engine's* contracts, not any archive from
R129–R155.

---

## 3. Fair-comparison rules

These are the accounting rules any confirmation run must apply, taken from what the rounds already
do plus what §7 forbids.

1. **Charge complete on-disk bytes after compaction.** `VACUUM`, `journal_mode=DELETE`,
   `wal_checkpoint(TRUNCATE)`, then `file size + side pack`. Never compare a post-`VACUUM` arm with a
   pre-`VACUUM` arm. (R155's `raw` differs from R152/R154's `raw` by exactly this: 77,455,360 vs
   79,261,696 B for the same build.)
2. **Charge provenance and metadata to every arm.** Rank ledger, origin rows, validity intervals,
   active statistics, frame catalog, content catalog and mapping are archive bytes. R151's
   quotient arms pay 105,635,872 B / 105,451,552 B of overhead against 51.8–52.0 MB of source
   payload; dropping the ledger would be a different contract (O9).
3. **Charge the index the arm actually needs.** A comparator without a positional index is
   storage-only (Git packs, snapshot-only archives) and its omission must be stated, not netted out.
4. **Do not count index-only savings as archive savings.** R152's basis excludes the source archive,
   the receipts and the provenance tables; R151's includes them. The unreconciled difference is
   26,189,856 B (352 B/revision) — see §6.
5. **Use the optimized incumbent for latency.** `fast_revision`, never `legacy`. If a comparator has
   no optimized path, say so rather than comparing against a slow one.
6. **Compare on the same corpus, cohort, cutoffs and query plan.** AP manifests are identical across
   R151–R155 (`e12f3c39…`) but the query plans are not (`4ed2a6e3…` in R152, `0e02b656…` in
   R154/R155). Cross-plan latency comparison is invalid.
7. **Do not credit a mechanism with a corpus property.** Duplicate-content ratio must be reported
   beside every storage number, because the dominant mechanism is pure deduplication.
8. **Report amplification and depth, not just bytes.** A storage win bought with unbounded decode is
   a trade-off, and the contract's `2·activated ≤ 3·full` / `2·decoded ≤ 5·raw` bounds are part of
   what makes two arms comparable at all.

---

## 4. Index-only versus complete archive

Two distinct bases exist in the evidence and must never be mixed:

| Basis | What it contains | Rounds | AP 74,364 figure |
| --- | --- | --- | --- |
| **Complete archive** | Frame pack + source payload + positional index + rank ledger + revision/origin/provenance tables + validity/active stats | R129, R130, R147–R151 | 157,256,231 B (best arm D); 220,334,630 B (arm A) |
| **Index-only** | SQLite database containing the positional index and its mapping — the source text lives in `docs.body`, not in a separate pack | R152, R154, R155 | 79,261,696 B (`raw`), 144,404,480 B (`revision`) |

The complete-archive quotient arm decomposes as: 79,261,696 (index basis) + 26,189,856
(provenance/metadata present in R151 but not in R152's build) + 51,804,679 (compressed source pack)
≈ 157,256,231 B, with a 184,320 B residual attributable to catalog/page differences. This is an
approximate reconciliation of two different builds, not an identity; it is reported as such.

---

## 5. Evidence-span gap

O8 is the one contract obligation with no implementation in the archive rounds. R151 receipts bind a
**whole-revision** source digest (`source_sha256`), plus origin commit, committer timestamp and blob
SHA-1. They do not carry a byte offset and length into the original source. R156's layout work does
model span-level evidence (`frame-relative start and length`), but it was never integrated into the
archive schema and its own gate was not passed.

Consequence for any comparator: **span-level evidence binding is not currently claimed by either
side**, so it cannot be used to justify a byte difference. If a future confirmation run wants it, it
must be charged as new machinery (G1) and both arms must implement it.

---

## 6. Deriving the missing control C (estimate, not a measurement)

Control C — quotient index over **independent compressed snapshots** — was never built. Because the
R151 factorial is exactly additive (interaction = 0 B, and the quotient saving is identical to the
byte under both source policies), C can be estimated from measured arms:

| Quantity | Value | Source |
| --- | --- | --- |
| Snapshot source payload (AP 74,364) | 77,308,655 B | R148 `snapshot.source_payload_bytes` (C) |
| Quotient overhead (policy-independent) | 105,451,552 B | R151 arm D `total − payload` (R) |
| **Estimated C total** | **182,760,207 B** | derived |
| Versus arm A (220,334,630 B) | **−17.05%** | derived |
| Versus arm D (157,256,231 B) | +16.22% | derived |

Reading: **even with no source compression at all**, deduplicating the index by content yields an
archive about 17% smaller than arm A on this corpus. That is a direct measure of how much of the
headline belongs to the index factor and how little to the source-frame work. The estimate assumes
the quotient overhead is policy-independent — true to the byte in the measured factorial, but not
independently verified for the snapshot policy.

---

## 7. Resolving "the strongest applicable matched storage incumbent"

The phrase is corpus-dependent, and the resolution must be fixed before any confirmation run.
Proposed resolution, with the measured outcome under each reading:

| Corpus | Candidate incumbent | Bytes (CDG vs incumbent) | CDG storage verdict | Admissible as correctness-equivalent? |
| --- | --- | --- | --- | --- |
| CPython (355 rev.) | `snapshot` (A) | 5,210,112 vs 9,166,848 → **−43.16%** | CDG smaller | Yes, but weakest |
| CPython | `prev_budget`/`prev1` (B) | 5,210,112 vs 6,881,280 → **−24.29%** | CDG smaller | Yes |
| CPython | `anchor8` (B) | 5,210,112 vs 5,279,744 → **−1.32%** | CDG smaller | Yes |
| CPython | `prev8` (B) | 5,210,112 vs 5,152,768 → **+1.11% (CDG larger)** | CDG larger | **Yes for O1–O10** (depth 8, amplification 4.03, both inside the stated decode bounds only if depth is not bounded) |
| BIPs (395 rev.) | `snapshot` (A) | 4,780,032 vs 7,589,888 → **−37.02%** | CDG smaller | Yes, but weakest |
| BIPs | `prev_budget`/`prev1` (B) | 4,780,032 vs 5,943,296 → **−19.57%** | CDG smaller | Yes |
| BIPs | `anchor8` (B) | 4,780,032 vs 4,849,664 → **−1.44%** | CDG smaller | Yes |
| BIPs | `prev8` (B) | 4,780,032 vs 4,710,400 → **+1.48% (CDG larger)** | CDG larger | **Yes for O1–O10** |
| AP 74,364 | arm A (revision index, same source frames) | 157,256,231 vs 220,334,630 → **−28.63%** | CDG smaller | Yes — same code, one factor changed |
| AP 74,364 | Git depth-1 pack (F) | 220,334,630 vs 214,888,975 → **+2.47% (CDG larger)** | CDG larger | **No** — storage-only, no index/receipts |
| CLARK 1,161 | index-only `revision` | 2,777,088 vs 2,736,128 → **+1.50% (CDG larger)** | CDG larger | Yes at index-only scope |

**Resolution adopted for this validation.** The strongest *correctness-equivalent* incumbent is
`prev8` on both authentic Git corpora, because it satisfies O1–O10 and is the smallest admissible
archive. Under that resolution the storage claim **fails**. If the confirmation protocol chooses to
bound decode depth as part of the contract — a modelling decision that must be declared before
running — the incumbent becomes `anchor8` and the advantage is 1.3%–1.4%, which also fails the 20%
threshold. If the protocol instead treats the depth-0 snapshot as the incumbent, the claim passes at
43%/37% — but that reading contradicts §7's instruction not to use an artificially expensive control.

---

## 8. Charges a non-CDG comparator would need

If a Git pack, PISA index or snapshot archive is to be compared as a *correctness-equivalent*
incumbent rather than a storage-only reference, the following must be built and charged:

| Item | Why | Charge to which side |
| --- | --- | --- |
| Positional index supporting exact overlapping phrase counts and the same tokenizer (O4, O6) | A Git pack has no position data at all | Comparator |
| Snapshot selection by generation with `validity`/`active_stats` (O5) | Git has history but no as-of active-revision semantics | Comparator |
| Receipt layer: per-hit source digest, origin commit/time/blob, chained ledger prefix hash (O9) | Nothing in Git or PISA emits this | Comparator |
| Provenance tables: origin rows, revision map, catalog/mapping (O9, §3 rule 2) | Present in CDG's archive, absent in the references | Comparator |
| Span-level binding (O8) | Absent on **both** sides today | Both, or neither |

A comparator that supplies all of the above is no longer "Git" or "PISA" — it is a re-implementation
of the same archive with a different delta layer, and its bytes are then directly comparable. That
is the only form in which an external engine can legitimately be used to falsify the claim.

---

## 9. Declared modelling choices

These are choices, not measurements, and the confirmation protocol must freeze them explicitly:

1. **Is bounded decode depth part of the contract?** If yes, `prev8` is excluded and the incumbent is
   `anchor8` (1.3%–1.4% advantage). If no, `prev8` is the incumbent and CDG loses. The evidence
   supports no default; the rounds assert `depth ≤ 1` for their own arms and never justify it as a
   requirement.
2. **Is whole-revision evidence binding sufficient (O8)?** The archive rounds say yes implicitly by
   not implementing spans; R156's work implies spans matter for layout. Unresolved.
3. **Is `max_decode_relative_to_nonempty_request ≤ 2.5` a contract bound or an observed property?**
   It appears as an assertion inside the writers, not as a published guarantee.
4. **Does the corpus's duplicate-content ratio belong in the claim statement?** This validation says
   yes, necessarily, because the dominant mechanism is deduplication.
