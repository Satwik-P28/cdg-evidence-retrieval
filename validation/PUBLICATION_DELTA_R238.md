# Publication delta — R238 against `publication/acmse-2027` @ `54e9ac14`

Base: `research/paper/manuscript-v0.34.md` on `publication/acmse-2027`
(`54e9ac1436f7b1a9630da6acb209999c138d4346`, frozen). This file records what R238
changes about the manuscript **and what it does not**. No manuscript file was edited
on this branch; the publication branch is untouched.

## 1. Numbers: no change

| manuscript location | statement | R238 evidence | delta |
|---|---|---|---|
| §4.36 | full AP snapshot/revision **245,412,623 B**; snapshot/quotient **182,743,823 B**; marginal/revision **219,925,031 B**; marginal/quotient **157,256,231 B** | `R238-AP-74364`, all four byte-exact | **none — confirmed** |
| §4.36 | combined reduction **35.92%** | 35.9217% recomputed from the fresh bytes | none |
| §4.36 | feature-matched effect **13.95%** | 13.9472% (marginal coding at fixed quotient index) | none |
| audit M21B / M21C | 10.39% (fixed revision), 28.50% (fixed marginal) | 10.3856% / 28.4955% | none |
| §4.36 | CPython 8,601,555 → 4,975,688; BIPs 7,033,959 → 4,611,175; Git 8,440,385 → 5,242,971; K8s 2,912,939 → 2,094,000 | four cohorts byte-exact, datasets recomputed from checkout | none |
| §4.38 / R206 | Flask marginal/revision 3,383,025; Django 6,834,858; five pack arms each | byte-exact, both corpora | none |

Consequently: **no manuscript number requires correction.** The only change is to the
strength of the claim, not the value — §4.36 was supported by an audited committed
result and is now supported by a fresh execution from a re-acquired upstream
database that was verified against the frozen `SOURCE_SHA`.

## 2. Numbers that remain audited-only, and must stay labelled that way

* **§4.14 (R138)** — complete archive **312,521,715 → 223,142,857 B**, payload
  **149,369,811 → 59,982,761 B**. Different policy family (`bounded_anchor`), not
  re-executed by R238. Do not let the new AP evidence be read as confirming §4.14.
* **§4.15 (R139)**, **§4.18 (R142)** Git/coalesced AP arms, **§4.20–§4.24**,
  **§4.30–§4.35** index experiments — unchanged, audited only.
* **§4.36 process-I/O counters** — R238 measured different values (ingestion
  `write_bytes` 13,172,023,296 vs 12,808,536,064 for snapshot/revision; reopen-advised
  rank `read_bytes` 254,758,912 vs 74,625,024). They are page-cache counters, not a
  deterministic target, and the manuscript's own wording already calls them
  process-accounted. **Do not add a reproduction claim for them, and do not treat the
  divergence as an error in the committed run.**
* TimIR/MonetDB/Lucene, WikECD, Wikipedia holdout, alpha×beta sweep, Docker image,
  cold device I/O — still not executed.

## 3. Text changes: none required; two optional, not applied

Optional additions a future manuscript revision could carry (none applied here,
because this branch does not edit the publication branch):

1. §4.36, one clause after the four totals: "These four totals were re-executed at
   R238 from the upstream AP release, whose decompressed database was verified
   against the frozen source digest; every byte matched, and the process-I/O counters
   did not, as expected for page-cache accounting."
2. §5 Limitations: replace any implication that the largest cohort was never re-run
   with "the largest cohort was re-executed in R238; the §4.14 bounded-anchor family
   and the external baselines were not."

## 4. Status changes for the reviewer handoff

| item | before R238 | after R238 |
|---|---|---|
| AP cohort execution | `NOT_RUN` in `scope_matrix` | `EXECUTED`; `make reproduce-all` exits 0 when AP runs, 3 only when the database is absent |
| reviewer archive | built and audited once, by hand, at one commit | built, extracted and re-run by `make verify-archive`, fail-closed, in CI |
| independent human reproduction | PENDING | **PENDING** — unchanged; no reviewer exists and no AI substitutes for one |

## 5. Things R238 explicitly does not license

* It is not independent reproduction, and it does not support an ACM
  reproducibility badge.
* It does not show that AP's I/O accounting or timings are stable.
* It does not extend the confirmed result to the R138 bounded-anchor family.
* It does not repair the known ledger/prose mismatch R237 documented, nor the stale
  root `MANIFEST.json`; both are recorded there and left alone.
