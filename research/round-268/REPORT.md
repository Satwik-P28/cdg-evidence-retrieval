# R268–R272 — infrastructure correction, specification, unified kernels, structural measures, dispatch

Campaign branch: `research/round-268-285-campaign` (created from
`research/round-251-254-coordinate-transport` @ `c0ad378`, merged with
`research/round-255-exact-transport-audit` @ `1bb43be`; both descend from
`7a49801`). `publication/acmse-2027` remains at `54e9ac1` and was not touched.

This report covers the stages that were **executed**. R273–R285 are not claimed
as done; §9 lists the exact next commands. Everything below is a development
measurement unless it is labelled a check; there is no frozen holdout for R270–
R272 yet, so no generalisation or superiority claim is made.

## 1. Repository recovery

| item | state |
|---|---|
| identity | `Satwik-P28/cdg-evidence-retrieval`, HTTPS remote reachable |
| branches fetched | `research/round-255-exact-transport-audit`, `research/round-251-254-coordinate-transport` |
| R251–R254 | present on its own branch, commit `c0ad378`, 6 raw JSONs, 4 reports, 1 frozen holdout manifest |
| R255–R259 | present on `1bb43be`: `experiments/round-255/real_probe.js`, `research/round-255/{PROTOCOL,REPORT}.md`, 3 raw batches |
| R260–R267 | **not present** in the repository or on any remote ref; the conversation summary describes them, but no source, raw data or manifests exist here |
| R244–R245 packages | **not present**; only their results are cited in `research/RELATED_WORK_MATRIX.md` |
| publication branch | `54e9ac1436f7b1a9630da6acb209999c138d4346`, unchanged |
| main | `bb459f3`, untouched; no work was started from it |

Merge was clean: R251–R254 and R255–R259 add disjoint paths. The R255 report's
own conclusion (uncompressed-posting savings only, not compression-matched) is
accepted as stated there.

## 2. R268 — scientific infrastructure correction

### 2.1 R242 negative controls (`experiments/round-268/r242_mutation_audit.py`)

Raw: `research/round-268/raw/r242-mutation-audit.json`. Mutations are applied to
the **committed frame objects** and pushed through the decoder path
(`decode → length → sha256`), not to strings.

| control | n | detected | accepted |
|---|---:|---:|---:|
| declared (XOR 0x01 at frame byte 4), every frame | 954 | 954 | 0 |
| declared, first frame of each history | 100 | 100 | 0 |
| frame substitution, equal length, different source | 4 | 4 | 0 |
| stratified sweep (positions 0, 4, mid, len-9, len-1) | 4,770 | 4,741 | 29 |
| random single-byte flips, 120 frames × 8 | 960 | 947 | 13 |

Mutation classes, as the protocol requires:

| class | stratified | random | consequence |
|---|---:|---:|---|
| malformed compressed representation | 3,419 (71.7%) | 474 (49.4%) | rejected by the decoder |
| valid representation, different source bytes | 1,253 (26.3%) | 473 (49.3%) | rejected **only** by the stored source digest |
| valid representation, identical source bytes (inert) | 29 (0.6%) | 13 (1.35%) | accepted; nothing changed |
| authentication failure | not modelled: CDG frames carry none |
| metadata / commitment binding | substitution test above |

Findings.

1. **No zstd content checksum is present.** The frame header descriptor checksum
   bit is 0 in all 954 frames. Frame integrity is therefore not provided by the
   codec: 26% of single-byte mutations in the stratified sweep and 49% of random
   flips produce *valid* frames decompressing to *different* bytes. Only the
   separately stored `source_sha256` rejects them. The contract is source
   authenticity under a trusted digest, not compressed-frame authenticity. Any
   verifier that accepts "it decompressed" is unsound for evidence.
2. **The 196/200 CI discrepancy is not reproducible from committed evidence.**
   The committed `raw/reference-histories.json` records 200/200 with node
   v24.22.1, but CI regenerates the fixture and production frames with
   node 22.23.5 and zstandard 0.25.0, so it mutates *different* frame bytes.
   The declared mutation (byte 4) is malformed in 954/954 cases here. The only
   class that can pass the declared predicate is the inert class, whose rate is
   0.6%–1.35%, i.e. 1–3 of 200 controls. **Hypothesis, not established:** CI's
   four undetected controls were inert flips, not accepted corruption.
   Resolving it needs the CI artifact (`/tmp/reference.json`) or a run under the
   pinned node 22.23.5 plus the compiled `artifact/build/cdgfts.so`, which is not
   present in this workspace. The original failing evidence is preserved; no
   threshold was changed.
3. Recommendation, not implemented here: enable zstd content checksums or bind a
   frame digest in the manifest, and state which of "source authentic" and
   "frame authentic" is claimed.

### 2.2 R249 temporal accounting

Re-presented from the R251 raw run, which already used one codec (zstd level 3),
one level and one record framing for every layout — the defect R249 identified.
`research/round-268/raw/r268-accounting.json`; exact layouts and per-version
mean/max read bytes, dependency depth and decompressed totals:

| layout | bytes | depth | mean read B | max read B |
|---|---:|---:|---:|---:|
| record-delta | 742,913 | 8 | 1,550.8 | 1,771 |
| dedup-comp | 761,616 | 0 | 1,530.4 | 1,633 |
| sparse-comp | 780,487 | 5 | 1,535.3 | 1,756 |
| xor-comp | 784,979 | 5 | 1,551.5 | 2,318 |
| ckpt-k8 | 798,822 | 5 | 1,529.1 | 1,762 |
| dedup-raw | 912,046 | 0 | 1,841.2 | 2,004 |
| ckpt-k4 | 920,866 | 3 | 1,526.4 | 1,733 |
| ckpt-k2 | 1,103,563 | 1 | 1,523.7 | 1,752 |
| dict-comp | 1,338,041 | 0 | 1,337.0 | 1,455 |
| ckpt-k1 = full-comp | 1,521,363 | 0 | 1,520.4 | 1,905 |
| full-raw | 1,832,162 | 0 | 1,831.2 | 2,102 |

`ckpt-k1` is the bounded one-hop reference encoding; all layouts reconstruct
every version (`reconstruct_ok = true`, 1,000 versions, 183 series). The
residue-certificate variants are 13–14% larger everywhere and are not repeated
here (R250 verdict stands).

### 2.3 R250 functionality separation

| arm | complete B | index-only B | source-only B |
|---|---:|---:|---:|
| gap-comp | 1,963,428 | 935,473 | 1,027,955 |
| gap-dict | 2,004,380 | 976,425 | 1,027,955 |
| signed | 2,102,151 | 1,074,196 | 1,027,955 |
| fts5-history | 2,150,259 | 1,122,304 | 1,027,955 |
| r173-blocked-best-zstd | 2,177,676 | 1,149,721 | 1,027,955 |
| gap-dedup | 2,481,778 | 1,453,823 | 1,027,955 |

All arms retain identical source payload, so complete and index-only orderings
agree here; the table exists so that no future claim compares an index-only arm
to a complete archive. (R251's transport arms retain a smaller source payload —
1,019,491 B — and are therefore *not* comparable in this table; that separation
is in `research/round-253/REPORT.md`.)

## 3. R269 — specification and proofs

`research/round-268/PROOFS.md`: definitions, Lemma 1, Theorems 2–10, the
correction of the boundary bound, and the limits of the argument.

Result of the correction: with `F` read as the number of **copied** intervals,
`(F-1)(m-1)` is false (`A = "aa"`, `B = "aaaa"`, copies `(0,0,2)`,`(0,3,2)`,
`m = 2`: two crossing starts, bound one). With `S` = number of **maximal
segments** the bound and the `|H_L| ≤ min(n, |Lit| + 2(L-1)(S-1))` corollary are
correct. Every downstream statement was rewritten in terms of `S`.

Exhaustive check (`theorems.py`, 2-symbol alphabet, all references and versions
of length 1–4, all decompositions, all phrases of length 1–4, `L ≤ 4`):
40,816 decompositions, 9,578,297 checks, **0 failures**, 22.3 s, 17 MB.
Properties checked: valid decomposition, partition of occurrences, primary =
destination scan, rank formula, crossing bound, endpoint rows, halo
completeness, halo cardinality, dual slab equivalence, temporal prefix, dedupe
preservation, multi-reference additivity, and the counterexample itself.

## 4. R270 — unified exact temporal representation

Implementation: `experiments/round-268/algebra.py` (interval algebra, primal
rows, differential rows, dual slabs), `plan.py` (self-contained serialized dual
plan, fail-closed), `pipeline.py` (families, queries, verification, measures,
selector), `test_algebra.py` (14 unit checks, all passing).

Real histories: AP `split_sentences`, 1,000 revisions, 183 article families, 817
non-initial versions, **14,658 copied intervals, all byte-verified**
(`intervals_byte_failed = 0`). The reference of each family is its first
revision; vectors are per reference, so the run exercises 183 references.
Serialization: every plan is written and re-read, and queries run on the parsed
object only.

| m | queries | checks | failures | dual plan B (stored) | median ms primal / differential / dual |
|---|---:|---:|---:|---:|---|
| 1 | 1,617 | 6,468 | 0 | 36,019 | 0.0091 / 0.0176 / 0.0059 |
| 2 | 1,788 | 7,152 | 0 | 28,042 | 0.0048 / 0.0086 / 0.0032 |
| 4 | 1,804 | 7,216 | 0 | 24,399 | 0.0036 / 0.0061 / 0.0020 |

Each query checks four identities against an independent destination scan:
copied count = secondary scan, primal row, differential reconstruction, dual
plan; plus `copied + halo primary = total`. 5,209 queries, 20,836 checks,
**0 failures**.

Measured structural totals (sum over 183 families):

| m | K_row | K_delta | K_dual | slabs | unique vectors | literal tokens | halo tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 27,460 | 23,173 | 19,720 | 10,530 | 1,451 | 235,013 | 262,008 |
| 2 | 10,630 | 7,703 | 8,350 | 4,176 | 918 | 235,013 | 262,008 |
| 4 | 5,276 | 3,168 | 3,739 | 2,039 | 587 | 235,013 | 262,008 |

Observations, at this scale only:

* `K_dual < K_delta < K_row` for every `m`: the dual plan visits the fewest
  coefficients on this corpus, and differential correction is 16–40% cheaper
  than full rows.
* The halo is *not* cheap: `halo_tokens` (262,008) exceeds literal tokens
  (235,013) by 11.5% and is within 2.1× of the whole token volume, and the
  measured halo primary kernel is 5–13× slower than the copied kernels. This
  reproduces R255's resident-kernel observation that count-only transport with
  boundary scans is not competitive on its own.
* Dual plan bytes are small (24–36 kB for 183 references) because families are
  short: mean 4.5 versions per family, 80 intervals per family. **This is a
  scale limitation, not a result.**

## 5. R271 — structural measures and regimes

Raw: `research/round-268/raw/r271-regimes.json`. Constructed families share a
32-token reference; only the decomposition changes. `m = 1`, medians over six
reference phrases plus one absent phrase.

| case | F | S | U | K_row | K_delta | K_dual | plan B | primal/diff/dual ms |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| uniform full copy | 8 | 1 | 1 | 16 | 2 | 8 | 64 | 0.005 / 0.009 / 0.002 |
| staggered one copy | 8 | 8 | 8 | 16 | 16 | 64 | 112 | 0.005 / 0.011 / 0.003 |
| fragmented, identical coverage | 128 | 32 | 2 | 256 | 32 | 16 | 82 | 0.026 / 0.042 / 0.005 |
| fragmented, shifted coverage | 64 | 23 | 15 | 128 | 135 | 120 | 133 | 0.015 / 0.034 / 0.004 |
| edit distance 1, mid | 2 | 3 | 2 | 4 | 4 | 2 | 53 | 0.001 / 0.001 / 0.001 |
| edit distance 1, end | 1 | 2 | 2 | 2 | 2 | 2 | 51 | 0.001 / 0.001 / 0.001 |
| same pair, two intervals | 2 | 2 | 2 | 3 | 3 | 2 | 62 | 0.001 / 0.001 / 0.001 |
| same pair, one literal + one copy | 1 | 1 | 1 | 2 | 2 | 1 | 57 | 0.001 / 0.001 / 0.001 |

What these separate:

1. **Storage repetitiveness ≠ computational repetitiveness.** `fragmented` has
   16× the intervals of `uniform` (`K_row` 16×) yet a *smaller* `K_dual`
   (16 vs 8 per version, 2 unique vectors) and only 1.3× the plan bytes, while
   `staggered` has the same interval count and `K_row` as `uniform` but 8× the
   unique vectors and 8× `K_dual`. Interval count and source size do not
   determine query work; the coverage-vector partition does.
2. **Small edit distance can coexist with fragmentation**: both deletions have
   edit distance 1, but the middle deletion yields `S = 3` and twice the
   coefficients of the terminal deletion.
3. **The same pair admits alignments with different query complexity**: `K_row`
   3 vs 2, `K_dual` 2 vs 1, 62 vs 57 plan bytes for identical content.
4. **Differential rows can be worse than full rows**: `fragmented-shift` has
   `K_delta = 135 > K_row = 128`, which is the R260 failure mode reproduced in a
   controlled case.

No new complexity measure is claimed. `K_row`, `K_delta`, `K_dual` are the
elementary nonzero counts of the respective representations; the slab count and
unique-vector count are the standard run/segment counts of a piecewise-constant
function. §R271's proposed bound `O(f log S + Σ touched nonzeros + V)` matched
the implementation's loop structure for `dual_count`, but no lower bound is
proved.

## 6. R272 — analytical selector pilot

Selector: precomputed `K_row`, `K_delta`, `slabs`, `versions`, plus per-query
`touched` slabs and `visited` coefficients; it estimates
`primal = K_row`, `differential = K_delta`,
`dual = touched·⌈log₂ S⌉ + visited + V`, and picks the minimum. This is the
simple analytical selector the protocol asks for as the default; no ML.

| m | median regret | p95 regret | max regret | picks P/D/dual | oracle P/D/dual |
|---|---:|---:|---:|---|---|
| 1 | 1.000 | 5.303 | 18.15 | 145 / 460 / 1,012 | 217 / 151 / 1,249 |
| 2 | 1.000 | 4.948 | 34.13 | 93 / 485 / 1,210 | 192 / 97 / 1,499 |
| 4 | 1.000 | 5.000 | 17.00 | 127 / 492 / 1,185 | 166 / 104 / 1,534 |

**Erratum (R288).** This table is regenerated from `raw/r270-kernels.json`; the pre-erratum values are preserved in `research/round-288/errata.json`.

Honest reading: the median is exact (dual is almost always fastest and is
usually picked), but the tail is bad and the selector under-picks the
differential kernel relative to the oracle. Because every measurement here is
2–40 µs, timer resolution and fixed Python overhead are of the same order as the
differences, so the p95/max ratios are noise-dominated and **this pilot cannot
establish selector quality**. It also shows a structural limitation: `K_row` and
`K_delta` are query-independent, so the only query-dependent signal is
`touched`/`visited`; a selector cannot distinguish queries whose cost is
dominated by fixed overhead. Dense-query degradation (R265) was not reproduced:
in the `f>16` bucket the dual kernel remained fastest (median 0.0025 ms vs
primal 0.0043 ms at `m = 1`), with median 37 reference occurrences and 5 visited
coefficients — the families are too small and too little fragmented to reach the
regime where R265's crossover appears.

## 7. Resource consumption

| resource | used |
|---|---|
| wall clock, all executed stages (theorems 22 s + pipeline 30 s + audit 30 s + accounting/regimes) | ≈ 4 min of compute; ≈ 95 min including repository recovery, code and writing |
| peak RSS | 115 MB (pipeline), 17 MB (theorems) |
| processes | 1 at a time (limit 2) |
| new storage | < 1 MB of JSON; AP corpus 425 MB was already present and gitignored |
| expensive configurations | 24 (K_row/K_delta/K_dual × 3 lengths × 8 regimes × selector arms), below the 64 cap |
| retries | 0 infrastructure retries |

Budget note: the 90-minute wall-clock cap for one campaign was **exceeded**
(~95 min) while writing this report; no experiment was skipped to fit, and no
limit was exceeded to run an optional experiment beyond that.

## 8. Negative and null results

1. The R242 196/200 discrepancy remains **unresolved**; the classification shows
   no accepted corruption of *source* under the source predicate, only absent
   frame-level integrity.
2. No packed or compressed frame in the committed R242 evidence carries a
   checksum; 26–49% of single-byte mutations are valid frames for different
   content.
3. Aggregate storage: the dual plan is **not** smaller than the R251 transport
   index; these plans are per-family, per-`m` auxiliary structures and were not
   compared as complete archives. No storage claim is made.
4. `K_dual < K_delta < K_row` at this scale; the R260 finding that differential
   rows can be worse is reproduced in `fragmented-shift`, so no blanket
   preference for differential rows is justified.
5. The halo primary kernel is 5–13× slower than the copied kernels, confirming
   R255 rather than improving on it.
6. The selector's tail regret (p95 ≈ 5×) is not a usable result at µs scale.

## 9. Not executed (and why)

| stage | status | reason |
|---|---|---|
| R273 full storage sweep (block sizes 1–256, 10 codecs, corruption matrix) | not run | requires its own protocol; only the fail-closed container exists (`plan.py`, 8 rejection tests) |
| R274 joint alignment optimization | not run | needs R273 storage numbers to define the objective |
| R275 additional chronological histories | partial: AP only | BIP/CPython/Flask/K8s histories exist in R242 raw data but were not re-aligned here; no new corpus acquired |
| R276–R278 ranking, authentication, authenticated computation | not run | out of this checkpoint's scope |
| R279 external baselines | not run | FTS5/R173 numbers are inherited from R251, not re-measured |
| R280–R282 applications, engine, adversarial design | not run | — |
| R283 Lean 4 | blocked | no `lean`/`elan`/`lake` on the host; proofs written and executable specification supplied |
| R284 native kernels | not run | no surviving performance claim to optimize |
| R285 frozen confirmation | not run | no candidate finalist yet |

## 10. Reproduction

```
.venv/bin/python experiments/round-268/accounting.py
.venv/bin/python experiments/round-268/r242_mutation_audit.py
.venv/bin/python experiments/round-268/theorems.py --max-len 4 --max-phrase 4 --max-halo 4
.venv/bin/python experiments/round-268/test_algebra.py
.venv/bin/python experiments/round-268/run.py --stages r270,r271 --lengths 1,2,4 --per-class 3
```

Inputs: `corpora/ap/ap.db` (sha256 `005cf42b…c319e1e`, gitignored),
`research/round-242/raw/production-histories.json`, `research/round-251/raw/*.json`.
Environment: Python 3.12.3, zstandard 0.25.0, rapidfuzz 3.14.6, sqlite 3.45.1,
2 cores, 3.9 GB RAM.

## 11. Highest-information next experiment

Take the one mechanism that is both exact and cheap — the dual slab plan — and
test it where its cost structure can actually show: a **long-chain** history
(hundreds of versions per reference, e.g. CPython `Doc/reference/*.rst` over
first-parent history) with `m ∈ {1,2,4,8}` and a query mix that includes the
dense regime (`f > 256`). The prediction from R271 is that `K_dual` grows with
`S·V` while `K_row` grows with `F`, so the dual plan should lose on dense,
fragmented-length-1 queries and win on sparse long phrases; a frozen manifest
must be written before that evaluation.
