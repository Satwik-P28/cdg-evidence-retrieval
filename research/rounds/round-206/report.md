# R206 — pre-publication audit, unseen histories, and real-ancestry drift

Status: complete. Commands, expected outputs and verification status are in
[`research/REPRODUCE.md`](../../REPRODUCE.md). Machine-readable results:
[`research/FINAL_RESULTS.json`](../../FINAL_RESULTS.json).

## What this round is for

R173–R183 repaired the measurement methodology and produced the rejection/selection results. R206
does the four things a submission needs that research rounds tend to skip:

1. re-derive the manuscript's numbers from the raw result files,
2. test the frozen architecture on data no earlier round had used,
3. reproduce the closest faithfully-reproducible external baseline on that data,
4. state the correctness argument the implementation actually supports.

## Stage 1 — evidence audit (`audit.py`)

`python experiments/round-206/audit.py` → `{"MET": 34, "LOCATED": 8}`.

* **RECOMPUTED (34):** the audit loads the result file the manuscript names, extracts measured
  quantities and re-derives the published figure (a size, a ratio, a percentage). Examples: the
  full-AP 245,412,623 → 220,334,630 B pair and its 10.22%; 157,256,231 B and 28.63%; 1.337043 mean
  decode; 1,103/1,128 µs median rank receipts; the four R160 corpus pairs; R181's held-out p95
  values.
* **LOCATED (8):** numbers whose result-file schema the audit does not re-derive (R136 source-only
  SQLite, R142 coalesced pack, R156 self-index, R134 BIPs pack, R149 payload). The audit proves the
  integer is present in a committed artefact and records the JSON path; it does not claim to have
  recomputed it.

Six statements changed status in the sprint and are recorded in
[`PUBLICATION_EVIDENCE.md`](../../PUBLICATION_EVIDENCE.md) §1: "independent runner replication"
withdrawn, "independent samples" withdrawn for exhaustive re-verification counts, R136's 55.90%
confined to source-only SQLite, R159's process IO confined to page-cache accounting, gold-token
coverage confined to coverage (no answer correctness), and "held-out" confined to held-out
queries.

## Stage 3 — new-corpus validation (`corpus.py`)

Two real first-parent Git histories, selected by the frozen R132 rule, not by outcome:

| | djangodocs | flaskdocs |
|---|---|---|
| pin | `c896b3e536e55ca6cf55515b236ba11cfda072b0` | `49943b5a94413a530761350f04e896f76e8d620e` |
| documents / revisions / raw bytes | 159 / 621 / 20,301,109 | 38 / 609 / 7,117,786 |
| manifest SHA-256 | `840b3744…9efe` | `afd3f992…e588` |
| Git-tree path checks | 2,703 over 17 snapshots | 608 over 16 snapshots |

Four frozen configurations (R151 schema), complete archive after VACUUM and WAL checkpoint:

| arm | djangodocs B | flaskdocs B |
|---|---:|---:|
| snapshot/revision | 11,779,776 | 5,070,188 |
| snapshot/quotient | 11,845,312 | 5,148,012 |
| marginal/revision | 6,834,858 | 3,383,025 |
| marginal/quotient | 6,900,394 | 3,460,849 |

Findings: marginal coding saves 41.98% / 33.28% of the complete archive; quotient indexing costs
0.96% / 2.30%; the FTS index (5,361,664 / 2,199,552 B) is 2–5× the marginal payload, which is why
source savings do not become archive savings. Every arm verified all sources byte-exactly, 320
native ranking comparisons and 80 receipt replays, with identical receipt digests across arms.

Costs: append median 2,647.0 / 2,029.2 µs (p95 7,181.2 / 4,696.8); source reconstruction 66.4 /
61.0 µs warm, 287.1 / 274.7 µs after reopen with advisory cache dropping; rank 688.8 / 568.5 µs
warm, 2,174.8 / 2,154.0 µs after reopen; peak RSS 180,448 / 51,208 KiB. Single execution, warm
cache, descriptive.

## Stage 2 — external control (`pack_archive.experiment`, reused unchanged)

| arm | djangodocs B | flaskdocs B | max decode DJ/FL |
|---|---:|---:|---:|
| snapshots | 12,746,752 | 6,045,696 | 1.0000 / 1.0000 |
| bounded anchor | 7,344,128 | 3,776,512 | 2.1076 / 2.3223 |
| git depth 1 | 6,624,082 | 3,184,306 | 2.8127 / 4.9020 |
| git depth 8 | 6,380,199 | 2,758,620 | 11.3548 / 10.8220 |
| git depth 50 | 6,375,930 | 2,750,129 | 25.5357 / 23.2800 |

Git is smaller at every depth, and its worst-case reconstruction is unbounded in practice. This is
R134/R142's trade-off reproduced on unseen data, and it is the honest answer to "compare against a
real system": on the one real system reproducible here, we lose storage and win the bound.

## Stage 4 — drift on real ancestry (`drift.py`)

Three cutoffs per corpus, 48/64 deterministic vocabulary-derived probes, R138's frozen span rule.

| corpus | cutoffs | cited line absent | citations | rank order changed | historical docs out of current top-10 |
|---|---|---|---:|---:|---:|
| djangodocs | 159/379/488 | 7.3% / 2.8% / 1.4% | 507/507/513 | 48/48/27 of 64 | 19 / 16 / 9 |
| flaskdocs | 38/199/426 | 65.5% / 54.7% / 31.7% | 328/325/325 | 45/43/41 of 48 | 131 / 107 / 71 |

Independent-oracle control: 192 + 144 `(cutoff, query)` rankings rebuilt in a second native index,
**0 mismatches**. Archive resolution: 36 receipts through the marginal/quotient archive, 165/165
hit sources byte-exact, all 159 extractable spans present.

Interpretation: drift follows edit pressure, not corpus size. Flask's documentation was rewritten
(100% of cited revisions differ from current); Django's mostly grew by adding files. Current-only
citation resolution therefore loses the cited line everywhere and the document in up to 40% of
Flask's historical top ten.

## Stage 5 — correctness (`FORMAL_CORRECTNESS.md`, `tests/test_formal.py`)

Seven propositions: exact reconstruction (proved, given losslessness), decoded-byte and
frame-activation bounds (proved, admission inequalities), ranking equivalence (statistics proved,
float-level scores verified empirically), quotient active multiplicity (proved), receipt tamper
detection (proved), atomic visibility (proved for the tested failure model). Eleven adversarial
tests pass: identical contents, active/inactive separation, tiny child with a large parent,
Unicode NFC/NFD/CJK/emoji, overlapping phrases, ranking ties, corrupted frame, tampered receipt,
interrupted append, deterministic bytes.

One finding from writing the tests: a 60-byte child against a 60 KiB parent is **refused** by the
admission inequality and stored literally. That is the correct behaviour and is now asserted.

## Failures and limits of this round

* The pack-control path originally pointed at a directory that did not exist; both corpus runs
  aborted after the four integrated arms and were re-run from scratch. No partial result survived.
* `--archive` drift recovery was exercised on Flask only (cost), not on Django.
* Timing is one execution per arm; nothing here is a confidence interval.
* `read_bytes` are page-cache misses; `POSIX_FADV_DONTNEED` is advisory. No cold-cache claim.
* The two corpora are English technical documentation. R160 covered four other technical corpora;
  news is covered by AP/CLARK. No crossover text type.

## Files

```
experiments/round-206/corpus.py                     four configurations + pack control
experiments/round-206/drift.py                      A/B/C drift and archive recovery
experiments/round-206/audit.py                      claim audit -> research/FINAL_RESULTS.json
experiments/round-206/figures.py                    SVGs from committed JSON
experiments/round-206/tests/test_formal.py          11 adversarial tests
experiments/round-206/results-djangodocs.json       integrated + pack results
experiments/round-206/results-flaskdocs.json        integrated + pack results
experiments/round-206/results-drift-djangodocs.json drift + oracle control
experiments/round-206/results-drift-flaskdocs.json  drift + oracle control + archive recovery
experiments/round-206/logs/                         raw run logs (git-ignored by *.log; regenerate with the commands in REPRODUCE.md)
```

---

# Poster evidence recovered (same sprint, after review)

The first pass concluded that the poster's experiments did not exist. That conclusion was wrong: it
was drawn from the locally fetched remote-tracking refs (137) rather than the remote namespace (150
heads). After a full fetch, six branches were confirmed and their artefacts consolidated:

| branch | commit | hosted run | artefact |
|---|---|---|---|
| `research/round-95-dual-binding-byte-budget` | ef5556d | 44457395997 | R95 report (aggregates) |
| `research/round-98-qasper-dual-binding` | 8396de8 | 44458788401 | R98 report (aggregates) |
| `research/round-194-shared-evidence-budgets` | 7e1f022 | 46183348983 | `hosted-qasper.json` |
| `research/round-195-bounded-evidence-layout` | ef209a4 | 46183598115 | `hosted-qasper.json` |
| `research/round-196-triple-budget` | dd40c3b | 46183860963 | four `hosted-*.json` |
| `research/round-205-human-adaptive` | 9b18c8b | 46192170521 | R204 report, `experiments/adaptive/` |

`poster_metrics.py` re-derives every published poster value from those files with 60 assertions and
zero failures, including the R196 paired comparison (DP penalty 4: 1 win, 1 tie, 6 losses against
the compact independent baseline) and the R194 collapse (whole-paper: 13/888 hits, 986/1005 empty).
`POSTER_FINAL_EVIDENCE.md` is the resulting package; `POSTER_FIGURES/README.md` now states what was
recovered and in which provenance tier.

## Corrections after the post-sprint review (A7–A15)

1. Drift denominators: 213/325 extractable spans (65.54%), not 213/328 cited occurrences; Django
   37/504. Changed source bytes are reported separately and never presented as missing evidence.
2. The 2.5x/1.5x admission inequalities are the guarantee; 2.1076x and 2.3223x are measured maxima.
3. The Git pack comparison is R132-schema source-only and is not compared with integrated archives.
4. BM25 sign and order convention stated explicitly (D8); parity is asserted on the emitted order.
5. R181: only `positions-X%` is workload-trained; held-out phrases are served by `pairs_all`.
6. WikECD reference metadata verified (DOI 10.1145/3787449); receipt trust assumptions stated.
7. **Renumbered to R206**: round 184 belongs to `research/round-165-r184-certified-corrections`.
8. The poster evidence-gap conclusion is withdrawn (A15).

The `.json` files produced before the renumbering still carry `"round": 184` in their body. They were
not rewritten: the data are unchanged and rewriting evidence files to match a later label would be
worse than documenting the mismatch.
