# R240 independent reference implementation

Raw evidence: `raw/reference-compare.json`, `raw/production-fixture.json`,
`raw/reference-fixture.json`, `fixtures/fixture.json`. Code:
`experiments/round-240/reference/{gen_fixture.py,production_run.py,reference.mjs,compare.py}`.

## 1. What "independent" means here

The reference is a **Node.js** program (`reference.mjs`, `node:sqlite` on SQLite 3.53.4)
written from the documented contract: `research/paper/formal-contract.md`, the receipt
definition in the manuscript §3.4, and the frozen SQL schema. The production side is
**CPython 3.12 + SQLite 3.45.1 + the in-tree `cdgfts` extension**. Different language,
different SQLite build, different FTS implementation path, and no production module is
imported on the reference side.

Not independent, and therefore disclosed:

| shared item | nature |
|---|---|
| SQLite FTS5 | the query semantics are the platform's, not reimplemented |
| the fixture | generated externally by `gen_fixture.py` (seed 240), consumed by both |
| the canonicalisation rule | both sides serialise the documented field order; the reference implements it from the specification text, not by importing `budget_archive.canonical` |
| BM25 constants | k1 = 1.2, b = 0.75, discountOverlaps off — from the contract |

The reference does **not** import CDG's ranking code, statistics ledger, content
quotient, reconstruction code, delta policy, receipt verifier or query planner. It
re-derives active-document selection, document frequencies, ranking, source digests,
receipt serialisation and budget accounting from scratch.

## 2. Fixture

`gen_fixture.py` builds a synthetic history with the hard cases the protocol asks for:
empty and 1-byte documents, a 60:1 size swing between parent and target, Unicode
normalisation variants (NFC/NFD), a revert, a 400 KiB repetitive block, incompressible
random bytes, repeated identical content across two paths, and a document deleted then
re-added. `fixture_sha256 = 3f3b260a750995bca68ca3a3bc2a4d4e43b3efec986811a13fbcf449a802c939`,
independently regenerated to the same digest in the Phase 8 fresh environment.

## 3. Predicates

Every comparison must pass all of P1–P13; a single failure fails the comparison.

| id | predicate | passed / compared |
|---|---|---|
| P1 | both systems reject exactly the same unsupported queries | 1 / 1 |
| P2 | identical active-document count at every cutoff | 44 / 44 |
| P3 | identical active token total at every cutoff | 44 / 44 |
| P4 | identical per-phrase document frequency, in query order | 44 / 44 |
| P5 | identical ordered generation sequence of the top-10 hits | 44 / 44 |
| P6 | identical article and ordinal at every ranked position, ties included | 44 / 44 |
| P7 | every production score satisfies the documented sign convention | 44 / 44 |
| P8 | every reference score satisfies the same convention | 44 / 44 |
| P9 | \|production − reference\| ≤ 1e-9 relative for every hit | 44 / 44 |
| P10 | equal scores ordered by increasing generation in both systems | 44 / 44 |
| P11 | stored source digest equals the fixture digest in both systems | 1 / 1 |
| P12 | receipt body is canonically self-consistent in both systems | 44 / 44 |
| P13 | nonfinite, missing, extra or duplicated hits rejected outright | 44 / 44 |

Verdict: `PASS`, `failure_count = 0`, 44 query×cutoff comparisons, seed 240. The two
systems carry different correlation identifiers (`PROD-3f3b260a7509`,
`REF-3f3b260a7509`) so a receipt cannot be silently cross-attributed.

## 4. One specification gap, reported as a gap

The receipt's `prefix_sha256` field differs in **44 of 44** comparisons
(`prefix_equal = 0`). The reference cannot reproduce it: the published specification
describes the field's purpose but not the chain construction (what is concatenated,
in which order, with which domain separator). This is recorded as a **documentation
defect in the contract**, not as a reference failure and not as a production bug —
there is no way to decide which side is "right" without the missing rule. It is also
evidence that the field is not currently verifiable by an outside implementer, which
undermines its use as a cross-implementation commitment. Recommended fix: specify the
chain exactly (or drop the claim that the field is independently checkable).

## 5. What a passing result does *not* establish

* It does not show the production code is correct; it shows that two independent
  implementations of the same written contract agree on this fixture.
* It does not cover the delta policy (the fixture is archived with snapshots only), the
  budget arithmetic at other (α, β), the deletion path (unsupported), or concurrent
  writers.
* It does not establish that the contract is complete: §4 is a counterexample.
* Agreement on 44 comparisons over one fixture is not a statistical sample. Where the
  systems disagree the report says so; where they agree, the agreement is evidence about
  this fixture.
