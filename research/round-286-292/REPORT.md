# R286–R292: integrity contracts, certified execution and the CDG-Evolve MVP

Branch `research/round-286-292-cate`, based on the verified research head `9e3b220`
(R268–R272). `main` (`bb459f3`) and `publication/acmse-2027` (`54e9ac1`) were not modified.

Every number below is generated from a committed artifact by
`experiments/round-286..292`; the report itself is rendered from those artifacts.
No performance figure was typed by hand.

---

## R286 — integrity contract repair

Six feature-matched contracts over the same 954 committed frames and 3,581,751 B of
production data (`research/round-286/raw/integrity-matrix.json`).

| mutation class | n | V0 decode+length | V2 source digest | V3 frame digest |
|---|---|---|---|---|
| `declared_byte4` | 954 | 100.0% | 100.0% | 100.0% |
| `stratified` | 4770 | 73.1% | 99.4% | 100.0% |
| `truncated_last_byte` | 954 | 98.4% | 98.4% | 100.0% |
| `substituted_frame` | 4 | 0.0% | 100.0% | 100.0% |
| `reordered_frames` | 854 | 0.0% | 0.0% | 0.0% |
| `metadata_n_plus1` | 954 | 0.0% | 0.0% | 0.0% |
| `receipt_body_flip` | 1354 | 0.0% | 0.0% | 0.0% |
| `manifest_root_flip` | 100 | 0.0% | 0.0% | 0.0% |

* `declared_byte4` is the R242 control; it is **malformed in 954/954** frames, so it never
  exercises the class that matters.
* V0/V1 (codec-based) detect **73.1%** of the stratified sweep.
  V2 (the actual R242 contract) detects **99.4%**; V3/V4/V5 detect **100%**.
* Frame substitution: V0/V1 detect **0.0%**, V2+ detect 100%. A checksum cannot
  see a *valid re-compression of different content*.
* Reordering, metadata edits and receipt edits are invisible to every frame contract and are
  caught only by the manifest root (V5).
* Truncation of the last byte is missed by V0–V2 in exactly the 15 empty frames
  (`n = 0`), the same degenerate class that broke CI (R287).

Storage and verification cost (measured, not estimated):

| contract | overhead B | overhead % | verifier µs/frame |
|---|---:|---:|---:|
| V0 frame_only | 0 | 0.0% | 0.812 |
| V1 zstd checksum | 32779 | 16.638% | 4.54 |
| V2 source digest | 30528 | 15.496% | 4.54 |
| V3 frame digest | 61056 | 30.992% | 0.812 |
| V4 combined | 61056 | 30.992% | 0.812 |
| V5 manifest root | 64256 | 32.616% | 0.812 |

**Result:** a frame digest is simultaneously cheaper to verify
(0.812 µs vs 4.54 µs, 5.6x) and strictly stronger against corruption than
decode-then-digest. Zstandard's content checksum is error detection and is never called
authentication here.

### The 4,701 vs 4,770 reconciliation

The monitor was right that the taxonomy sums to 4,701. Cause: the audit built its five
positions with a **set**, so short frames collapse positions. 39 frames have 4 distinct
positions and 15 have 3, giving 39 + 30 = **69** mutations that never existed. R286 now
records **4770** attempted mutations including duplicates, so the nominal count is
true rather than assumed. No mutation outcome was discarded.

---

## R287 — independent reference pipeline, resolved

Same fixture, byte-identical production data (`sha256 00e199ef…`), same mutation code,
two runtimes:

| runtime | zstd | negative controls detected | verdict |
|---|---|---:|---|
| Node v24.22.1 | 1.5.7 | 100/100 frame controls | PASS |
| Node v22.23.5 | 1.5.7 | 96/100 frame controls | FAIL (the CI 196/200) |

The four undetected controls are **H007, H035, H056, H070**, all histories whose first revision is
empty. The frame is 9 bytes (`28b52ffd2000010000`); flipping byte 4 makes Node 24 raise
`Z_BUF_ERROR unexpected end of file`, while Node 22 returns a zero-length buffer that still
matches the empty source digest and length — so the control's predicate
`sha1(raw) != digest or len != n` reports "not detected".

**Conclusion:** the CI discrepancy was an evaluator defect at a degenerate input, not a
corruption-rejection failure. The monitor's earlier hypothesis (inert flips) was directionally
right but the mechanism is now identified exactly. No threshold was changed.

The altered-prefix control is repaired: it now calls the production chain function
(`atomic_receipts.chain`) and is mutation-tested. Five deliberate weakenings are each
detected:

| weakening | controls | accepted | verdict |
|---|---:|---:|---|
| none | 3449 | 0 | PASS |
| skip_chain | 3449 | 2962 | FAIL |
| accept_any_prefix | 3449 | 2962 | FAIL |
| truncate_compare | 3449 | 100 | FAIL |
| ignore_total | 3449 | 0 | FAIL |
| skip_receipt_digest | 3449 | 487 | FAIL |

---

## R288 — reporting consistency

15 fields in `research/round-268/REPORT.md` §6 disagree with `raw/r270-kernels.json`.
The intact artifact is authoritative; the errata is `research/round-288/errata.json`.

| m | selector picks differential | oracle differential | ratio | direction |
|---|---:|---:|---:|---|
| 1 | 460 | 151 | 3.05x | over-selects |
| 2 | 485 | 97 | 5.0x | over-selects |
| 4 | 492 | 104 | 4.73x | over-selects |

The report's sentence "under-picks the differential kernel" is **inverted**; the selector
over-selects it. The null verdict is unchanged. `experiments/round-288/consistency.py --check`
exits non-zero on drift and is wired into `.github/workflows/cdg-consistency.yml`.

### Coordinate-transport storage figure

Reference `r173-blocked-best-zstd` 1149721 B index-only,
candidate `transport` 744630 B index-only:
**35.23% reduction**. Complete archives:
2177676 vs 1764121 B = **18.99%**.
A 28% figure matches neither boundary; it originated in the monitor's dashboard, not in the
repository, and is withdrawn there.

---

## R289 — mathematics

The recorded counterexample `A="aa"`, `B="aaaa"`, copies `(0,0,2)`,`(0,3,2)` is **not a valid
decomposition** under the implementation: its destination extent is 5 > n = 4.
So the falsification of `(F-1)(m-1)` was not actually demonstrated by that example.

Correct statement, derived and proved:

> Let `c_1 < ... < c_k` be the interior boundaries of the maximal segments of the destination
> (copy or literal). Every crossing occurrence start lies in `(c_i - m, c_i)`, so
> `|X| <= sum_i min(m - 1, c_(i+1) - c_i) <= (S - 1)(m - 1)`.

The F-form fails for a different, simpler reason: it omits literal boundaries. Verification:
**758,456 exhaustive instances** up to length 7 over a 2-symbol alphabet, and
4,000 randomised instances up to length 40 over 3 symbols, with adjacent copies,
fragments, insertions, deletions and overlapping reference intervals:
**0 violations of the segment bound, 0 violations of the spacing bound**.
The spacing form is strictly sharper in **507,200 of 758,456** exhaustive
instances (66.9%) and never weaker.
No Lean toolchain exists here, so this is a paper proof plus computational verification,
not formal verification. Primary/secondary counting remains textbook; no novelty is claimed.

---

## R290 — provenance

Of **177** reachable refs, **zero** artifacts exist for R244, R245 and R260–R267.
Every claim resting on them (`C9`, `C12`, `F6`) is registered as `prose_only` or `unsupported`
in `research/round-290/claim-evidence-registry.json`. Nothing was reconstructed from prose.

---

## R291 — frozen long-chain benchmark

`research/round-291/bench/manifest.json` (`cce7df90794db009…`), frozen before any candidate ran.

* Real chains: README 45 revisions, manuscript series v0.1–v0.34, living-record series
  (19-22 → 19-34). **Real depths 128/256/512/1024 do not exist in accessible history and were
  not fabricated.**
* Synthetic chains to depth 64/128/256 with controlled edit rate and locality, labelled.
* Depths evaluated: 4, 8, 16, 32, 64.
* Holdout: synthetic depth 128 and 256 with a distinct salt, sealed
  (`7e1d8cf08bbcf58e…`) and read only by the final evaluation.

---

## R292 — CATE pilot and CDG-Evolve MVP

954 frames and 1170 query instances; **1170 exactness checks, 0 failures** across all three kernels and an
independent destination scan.

Search under an equal budget of 240 evaluations per method (dev):

| method | mean regret | p95 | max | tree size | evals |
|---|---:|---:|---:|---:|---:|
| random | 1.1150 | 1.6324 | 4.0267 | 13 | 240 |
| greedy | 1.1722 | 1.7053 | 12.0842 | 75 | 241 |
| gp | 1.0755 | 1.1145 | 12.0842 | 19 | 240 |
| bandit | 1.0279 | 1.0000 | 3.1027 | 15 | 240 |

Baselines on the same dev set: always-primal 18.8847, always-differential 45.9249,
always-dual 1.3046, count-only 1.0226, oracle 1.0.

**The headline is negative and it matters:** the trivial `count_only` rule
(**1.0226**) beats every evolved model (best 1.0279), and on the holdout the gap widens —
count-only 1.0156 versus the evolved 1.1627, while always-dual costs 3.8671.
Evolution beats always-dual by 3.3x but loses to the one-line structural rule.
The operator bandit beats uniform GP (1.0279 vs 1.0755), and both beat random
(1.115) and greedy (1.1722); the effect is real but smaller than the gap to
the simple control.

With machine-measured per-operation costs the same campaign reaches mean regret 1.0000 on dev and **1.0000 on the sealed
holdout** (gp). That is exact kernel ranking, and it is a warning rather than a triumph: the
measured cost is `units x constant + fixed`, which is exactly what the feature vector exposes,
so the model is identifiable and the search degenerates into calibration. The headline flips
between the two cost profiles (fixed units: 1.0279, behind count-only), which is why no
generality or Pareto claim is made from either run.

The restricted repair was rejected by the acceptance gate: it changed mean regret from
1.0279 to 1.0928 while leaving 5 violations above 2x.
Repair is not promoted.

### Why this reframes R272

R272 measured wall-clock at 2–40 µs and concluded the selector's tail regret was
noise-dominated. R292 shows the *structural* part of the problem is nearly trivial
(count-only is within 2.3% of the oracle on dev) and that the entire difficulty lives in
fixed per-invocation cost and Python overhead, which no coefficient-count model can see.
The next experiment must model fixed cost, not improve the tree search.

---

## What is not done

* R293+ (long-chain wall-clock campaign with fixed-cost accounting) was not run.
* Hosted scheduled batches are **not activated**; `.github/workflows/cdg-consistency.yml`
  is a push/dispatch gate only, with no cron, pending owner approval of the daily budget.
* No persistent worker was deployed: only the restartable engine plus its SQLite ledger exist.
* No claim in this campaign is classified GOLD.
