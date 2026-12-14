# CDG-PRUNE-001 — bounded negative result

Status: **gate stopped the task.** No candidate algorithm was implemented, no
protocol was frozen, no measured run was started. This record is **LOCAL**
(written in this task, not reviewed). It reports a prior-art check and a
deterministic enumeration, not a performance measurement.

Base: `c02eef1` (`main`), branch `research/cdg-prune-001`.
Gate: `PRIOR-ART.md`, committed at `681b810` before this check existed.

## 1. What happened

The assignment asked for an exact, generation-aware pruning algorithm: a query
must never scan every active frame, and the answers must stay identical to the
full scan on every reachable state. Step 1 is a prior-art gate, and the
assignment says to stop if a known method already gives the guarantee.

The gate found that it does. A versioned inverted index with validity filtering
gives exact answers and reads only matching candidates, and the repository
already contains the generation-interval predicate for its historical-ranking
prototype (`experiments/round-120/active_rank.py`). It also found that the
narrower reading — prune by generation metadata alone — is impossible.

So the task stopped at step 1. §2 gives the formal rule and its invariant, §3
gives the exactness evidence, and §4 states that there is no protocol and no
timing.

The gate was committed at `681b810` before this check existed. Theorem 1 was
then tightened: its rule may not read the store vocabulary, because the
vocabulary permits one exact prune (a token that occurs in no revision at all).
The check holds the vocabulary equal inside every metadata class, so that prune
cannot explain its result, and the tightening does not change any number below.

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

This is exactly the full scan's count. The rule saves **zero** frame reads. It
does not even save the tombstone filter: `_select` already drops the tombstone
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
produce **2,800 committed generations** and **11,200 (state, generation, query)
cells**. Sixteen generation cells have an empty active set.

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

* **212** metadata classes.
* **148** classes hold two or more states.
* **148 of 148** of those classes contain a query whose per-revision answer
  differs between two members.

The witness is built by the script with the real engine:

| state | `d0` source | `d1` source | metadata sha256 | answer for `a` |
| --- | --- | --- | --- | --- |
| `a-in-d0` | `a` | `b` | `46881fcb…` | `[(d0, r0, 1)]` |
| `a-in-d1` | `b` | `a` | `46881fcb…` | `[(d1, r0, 1)]` |

The two metadata digests are equal and the answers are different. Any rule that
reads only metadata makes the same skip decision in both states. If it skips
`d0`, it is wrong on the first state; if it skips `d1`, it is wrong on the
second. To be exact it must keep both, so it prunes nothing. The check therefore
confirms the theorem's witness and shows that the counterexample is not a
corner case: it occurs in every metadata class with more than one state.

## 4. Protocol and measurement

There is **no protocol** and **no measured run**. The gate failed at step 1, and
the assignment says to stop there. There is therefore no protocol sha256 and no
protocol commit, and no timing, spend or benchmark number is claimed.

`gate_check.py` is a deterministic enumeration. It records counts, not time, and
it calls no paid service. Its wall time here (about 24 s on the workspace) is
incidental and is not reported as a measurement.

## 5. What lost, and what did not

* **The direction lost.** The generation-only rule is exact and prunes zero
  frames. It is also wrong for `all_history`. No variant of it can meet the
  stated guarantee, by Theorem 1.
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
| `PRIOR-ART.md` | `b463eecced80105321a9b25e43ebdf740ac2785c95f0364b256b9eda1e9e4faf` |
| `gate_check.py` | `6156d3620c32f5f17ffe3820e84e933970c20a3238c082ad1ad41ca68fefd888` |
| `results/gate-check.json` | `9a89324f35909b7a5c1a23739723ecc2d71fd71ea55b732e3bc5612454263b93` |

Machine: Linux `264wwljp70`, kernel `7.0.0-38-generic`, x86_64, CPython 3.12.3.

## 7. Disposition

**Bounded negative.** CDG-PRUNE-001 does not produce a pruning algorithm. It
produces a proof that the generation-only version cannot exist, a count that the
interval rule prunes nothing, and a reference list that closes the content-aware
version. The record stays as a negative result. It is a draft and is not
reviewed, accepted or merged.
