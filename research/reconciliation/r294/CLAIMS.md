# Claim ledger

Categories: **E** established, **P** preliminary, **T** theoretically justified,
**S** speculative, **X** contradicted, **Sup** superseded. A claim is only as
strong as the evidence string beside it.

| id | claim | cat | evidence | scope / caveat |
|---|---|---|---|---|
| C1 | Every occurrence of a phrase is either secondary in exactly one copied interval or primary, and the rank difference `rank(a+l-m+1)-rank(a)` counts exactly the secondary occurrences. | T | PROOFS.md Thm 2–3; 9.58M exhaustive checks | token equality; byte equality needs byte-verified copies |
| C2 | Signed endpoint rows reproduce the copied count exactly and depend only on `(intervals, m)`. | T | PROOFS.md Thm 4; exhaustive + AP run | exact integers |
| C3 | The dual slab representation with temporal differences reproduces the copied count exactly. | T | PROOFS.md Thm 5–6; exhaustive + AP run | requires slabs at all endpoints |
| C4 | `(F-1)(m-1)` with `F` = copied intervals is false; with `S` = maximal segments it holds. | E | counterexample + T3b; PROOFS.md Thm 7 | correction of R269's statement |
| C5 | `H_L` contains every primary match of length ≤ L and has at most `min(n, |Lit|+2(L-1)(S-1))` positions. | T | PROOFS.md Thm 8 | requires the secondary filter |
| C6 | On AP (1,000 revisions, 817 non-initial versions) primal, differential and dual kernels agree with independent scans on every one of 5,209 queries. | P | 20,836 checks, 0 failures | AP only; small families (mean 4.5 versions); no holdout |
| C7 | All 14,658 copied intervals used in R270 are byte-exact, so token-equal copies did not silently substitute different bytes. | E | `run.py` interval byte check, 0 failures | AP text only |
| C8 | Storage repetitiveness does not determine computational repetitiveness. | T | R271 regimes: same `F`/`K_row`, 8× `K_dual`; 16× `K_row`, smaller `K_dual` | constructed families; no complexity theorem |
| C9 | Differential rows can cost more than full rows. | P | `fragmented-shift`: `K_delta` 135 > `K_row` 128 | reproduces R260 |
| C10 | The CDG frame format provides no compressed-frame integrity: 26–49% of single-byte mutations yield valid frames for different bytes, rejected only by the stored source digest. | E | 4,770 + 960 mutations on 954 committed frames | R242 evidence; writers may change |
| C11 | The R242 CI 196/200 discrepancy comes from inert frame mutations. | S | inert rate 0.6–1.35% predicts 1–3 of 200 | CI artifact unavailable; committed run says 200/200 |
| C12 | A precomputed analytical selector approaches the oracle kernel choice. | X | median 1.0 but p95 ≈ 5, max 33 at 2–40 µs | scale too small; dual under-picked |
| C13 | The dual plan is smaller than existing archives. | — | not measured | no complete-archive measurement exists; do not claim |
| C14 | Halo/boundary counting is a competitive retrieval path. | X | 5–13× slower than copied kernels | confirms R255 |
| C15 | Residue certificates are competitive. | X Sup | 13–14% larger under one codec | R250 verdict stands |
| C16 | Formal verification of the core has been achieved. | X | no Lean toolchain; no proof scripts | proofs are on paper + exhaustive tests |

## Not claimed

World-class status, storage superiority, ranking completeness, authentication,
update-cost improvement, cold-I/O behaviour, generalisation beyond AP, or any
result for R273–R285.

## R290 additions

| # | Claim | Status | Evidence | Scope / caveat |
|---|---|---|---|---|
| C17 | True sparse dual plans return exactly the dense R270 copied counts on every measured cell, with smaller plans and less work. | E | 24 (history, m) cells, 0 mismatches; body bytes −66…−78%; `mul_add` 1083→26 at m=1 | CPython 4 + tz 2 histories, 64-revision windows; single queries |
| C18 | Front-coded shared primary contexts (arm E) are 2–4× smaller and 180–450× faster than shared context scan (arm B), and exact. | E | R290 §7.2, 84 arm-cells with `compositions_wrong = 0` | primary kernel only; no total per-query figure |
| C19 | Complete archives (source + catalog + 4 dual plans + E) are 34–57% smaller than contentless FTS5 over the same revisions. | E | R290 §7.3; `raw/r291-fts5-control.json` | FTS5 does not reproduce the project tokenizer's phrase semantics (6/30–6/40 agreement) |
| C20 | Selective prefix materialization does not beat shared contexts. | X | arm F in every cell: 0.01–0.1% larger, 0.87–1.75× the median time | both rankings, dev/eval split |

## R292 additions

| # | Claim | Status | Evidence | Scope / caveat |
|---|---|---|---|---|
| C21 | The R291 FTS5 disagreement was a reference-row mapping defect, not a tokenizer difference: with explicit row ids and one version domain, FTS5 phrase presence matches the project tokenizer exactly. | E | [R292 correction](round-292/CORRECTION.md): 628/628 presence, 628/628 reference, 6 histories × 63 revisions, m ≤ 16, `tokens_split_or_dropped = 0` | pretokenized text; presence only; exact *counts* from `highlight()` fail for overlapping instances (F12) |
| C22 | A self-contained archive with every retained dependency charged can be built and read without construction-time state, and is smaller than matched conventional alternatives on the measured cells. | E | [R292 report](round-292/REPORT.md) §3, §6: africa 1,197,796 B vs 1,960,522 B (sources + gap postings) and 2,756,608 B (contentless FTS5); europe 3,414,112 B vs 5,167,608 B and 7,802,880 B | matched on `tz europe` (61 queries, 5 paired reps): archive p50 0.0559 ms vs 391.4 ms for the SQL positional baseline; that baseline is untuned, so this is not dominance over positional indexes; africa latency unmeasured |
| C23 | Grouped sparse primary multiplicities are 13–27% smaller than R290 arm E at L=8 and exact; grouped second differences match plain gaps within 0.2%; materialized arm D is not dominated but grows 2.1× over G between L=4 and L=8. | E | R292 §4: africa L=8 G 124,242 / GD 124,482 / E 142,753 / D 256,321 B; europe L=8 G 348,857 / GD 348,812 / E 478,005 B; africa L=4 D 67,722 < G 85,410 < GD 85,785 < E 124,345 B; all arms 0 wrong | two histories, two L values; no batched kernel; D unmeasured on europe at L=8 (memory) |

C19's caveat ("FTS5 does not reproduce the project tokenizer's phrase semantics") is
**superseded** by C21. C19's size comparison stands.

| C24 | On `tz europe` the complete archive beats every measured conventional baseline on both storage and exact-count latency, with zero exactness failures. | E | R292 §6: archive 3,414,112 B / p50 0.056 ms; sources + gap postings 5,138,453 B / p50 391.4 ms; contentful FTS5 18,972,672 B / p50 50.9 ms; contentless FTS5 presence 7,802,880 B / 0.263 ms (no counts) | the positional baseline is a SQLite self-join, not a tuned cursor; one corpus cell |
