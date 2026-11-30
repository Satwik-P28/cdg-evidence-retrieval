# Negative results update (N51–N56)

Appended to `research/NEGATIVE_RESULTS.md` as N51–N56. Each entry records what was believed,
what was measured, and the identified failure mode.

## N51 — exact-content anchor dedup reduces projection storage

**Hypothesis.** Two documents with identical content share one anchor posting list, so
projection storage falls on collections with duplicate documents.

**Result.** Falsified on every corpus available: AP has 0 duplicate anchor contents among 120
anchors, Flask docs 0 among 40. AP's *revision* contents are 55% duplicated, but the anchor
of each document is its revision 0, and those are all distinct.

**Failure mode.** Dedup only pays when duplicate *documents* exist. The measured corpora have
none. This is an inapplicability result, not a refutation: encyclopedic or boilerplate-heavy
collections may differ, and the interaction with projection (shared anchor + shared map) is
still untested.

## N52 — per-term isolation is free

**Hypothesis.** One independently decodable frame per term gives maximal isolation at
negligible cost, because compression framing is ~13 B.

**Result.** Falsified. 10,422 frames cost 370,775 B for 299,243 B of payload on AP (the
anchor component is 24% larger than the doc-major layout's 168,482 B compressed): the frames
cost more than zstd returns on lists this small. The complete archive at `k = 1` is
2,392,064 B, i.e. 10.84% below the control instead of ~20%.

**Failure mode.** Small frames are below zstd's useful window; per-frame overhead dominates
when the mean list is 30–50 B.

## N53 — cross-domain transfer can be shown in this environment

**Hypothesis.** R242 could acquire four pinned public revision corpora and validate transfer.

**Result.** Blocked, not falsified: no network dataset access, and the two available corpora
are both previously examined. No prospective (tier 4) evidence was produced.

**Failure mode.** Environment, not science. The recipe is committed
(`REPRODUCTION_PACKAGE/run.sh`) and runs in ~30 s per corpus of this size.

## N54 — a native codec comparison is possible offline

**Hypothesis.** R241 could compare against FastPFor / Stream VByte / PISA / CRoaring.

**Result.** Blocked, not falsified: none is vendored, none can be built offline here. Every
byte and latency number in this sprint is pure-Python delta-varint + zstd, identically for all
arms.

**Failure mode.** Environment. Consequence: byte results are a *lower bound* on what a
codec-aware implementation would achieve, and the latency comparison favours the control
slightly (it decodes tuples of stored ints, while the projection decodes varints *and*
projects).

## N55 — the projection matches the compact control's tail latency at ≥20% fewer bytes

**Hypothesis.** H1's ambitious target: ≥20% complete-archive saving with P95 within 20% of
the corrected compact positional control at equal cache.

**Result.** Falsified on AP. The 20% storage point (`SL64`, exactly −20.00%) is 2.43× the
control's P95 (4,964 vs 2,041 µs); the best latency point (`SL16`, −19.08%) is 1.79×
(3,646 vs 2,041 µs).

**Failure mode.** The projection computes at query time what the control stored in advance.
Per-occurrence projection work scales with `a + e`, and no storage-side change removes it;
only batching across terms (R236 §4) can.

## N56 — term slicing removes the projection's latency penalty entirely

**Hypothesis.** R224's profile blamed document-wide checkpoint decoding (21.85 s of 24.10 s);
removing it should bring the projection to the control's latency.

**Result.** Falsified. It removes most of the *activation* cost (169 kB → 10.5 kB per term,
zero-cache median 124,968 → 6,562 µs) and about a fifth of the 4 MiB latency penalty
(4,799 → 3,646 µs P95), but the residual is per-occurrence projection work: 2.27× median at
`SL16`, concentrated in multi-term phrases (6.18× for `long_phrase`).

**Failure mode.** The profile measured where the *decoding* went, not what the query needs.
Fixing the dominant cost exposed the next one, which is structural to the design (store 19%
less, compute the rest).

## Also recorded (positive, but with a caveat that keeps it from being a claim)

## P1 — a real efficiency bug in the reader at zero cache

The first term-sliced implementation decoded the anchor block once per *document* rather than
once per *term call*, so at zero cache `SL16` activated 1.17 MB per term (worse than the
doc-major layout). Memoising the block per call took the zero-cache median from 51,857 µs to
4,650 µs (`SL1`) and from ~85,000 µs to 6,562 µs (`SL16`).

**Lesson for the claim ledger.** A layout's activation contract is a property of the *reader*
as much as of the format; a per-term bound can be violated by an implementation detail, which
is precisely why the contract must be measured per term and not asserted per format.
