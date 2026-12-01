# Errata to the active CDG research record (R290)

Parent: `281acace6aa3e4af1323d29521a7b62a3fa6c5dc`. This file corrects statements
that the R290 campaign either refuted or found to be stated imprecisely. Historical
reports are not rewritten; where a report conflicts with an entry here, this file
takes precedence for the active record. Every entry names its pin: a test in
`experiments/round-290/test_round290.py` (70 checks, 0 failures) or a document/format
change.

Entry numbers E5 and E11 are new in this campaign. The rest carry forward the
consolidation audit and are restated here with their pin, because the audit was
prose without executable checks.

## E1 — The containment predicate was missing its lower bound

R269 `PROOFS.md` Lemma 1 stated containment as `p + m <= a + l`. That admits `p < a`.
The correct predicate for "copy `(a, b, l)` contains an `m`-length match starting at
reference position `p`" is

    a <= p  and  p + m <= a + l,   equivalently  a <= p <= a + l - m.

The counting formula already summed over both bounds, so the formula was right and
the prose was wrong.

**Pin:** `test_containment_hypothesis` asserts the lower bound is necessary with an
explicit `p < a` witness.

## E2 — The prose counterexample needed a five-token destination, and S was mis-defined

The written counterexample used `B = "aaaa"`, but copy `(0, 3, 2)` needs length 5.
The valid instance is `B = "aaaaa"` with one literal token between the copies. The
executable T3b already used five tokens, so this was a documentation defect.

The related correction: `S` counts the segments of the **actual** copy/literal
partition, including maximal literal gaps. Adjacent distinct copies must not be
coalesced, because coalescing destroys the secondary-occurrence contract. For an
empty document use `max(0, S - 1)`.

**Pin:** `test_boundary_counterexample` builds the five-token instance and asserts
both the count and the segment number.

## E3 — Reference domain and the scope of the temporal bounds

Three separate corrections:

1. The reference coordinate domain is `[0, N]`, not the destination length `n`.
   Slabs live in reference coordinates.
2. Temporal differences are bounded by **copy multiplicity**, not by the number of
   distinct vectors. One unique vector can carry an arbitrarily large count, so no
   bound in `|distinct vectors|` follows.
3. Theorem 9 bounds one target of depth `<= k` by one base plus `k` correction
   records, assuming an acyclic parent chain rooted in a base. It says nothing about
   the total number of bases across all versions.

**Pin:** `test_reference_domain` and the strict container checks in
`test_sparse_roundtrip_and_rejections` (`slabs[0] == 0`, `slabs[-1] == n`,
`ids < U`, `U == 0` iff exactly one breakpoint), plus `test_empty_reference` for the
`n == 0`, `slabs == [0]` case.

## E4 — `ckpt-k1` is depth-zero, not one-hop

R268 `ckpt-k1` denotes independently compressed depth-zero snapshots. It is not a
one-hop delta chain. Reporting it as one-hop overstates what the checkpoint
experiment measured.

**Pin:** `test_depth_zero_vs_one_hop` constructs both shapes and shows they differ.

## E5 — The R270 "sparse" kernel was dense (new)

`experiments/round-268/algebra.py` stores, for every vector, a **dense** list of `V`
entries, counts `len(d)` — including zeros — as visited work, and the plan format
encodes dense zigzag entries. Two consequences:

- The R270 plan was never sparse, and reported "structural nonzeros" must not be
  read as measured operations.
- Work counters were inflated by `V - nnz` per visited vector.

R290 implements a true sparse kernel (`nz_pos`, `nz_val` per vector id, weights
aggregated per vector id before accumulation) and counts the work the interpreter
actually performs: `nz_visited`, `mul_add`, `dict_ops`, `bytes_read`. Equality with
the dense kernel is verified rather than assumed.

Measured: identical counts in 400 randomized cases and in all 24 real
(history, m) cells; the sparse kernel does strictly less `mul_add`
(CPython `datamodel`, m=1: 1083 → 26 per query; m=8: 49 → 2.9).

Also corrected: the `K_dual` ordering. For m=1, `K_dual < K_delta < K_row`; for
m=2 and m=4, `K_delta < K_dual < K_row`. The earlier text implied one fixed order.

**Pin:** `test_sparse_equals_dense`, `test_sparse_roundtrip_and_rejections`.

## E6 — Distinct vector ids must be grouped before accumulation

Visiting slabs in order and accumulating per slab re-reads a vector once per
occupied slab, which changes both the work count and, if the weight is applied
per slab visit rather than per vector, invites double counting. Weights are
aggregated per vector id first (`aggregate_weights`), then applied once per vector.

**Pin:** `test_sparse_equals_dense` covers repeated vector ids across slabs and
asserts the sparse kernel visits each distinct vector exactly once
(`unique_vectors == len(weights)`).

## E7 — `K_dual` was compared in the wrong units

R271's uniform `K_dual = 8` and fragmented `K_dual = 16` are **not smaller in
absolute terms**; they are smaller relative to the row cost in the same regime.
Equal `F` and `K_row` with different `K_dual` shows that these two measures do not
determine each other, not that `K_dual` is independent of every storage complexity
measure.

No document change beyond this statement; the R271 tables stand as measured.

## E8 — Decoder acceptance is not authentication

No zstd content checksum was present in the inspected frames (954/954), and
26–49% of single-byte mutations decode as valid frames for different bytes. A
trusted source digest detects content-changing mutations; it does not detect inert
compressed-frame rewrites. The R242 CI fixture remains unavailable, so C11
("the 196/200 result comes from inert mutations") stays **speculative**.

## E9 — R254 attribution

The shared persisted map elimination is 25,045 B, i.e. 1.64% relative to the
1,531,470 B shared-compute arm — not 1.4% of the archive. The remaining 232,651 B
gap between independent and shared-compute is a source-codec effect and must not be
attributed to sharing.

## E10 — Frontier classification

On the reported axes, `transport`, `gap-comp`, `fts5-history` and `r173` are all
nondominated; `signed` is dominated; `gap-dict` and `gap-dedup` have no matched
timing and therefore **cannot be classified on both axes**. R254 shared-persist is a
storage-only result with no matched latency. No arm may be called dominated without
a timing.

## E11 — `overlap_bad` is a co-occurrence counter, not a double-count detector (new)

The R290 raw records carry a field `overlap_bad` (printed as `overlap=`) that counts
versions where the primary and secondary parts are **both nonzero** for the same
query. That configuration is legal and expected: a version whose document holds one
literal and one copied occurrence of `q` must report `prim = 1, sec = 1`, summing to
the exact destination count of 2. The counter is therefore `both_nonzero_versions`
in substance; the archived key is left unchanged so the stored JSON stays consistent
across runs, and `research/round-290/raw/r290-tz-64-log-extract.json` records the
accurate name.

The first version of `test_primary_secondary_composition` asserted the same false
invariant (`prim and sec[k]` can never both hold). It passed only because the toy
history contains no such co-occurrence. It has been replaced by the occurrence-level
partition — a start is primary iff its capacity `c(s) < m` — and a dedicated
co-occurrence case now pins that both parts can be nonzero and still sum exactly.

**Exactness criteria, stated once:** `compositions_wrong == 0` on every arm and cell,
plus the occurrence-level partition assertion. `overlap_bad > 0` is not a failure.

**Pin:** `test_primary_secondary_composition`, `test_version_level_cooccurrence`.

## E12 — The R290 pilot in the consolidation audit is not imported evidence

The audit's R290 section reports a synthetic configuration (4 excerpts, 16 groups,
L=8) and the sentence "23.6% smaller but 3.73× slower". That is one constructed
configuration, not a result about real chronology, and the six supplied ZIP
packages were never present in this workspace, so nothing in it was imported or
reproduced here. It is superseded by `REPORT.md`, which measures real Git histories
with frozen manifests. Do not cite the pilot numbers as campaign evidence.

## Not claimed

No novelty, production-readiness, end-to-end retrieval dominance, ranking quality,
cold-I/O behaviour, or formally verified proof is claimed. See `REPORT.md`
§ "What this does not establish".
