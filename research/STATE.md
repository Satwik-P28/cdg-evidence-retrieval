# CDG research state

Last updated: R272 checkpoint, branch `research/round-268-285-campaign`.
Publication branch `publication/acmse-2027` @ `54e9ac1` — untouched, not to be
modified or merged into.

## Where the evidence stands

| round | mechanism | verdict | strongest evidence |
|---|---|---|---|
| R247–R250 | modular residue certificates | **rejected** | 13–14% larger than exact postings under equal codecs (`research/round-250/REPORT.md`) |
| R251–R254 | exact coordinate transport, complete archive | **preliminary** | smallest exact index-only archive (744,630 B), but slower than R173 (3.12 ms vs 0.767 ms) (`research/round-254/REPORT.md`) |
| R255–R259 | shared transport on 30 real Git revisions; boundary index | **preliminary, narrower than claimed** | 11.09% pair savings vs a dictionary control; uncompressed-posting savings in the JS pilot; boundary kernel slower than resident postings (`research/round-255/REPORT.md`) |
| R260–R267 | sparse factorization, dual slabs, differential vectors, dispatch | **not in repository** | described second-hand only; no source, raw data or manifest exists on any ref |
| R268 | accounting and negative controls corrected | **established (within the inspected evidence)** | no frame checksum; 26–49% of single-byte mutations are valid frames for different content; R249 layouts re-presented under one codec (`research/round-268/REPORT.md` §2) |
| R269 | specification of the shared coordinate representation | **theoretically justified** | proofs + 9,578,297 exhaustive checks, 0 failures; boundary bound corrected to maximal segments (`PROOFS.md`) |
| R270 | unified primal/differential/dual exact counting | **established on AP at small scale** | 5,209 queries, 20,836 exact identities, 0 failures; 14,658 byte-verified intervals; serialized plans only |
| R271 | structural vs computational repetitiveness | **preliminary (constructed regimes)** | interval count and source size do not determine query work; differential rows can exceed full rows |
| R272 | analytical dispatch | **null at this scale** | median regret 1.0, p95 ≈ 5, max 33, all at 2–40 µs; noise-dominated |

## Hard constraints discovered

* AP revision order is global ingestion order, not per-article chronology. Every
  AP statement must carry that limitation.
* No zstd content checksum is written by the CDG frame writers; source
  authenticity currently rests on separately stored digests.
* `corpora/` and `.venv/` are gitignored; the AP cohort must be re-acquired with
  the frozen hash `005cf42b…c319e1e`.
* Lean 4 is unavailable on the host; no formal verification has been performed.

## Next checkpoint (R273+)

1. Freeze a long-chain history manifest (CPython `Doc/reference/*.rst`,
   first-parent order) *before* any candidate evaluation.
2. Run R273 storage sweep on the dual plan for `m ∈ {1,2,4,8}`, block sizes
   1–64, and the codec list in the protocol; charge every byte.
3. Only then re-run R272 dispatch on dense queries with real vector blocks.
