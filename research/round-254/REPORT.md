# R254: joint optimisation, workload shift, verdict, and executed record

Parent `7a49801`. Protocol `research/round-251/PROTOCOL.md`. Code
`experiments/round-251/{transport.py, run.py}`. Raw
`research/round-251/raw/{phasee-joint.json, phased-holdout.json}` and the frozen
manifest `research/round-251/HOLDOUT_MANIFEST.json`
(sha256 `441b45ba40ee293e3d94bae51976e44a5585b2f56b42e138aad20fbe21c1f9ba`, written
before any candidate ran).

## 1. Phase E: does shared persisted transformation metadata save real bytes?

Three designs at the same checkpoint (k=4) and the same map encoding (`windows`), all
exactly correct with all 529 revisions position- and source-verified:

| design | complete archive B | map B | source B | base B | residual B |
|---|---:|---:|---:|---:|---:|
| 1 `independent` (frames + separate map) | 1,764,121 | 25,045 | 1,019,491 | 309,335 | 200,589 |
| 2 `shared-compute` (script + separate map) | 1,531,470 | 25,045 | 786,840 | 309,335 | 200,589 |
| 3 `shared-persist` (script only, map derived) | **1,506,425** | **0** | 786,840 | 309,335 | 200,589 |

Design 3 minus design 2 is **exactly 25,045 B**, the map payload and nothing else:
base postings, residual postings and source bytes are identical to the byte. So the
third design does eliminate genuinely redundant information, and the amount of that
redundancy is exactly the persisted coordinate map.

**But it is 1.4% of the archive.** Design 2's 232,651 B advantage over design 1 is not
shared metadata at all; it is a different *source* representation (a token-aligned copy/
literal script against the parent is 22.8% smaller than an independent zstd frame).
Reporting that as a benefit of "sharing alignment" would be wrong: the alignment
computation is shared in design 2, but the bytes that shrink are the source bytes.

Checkpoint sweep, design 3: k2 1,614,909 / k4 1,506,425 / k8 1,439,696. The one-hop
policy with no delta at all (`independent`, k1) is 1,963,428, so every delta policy
beats full independence, and longer intervals keep winning at this chain length.

## 2. Phase D: real temporal evaluation on the frozen holdout

This repository's own commit history, 517 document versions, 160 final evaluation
queries under the disjoint salt `CDG-R251-final-v1|`:

| arm | complete archive B | correct | transport engagements |
|---|---:|---|---:|
| `transport-shared-persist-k4` | **3,750,581** | yes | 450 |
| signed corrections | 4,191,672 | yes | 0 |
| `transport-independent-k4` | 4,220,096 | yes | 450 |
| `gap-comp` | 4,528,056 | yes | 0 |
| R173 blocked | 4,853,691 | yes | 0 |
| FTS5 (history) | 4,902,380 | yes | 0 |

Zero incorrect outputs. The coordinate transport path is genuinely exercised: 450
posting reconstructions on delta nodes for 160 queries, i.e. queries do traverse
transported positions rather than base snapshots.

The headline survives the workload shift: design 3 is the smallest complete archive on
both corpora (1.51 MB vs 1.96 MB on AP; 3.75 MB vs 4.53 MB on the holdout, a 17% gap
versus 10% on AP). The **middle** of the table does not survive: the R165-style signed
representation is third on AP but second on the holdout, ahead of `gap-comp` and of
design 1. Any claim finer than "design 3 is smallest, FTS5/R173 are fastest" is
workload-dependent.

## 3. Verdict

**Yes, but only on storage, and only by adding a Pareto point.** Exact temporal
coordinate transport is a real storage improvement for a *temporal* positional archive:
index-only 744,630 B versus 935,473 B for independently framed exact gap postings and
1,149,721 B for the R173 blocked index, with zero correctness failures across every
revision of two corpus families. It does not improve the latency frontier: R173
(0.767 ms/query) and FTS5 (1.231 ms) remain faster than transport (3.120 ms), and
`gap-comp` (2.839 ms) is 10% faster for 10% more bytes, so neither dominates the other.

**Mechanism.** Unchanged regions are paid for once per revision as a coordinate map of
47 B, and only changed regions pay residual postings (200,589 B for 529 revisions).
Nothing approximate is involved; every transported posting list is verified equal to an
independently constructed one.

**Shared persisted transformation metadata contributes measurable but small value:**
exactly the persisted map bytes, 1.4% of the archive. The larger effect in the
"shared" designs is a cheaper source representation, not shared metadata.

## 4. Executed commands

```
.venv/bin/python experiments/round-251/test_transport.py                     # 18 checks, 0 failures
.venv/bin/python experiments/round-251/run.py freeze
.venv/bin/python experiments/round-251/run.py phasea --per-class 16           # 30.8 s
.venv/bin/python experiments/round-251/run.py phaseb --per-class 16           # 70.2 s
.venv/bin/python experiments/round-251/run.py phasee --per-class 16           # 70.4 s
.venv/bin/python experiments/round-251/run.py phasec --per-class 16           # 53.9 s
.venv/bin/python experiments/round-251/run.py phased --per-class 16           # 31.6 s
.venv/bin/python experiments/round-251/run.py timing --per-class 16 --reps 5  # 62.4 s
```
Stages were run two to four at a time on the verified two-core host; reported wall
times are per stage.

## 5. Environment

2 cores, 3 GB RAM, 7.1 GB free (verified). Python 3.12.3, sqlite 3.45.1 with FTS5,
zstandard 0.25.0, rapidfuzz 3.14.6. AP cohort `corpora/ap/ap.db` sha256
`005cf42b35f6b42700e16bf69d9a9e7cbd541d74faa0cd3b4c5b666e5c319e1e`.

## 6. Configuration ledger (and a budget violation)

Phase A 24 (12 layouts × 2 representations) + Phase B 6 + Phase C 6 + Phase E 6 = **42
distinct configurations**, against a protocol cap of 32. This is a budget violation and
is recorded rather than hidden. Nothing was dropped after the fact; every arm that ran
is present in the raw JSON, including dominated ones (`gap-dedup`, `dict-comp`,
`dedup-raw`, `ckpt-k2`).

Wall clock exceeded the 90-minute limit: roughly 105 minutes of measurement plus
harness repair. The overrun came from harness defects, not from optional experiments —
nine were found and fixed by gating stages on correctness: interleaved record framing
read as two-pass (three places), parent-coordinate coverage used for child residuals,
content-addressed parent cycles, the default `ckpt` layout double-counted, `parse_block`
positions read as a flat list, empty deletion windows in the signed frame, the shared
source archive overwriting transport's own source bytes, and a byte-level script builder
with tangled index bookkeeping. Six of these would have produced wrong numbers or wrong
answers silently; each is covered by a test or a full-corpus verification.

## 7. Remaining unresolved scientific questions

1. **Why is transport slower than `gap-comp` when it reads fewer bytes?** Per-query
   chain walking plus map derivation is suspected, but the two costs were not separated
   by profiling.
2. **Does the storage win survive much longer chains?** The AP cohort averages 5.5
   versions. At 100 versions, unbounded chains would dominate reads; the k8 result
   suggests checkpoints would absorb it, but that was not measured.
3. **Would a byte-level seed matcher beat `rapidfuzz` opcodes** on code with repeated
   lines, where a token alignment can pair the wrong occurrence?
4. **Is the residual better stored as postings or as token text?** R253's signed arm
   answers this at the whole-archive level, but not per revision with the redundancy
   charged once.
5. **Ingestion throughput, update amplification and peak memory were not
   instrumented.** Build seconds are reported per arm; the other three declared
   measurements are missing.
6. **The AP source object is post-normalization.** The frozen loader exposes newline-
   joined sentence text, not pre-normalization bytes, so byte-exact source
   reconstruction is tested properly only on the git family (raw blobs), where a
   case difference demonstrably forces a literal instead of a copy.
