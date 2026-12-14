# CDG-PRUNE-001 — bounded negative result

Status: **gate stopped the task.** No candidate algorithm was implemented, no
protocol was frozen, no measured run was started. This record is **LOCAL**
(written in this task). An independent review of the previous head is
`research/cdg-prune-001/REVIEW-rv178.md` at commit `1223a03`, draft PR #180. It
reports a prior-art check and a
deterministic enumeration, not a performance measurement.

Base: `c02eef1` (`main`), branch `research/cdg-prune-001`.
Gate: `PRIOR-ART.md`, committed at `681b810` before this check existed.

## 1. What happened

The assignment asked for an exact, generation-aware pruning algorithm: a query
must never scan every active frame, and the answers must stay identical to the
full scan on every reachable state. Step 1 is a prior-art gate, and the
assignment says to stop if a known method already gives the guarantee.

The gate found that the content-aware mechanism is published prior art: term
postings filtered by version validity read only the candidates that can match.
The repository already contains the interval form of it for its
historical-ranking prototype (`experiments/round-120/active_rank.py`), and the
active-set contract in `research/paper/formal-contract.md` §3 supplies this
engine's count form. The gate does not claim that a cited work gives this
engine's per-revision answer contract (`PRIOR-ART.md` §2, §3.1). It also found
that the narrower reading — prune by generation metadata alone — is impossible.

So the task stopped at step 1. §2 gives the formal rule and its invariant, §3
gives the exactness evidence, and §4 states that there is no protocol and no
timing.

The gate was committed at `681b810` before this check existed. Theorem 1 was
then tightened: its rule may not read the store vocabulary, because the
vocabulary permits one exact prune (a token that occurs in no revision at all).
The check holds the vocabulary equal inside every metadata class, so that prune
cannot explain its result, and the tightening does not change any number below.

**Correction to the commit message.** The message of `b1bf7ea` says "forty
metadata classes with different content answers". That number is wrong. The
checked count is **148**, the script and the committed JSON report 148, and this
record states 148. The message was not amended, because the assignment forbids
rewriting history; this paragraph is the correction.

## 2. The formal rule and the invariant

### Definitions

For a committed revision `r`:

* `gen(r)` is the generation that committed `r` (`cdg/engine.py`, the record
  field written in `commit_generation`);
* `seq(r)` is the global commit sequence number, assigned at `add_revision` or
  `add_deletion`;
* `deleted(r)` is true for a tombstone, which has no frame.

For a document `d`, let `r_1 < r_2 < ... < r_k` be its committed revisions
ordered by `seq`, and let `succ(r_i) = r_{i+1}` for `i < k`, and `succ(r_k) =
none`. Define the generation range of `r_i`:

```
I(r_i) = [ gen(r_i), gen(succ(r_i)) )        gen(none) = infinity
```

`I(r_i)` is half-open. A revision holds a document's live slot for exactly the
generations from its own commit up to the generation that supersedes it. A
tombstone has a range too; it closes the previous revision's range and then
holds no frame.

### The active-scope rule

For a store `S` and a committed generation `g`:

```
A(S, g) = { r : gen(r) <= g < gen(succ(r)) and not deleted(r) }
```

Keep `r` for a query at `g` if and only if `g` is in `I(r)` and `r` is not a
tombstone. Then count over `A(S, g)`.

### The invariants

* **Invariant I1 (active).** `A(S, g)` equals the live revisions of generation
  `g`'s active map. The commit code sets `active[d]` to the newest revision of
  `d` by `seq`, and it also validates that map on load. The newest revision is
  the only revision of `d` with no successor at or before `g`, so its range
  contains `g`; every older revision ends at its successor's generation. A
  tombstone can be newest, in which case it has no frame and `A` is empty for
  that document. This is the invariant that makes a skip safe: a revision is
  skipped only when a later revision of the same document has replaced it.
* **Invariant I2 (all history).** `H(S, g) = { r : gen(r) <= g and not
  deleted(r) }`. This is a half-line, not a bounded range. The bounded rule is
  wrong here, because a retired revision is still part of history.
* **Invariant I3 (revision range).** `R(S, a, b) = { r : a <= seq(r) < b, gen(r)
  <= current, not deleted(r) }`. This scope selects by sequence number and has
  no generation predicate beyond visibility.

### Cost model, and the reason there is nothing to beat

The rule's candidate set on the active scope is a function of `S` and `g` only.
It does not read the query. Therefore the number of frames touched per active
query is:

```
frames_touched(S, g, q) = |A(S, g)| = |active(g)|
```

This is exactly the full scan's count. The rule saves **zero** frame reads that
the scan performs: it does skip retired frames, but the scan never reads them.
It does not even save the tombstone filter: `_select` already drops the tombstone
(`cdg/engine.py:1396`).

The rule's maintenance cost is one interval-end update per superseded revision,
so `O(1)` work per revision and `O(|delta|)` per commit. Storage is one
generation id per revision, which the manifest already stores. The enumeration
records 2,880 such updates over the 1,600 states, at most 2 in one state.

This is the formal statement of the failure: the generation rule is exact and
cheap, and it prunes nothing on the scope where the full scan is expensive.

## 3. Exactness evidence, and what makes it exhaustive

### The declared finite space

`gate_check.py` enumerates every combination of these choices:

| choice | values |
| --- | --- |
| documents | `d0`, `d1` |
| source per revision | `a`, `b`, `ab`, `ba` |
| revisions per document | one revision at generation 1; two revisions both at generation 1; two revisions split over generations 1 and 2; one revision at generation 1 and a deletion at generation 2 |
| queries | `a`, `b`, `ab`, `ba` |

The plans are the cartesian product of 40 plans for each document, so **1,600
states** are declared and **1,600 were built with the real `Engine`**. They
produce **2,800 generations** and **11,200 (state, generation, query) cells**.
These are the generations the plans create, 1 and 2. The engine's initial
generation 0 is not enumerated; it has an empty active set and no frame, so it
cannot hide a skipped frame. If it were counted, the totals would be 4,400
generations and 17,600 cells. Sixteen enumerated generation cells have an empty
active set.

Every state was built through `add_revision` / `add_deletion` and
`commit_generation`. No state is a hand-written manifest, no seed is used, and
nothing is sampled. That is what makes the check exhaustive over the space it
declares: it is the full product of the listed choices.

It is not exhaustive over all stores. It has two documents, at most two
revisions per document, four source strings and two-token phrases. The general
claim is **Theorem 1** in `PRIOR-ART.md` §5, and the enumeration is the
checkable witness for it.

### Check A — the interval rule equals the active scan

* 2,800 generation comparisons: **0** set mismatches between `A(S, g)` and
  `engine._select(Scope.active(g), g)`.
* 11,200 answer comparisons: **0** mismatches between the public
  `count_phrase(phrase, Scope.active(g))` entries and the entries recomputed
  from `A(S, g)`.
* Frames pruned: **0**. The rule never skipped a frame that the full scan read.

### Check B — the same rule is not the history rule

* The bounded interval rule differs from `engine._select(Scope.all_history(g),
  g)` in **2,224 of 2,800** generation cells. It undercounts history whenever a
  document has more than one revision.
* The half-line rule `H(S, g)` matches the history scan in **0 of 2,800**
  mismatches, so the scope-dependent rule is the exact one.

A single generation rule cannot serve both scopes. The direction did not say
this, and it matters: "prune by generation" silently assumes that a retired
revision is dead for every query.

### Check C — generation metadata cannot decide a skip

Group the 1,600 states by commit metadata: document and revision ids, `seq`,
`gen`, deletion flags, and each generation's `max_seq` and active map — and also
the store vocabulary. The group does not include frame or source bytes. It is a
stronger group than Theorem 1 needs, because it includes the vocabulary: a rule
that also read the vocabulary would still see the same input inside a class.

The script stores one full answer map for each member — every `(generation,
query)` cell of that state — in a list per class. It then compares **every
member against every other member of the same class**, cell by cell, and marks
the class as separating when two members hold different per-revision answers for
the same cell. It never compares two queries of one member; an earlier version
of the script did, and the review rv178 (blocker B1) caught it. The current
version compares 14,592 member pairs.

* **212** metadata+vocabulary classes.
* **148** classes hold two or more states; **14,592** member pairs compared.
* **148** classes separate; **0** classes have identical answers in every pair.

The witness is built by the script with the real engine:

| state | `d0` source | `d1` source | metadata sha256 | answer for `a` |
| --- | --- | --- | --- | --- |
| `a-in-d0` | `a` | `b` | `46881fcb…` | `[(d0, r0, 1)]` |
| `a-in-d1` | `b` | `a` | `46881fcb…` | `[(d1, r0, 1)]` |

The two metadata digests are equal and the answers are different. Any rule that
reads only metadata makes the same skip decision in both states. If it skips
`d0`, it is wrong on the first state; if it skips `d1`, it is wrong on the
second. To be exact it must keep both, so it prunes nothing.

**What this comparison establishes.** Inside the declared space, no two states
with the same commit metadata and the same vocabulary have the same answer map.
Every multi-state class in that partition contains a pair of members that
disagree on a per-revision answer, so the counterexample is not a corner case.
A rule that reads only metadata — even with the vocabulary — receives one input
for both members and cannot choose a different candidate set for each.

**What it cannot establish.** The enumeration cannot prove the general claim. It
is a finite space: two documents, at most two revisions each, four one-token
sources, four queries. It partitions by metadata *and* vocabulary, which is
finer than Theorem 1's metadata-only classes: a metadata-only class can split
into vocabulary sub-classes that each hold one state, and those coarser classes
are not enumerated. It also says nothing about stores outside the space. The
general claim is **Theorem 1** in `PRIOR-ART.md` §5, whose proof covers every
live revision. The 148 is a checkable count; it is not the proof, and no sentence
in this record rests the impossibility on it.

## 4. Protocol and measurement

There is **no protocol** and **no measured run**. The gate failed at step 1, and
the assignment says to stop there. There is therefore no protocol sha256 and no
protocol commit, and no timing, spend or benchmark number is claimed.

`gate_check.py` is a deterministic enumeration. It records counts, not time, and
it calls no paid service. The committed `results/gate-check.json` carries
`"measured": false` and `"timing": null`, and the record claims no timing.

One run in this workspace took about 24 s (`time python3
research/cdg-prune-001/gate_check.py`, exit 0). That is a single observation of
the author's machine. It is not a measurement, not a protocol result and not a
benchmark, and it supports no comparison with any other system.

## 5. What lost, and what did not

* **The direction lost.** The generation-only rule is exact and prunes zero
  frames that the scan reads. It is also wrong for `all_history`. No variant of
  it can meet the stated guarantee, by Theorem 1.
* **The content-aware variant is prior art.** A versioned inverted index with
  validity filtering gives the guarantee, and the repository already has the
  interval form of it for historical ranking. Building it would be the worse
  reimplementation the assignment forbids.
* **A vocabulary test is not a substitute.** If the query token occurs in no
  revision at all, the store vocabulary answers 0 without a read. That is
  content-derived, not generation-aware, and it does not help a token that
  occurs only in retired frames. It is the one exact metadata-level prune, and
  it is already the engine's existing behaviour (a token id of `-1` short-cuts
  the loop).
* **No performance was lost**, because none was attempted. The existing
  constraint is storage: the external positional store is 59.36% / 68.73%
  larger than native FTS5 on QASPER / SciFact (R112), and the packed temporal
  index is 14.95% larger with no phrase support (R121). That constraint is
  already recorded in `docs/consolidation/research-index.md` §3 and is not new.
* **No product code changed.** Nothing under `cdg/` was edited.

## 6. Reproduce

```bash
python3 research/cdg-prune-001/gate_check.py
```

It writes `results/gate-check.json` and exits 0 only when all five conclusions
hold. Hashes at this revision:

| file | sha256 |
| --- | --- |
| `PRIOR-ART.md` | `45d82fddb65a1d1ceea72822571a8ca7505a1ed5527621c2dcd562d1833adb5a` |
| `gate_check.py` | `51f0b4f6f71ab789b42e4020bdc7993313cf561a45e54cf6125cdc89631a35ae` |
| `results/gate-check.json` | `0c84e5feff066350099dc6418c1a2fca2c4b33cc2d389fffb605a06fbf11330f` |

Machine: Linux `264wwljp70`, kernel `7.0.0-38-generic`, x86_64, CPython 3.12.3.

## 7. Disposition

**Bounded negative.** CDG-PRUNE-001 does not produce a pruning algorithm. It
produces a proof that the generation-only version cannot exist, a count that the
interval rule prunes nothing the scan reads, and a reference list that places the
content-aware mechanism in published prior art. The record stays as a negative
result. It is a draft and is not accepted or merged.

An independent review of the previous head is
`research/cdg-prune-001/REVIEW-rv178.md` at commit `1223a03`, in draft PR #180:
ACCEPT WITH CHANGES. This revision answers its three
blockers — the member-wise check, the corrected Berenson DOI and the narrowed
prior-art claim — without changing the conclusion.
