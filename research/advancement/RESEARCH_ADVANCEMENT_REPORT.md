# Research advancement report — R233–R245 sprint

Branch `research/round-233-advancement-sprint`, started from `7eb8481` (the R224 head).
`publication/acmse-2027` was not modified, not checked out and not rebuilt.

## 1. What materially improved

**One mechanism moved the Pareto front, and one measurement explains why it does not move it
further.**

The mechanism: the stable-segment projection of R224 stored its anchor positions
*document-major*, so a term query decoded every term of every document's checkpoint — 120
document vectors, 153 unrelated lists, per query term. Storing the same anchor positions
*term-major*, in independently decodable blocks whose id is arithmetic (`term // k`) and
therefore directory-free, removes that cost without changing a byte of the maps, the
exceptions or the dictionary:

| | R224 arm P | R235 `SL16` |
|---|---|---|
| complete archive (AP) | 2,142,208 B | 2,170,880 B |
| vs compact control | −20.15% | −19.08% |
| P95 @ 4 MiB | 4,799 µs | 3,646 µs |
| compressed bytes activated per term | 169.3 kB | 10.5 kB |
| bytes activated per term, `SL1` | — | 0.90 kB |
| zero-cache median | 124,968 µs | 6,562 µs |

The measurement that bounds the result: after the checkpoint decode is gone, the residual
gap to the compact positional control is per-occurrence *projection work* — the projection
computes at query time what the control stored in advance. It is concentrated in multi-term
queries (`long_phrase`: 6.18× the control's median; unigram: 1.66×), and it is exactly the
`O(a log I + a + e + o)` term that R236 proves and demonstrates is independent of document
length (1000× length, 1.06× time).

So the sprint's contribution is a **measured Pareto trade-off**, not a win on both axes:
19% fewer persistent bytes at 1.79× the control's P95, with per-term activation reduced by
16× (188× at full isolation). The brief's ambitious target — ≥20% smaller with P95 within
20% — was not met; the closest point (`SL64`, exactly −20.00%) sits at 2.43× the control's
P95.

## 2. What was actually executed

| deliverable | round | artifact |
|---|---|---|
| synthesis + 5 hypotheses + selection | R233 | `research/rounds/round-233/report.md` |
| prior-art audit and originality matrix | R234 | `research/rounds/round-234/report.md` |
| term-sliced checkpoints, 4 layouts, 2 corpora, exactness + storage + latency + activation | R235 | `experiments/round-235/{slice.py,bench_slice.py,tests}`, `experiments/round-235/out-*` |
| output-sensitivity bound + real-corpus and length-controlled validation | R236 | `experiments/round-236/{outsensitive.py,lengthscale.py}`, `experiments/round-236/out-ap` |
| per-term resource contracts + measured storage frontier | R237 | `research/rounds/round-237/report.md`, `experiments/round-235/out-ap/activation-per-term.json` |
| status, specification and falsification criteria for the rest | R238–245 | `research/rounds/round-238-245/report.md` |

Test status: `pytest experiments/round-235/tests experiments/round-224/tests experiments/round-219/tests`
→ 20 + 19 + 25 = **64 passed** (verified after the last code change; see
`REPRODUCTION_PACKAGE/`).

## 3. Strongest new results

1. **Term-addressable anchors work.** Per-term compressed activation falls from 169 kB to
   0.9–10.5 kB (188×/16×) with exactness preserved on 9,028,300 AP cells and 930,657 Flask
   cells, 0 diffs, and layout parity (PB/SL/SC return identical positions).
2. **The projection is output-sensitive and length-independent.** Fixed `a = 2`, `o = 3`,
   `L` from 100 to 100,000 tokens: 4.57 → 4.84 µs (1.06×).
3. **The storage price of an activation contract is measured.** Tightening the per-term
   activation bound from 169 kB to 10.5 kB costs 2.8% more index bytes; to 0.9 kB costs
   24.5%. This is the first storage/contract curve in the programme that is a curve rather
   than a point.
4. **The residual cost is localised.** Multi-term phrases are where the projection loses to
   the control, which gives the next optimisation a target with a number attached.

## 4. Failed hypotheses and non-results

| id | hypothesis | outcome | cause |
|---|---|---|---|
| N51 | exact-content anchor dedup reduces projection storage | **falsified on the available corpora** | 0 duplicate anchor contents in 120 AP and 40 Flask anchors |
| N52 | per-term isolation is free (one frame per term) | **falsified** | 10,422 frames cost 370,775 B over 299,243 B of payload (+24% over the doc-major anchor component) |
| N53 | cross-domain transfer can be shown in this environment | **blocked, not falsified** | no network dataset access; two corpora, both previously examined |
| N54 | a native codec comparison is possible offline | **blocked, not falsified** | no PISA/FastPFor/Stream VByte/Lucene build available |
| N55 | the projection matches the compact control's tail latency at ≥20% fewer bytes | **falsified** | `SL64` (−20.00%) is 2.43× the control's P95; `SL16` (−19.08%) is 1.79× |
| N56 | term slicing removes the latency penalty entirely | **falsified** | residual per-occurrence projection work; 2.27× median at `SL16` |

## 5. Unresolved blockers

* No tier-4 (genuinely unused) corpus and no new domain: every number here is on AP or Flask
  docs, both previously examined. No prospective claim.
* No external compressed-index baseline: no claim of superiority over PISA/Lucene/PISA-style
  codecs, and the byte numbers are a lower bound on what a real codec would give.
* No figures; nothing was visually inspected. Figure specifications are in the writing
  briefs and the data is in `FINAL_PARETO_FRONTIERS/frontier.json`.
* Single pass per arm; run-to-run P95 variation measured at 12%, so no claim rests on a
  sub-15% difference.

## 6. Safe for publication vs future work

Safe (with the stated scope): the exactness result, the activation reduction, the
output-sensitivity statement, the contract/storage curve, and the negative results.

Future work: everything in R238, R241, R242, R244; the joint source+index certification
claim; any external-system comparison; any cross-domain generalization claim.

## 7. Where this leaves the ACMSE submission

Unchanged and independent. `publication/acmse-2027` still points at `54e9ac1`; nothing in
this sprint rewrites its claims, and no ACMSE number is re-derived here. The manuscript
improvement brief lists only items that could be added *with* their new evidence, if the
author chooses.
