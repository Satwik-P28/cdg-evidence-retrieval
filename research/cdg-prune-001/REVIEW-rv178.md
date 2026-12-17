# Independent review rv178 — CDG-PRUNE-001

Review of PR #178, branch `research/cdg-prune-001`, head
`b1bf7ea9b81a03262fded3928e2b47f3f1f94152`, base `main` at
`c02eef12ab8f907506e6d8387a5f334269ef7e4f`.

Status of this review: independent and read-only. I did not edit the
author's files. I did not run a new experiment, a measurement or an
implementation, and I spent nothing. I replayed the author's deterministic
enumeration in a scratch copy and wrote one scratch verifier for the
metadata-class count; neither scratch file is part of this PR. No product
code changed.

## 1. The head, read back through the API

The GitHub API returned the following on 2026-12-14. I then checked the same
objects out locally and confirmed the SHA-256 values.

| item | value |
| --- | --- |
| head SHA | `b1bf7ea9b81a03262fded3928e2b47f3f1f94152` |
| head branch | `research/cdg-prune-001` |
| base SHA | `c02eef12ab8f907506e6d8387a5f334269ef7e4f` |
| base branch | `main` |
| commit count | **2** |
| gate commit | `681b8108c15e403809ed9d7b34ae486fd391423c` |
| check commit | `b1bf7ea9b81a03262fded3928e2b47f3f1f94152` |
| changed files | **4** added, 0 modified, 0 deleted |
| additions / deletions | **+1118 / −0** |
| PR state | open, **draft** |

The API's compare endpoint says the branch is `ahead` by 2 commits and
`behind` by 0. The gate commit is the parent of the head, so it predates the
check commit.

### File list and hashes

| file | git blob SHA-1 | content SHA-256 |
| --- | --- | --- |
| `research/cdg-prune-001/REPORT.md` | `1b7aa60777668b25ff6eedb794092a048f2cc1b9` | `bae6dc69bbf8396c82dc2cdbf292a6d8b3de76dfc56eeb76d050d9171b0b1232` |
| `research/cdg-prune-001/PRIOR-ART.md` | `e89f9836436f5702e1984d091a2888820103e8b0` | `b463eecced80105321a9b25e43ebdf740ac2785c95f0364b256b9eda1e9e4faf` |
| `research/cdg-prune-001/gate_check.py` | `9aef305ecd87ba67dca5868f913f4edb806f4d0f` | `6156d3620c32f5f17ffe3820e84e933970c20a3238c082ad1ad41ca68fefd888` |
| `research/cdg-prune-001/results/gate-check.json` | `cb09c11e46a72282ce2a1b380dd94993ab857038` | `9a89324f35909b7a5c1a23739723ecc2d71fd71ea55b732e3bc5612454263b93` |

The hash table in `REPORT.md` §6 lists the last three hashes. All three match
the content above. The report does not list its own hash, which is expected.

## 2. What I checked, and how

* I read the four files at the head through the API and locally.
* I replayed `python3 research/cdg-prune-001/gate_check.py` in a scratch copy
  with the repository on `PYTHONPATH`. It exited 0 and wrote a JSON object
  equal to the committed `results/gate-check.json`, including the machine
  fields and all counts. This is a replay of the author's check, not a new
  experiment.
* I wrote a scratch verifier (not committed) that rebuilds the same 1,600
  states with the author's helpers, stores the full answer map of every
  member of a class, and compares members pairwise. It returned 212 classes,
  148 classes with two or more states, 148 separating and 0 non-separating.
* I checked every DOI with the Crossref API, and the five non-DOI URLs with
  HTTP status checks. I read the Zhang and Suel PDF, the Berberich VLDB 2007
  demo, and the Berberich SIGIR abstract. I checked the Elmasri, Fraser and
  Yannakakis records against DBLP or the Cambridge repository.
* I did not run a new state space, a benchmark, a timing run or any product
  code. I did not change the author's files.

## 3. Findings

### BLOCKER B1 — Check C does not compare class members

`gate_check.py:291` writes each state's answers into one map per class:

```python
class_answers[signature][(generation, phrase)] = public
```

A later state in the same class overwrites an earlier state's answer for the
same `(generation, phrase)` key. The class then has one surviving map. At
`:308-311` the script compares entries of that single map to each other:

```python
answers = class_answers[signature]
keys = sorted(answers)
if any(answers[key] != answers[first] for key in keys for first in keys):
    separating.append(signature)
```

That is a within-state query comparison, not a between-member comparison. A
class whose members agree would still be marked separating whenever two
queries in the last member return different answers. The committed
"148 of 148" is therefore not produced by the test that the report describes.

I recomputed the test correctly on the same 1,600 states: 212 classes, 148
with two or more states, **148 separating, 0 non-separating**. The number 148
is true. The script must still be fixed: store a list of per-member answer
maps and compare every pair of members. This is a blocker for the evidence
artifact, not for Theorem 1. The witness in §3 still holds.

### BLOCKER B2 — The Berenson reference has the wrong DOI

`PRIOR-ART.md:110` and reference 8 at `:336` give
`doi:10.1145/223784.223855`. Crossref resolves that DOI to Brin, Davis and
García-Molina, "Copy detection mechanisms for digital documents", SIGMOD
1995. It is not Berenson et al.

The correct DOI for "A critique of ANSI SQL isolation levels" is
`10.1145/223784.223785` (SIGMOD '95, pages 1–10). The SIGMOD Record version
is `10.1145/568271.223785`. The author list and title in the record are
correct; only the DOI is wrong. The reference sits in §3.2, which the record
says does not close the gap, so it does not overturn the kill. A wrong
citation is still a blocker and must be corrected.

### BLOCKER B3 — "This is G1–G3" overstates the cited prior art

`PRIOR-ART.md:91` says:

> The candidate set is a subset of the active set, and the answer is exact
> for counts. This is G1–G3.

The four works in §3.1 do not, as a group, give this engine's G1 contract:
the same per-revision counts, the same total and the same entry order.

* **Lucene live docs** is a current-version visibility filter. It does not
  answer a query at an arbitrary historical generation. The record's own
  bullet describes it correctly, but the "requested version" sentence at
  `:89-90` is not a Lucene time-travel operation.
* **Berberich's Time Machine** postings do carry validity intervals. Its
  tuned index uses **approximate** temporal coalescing; the exact form is the
  non-coalesced index, which the record does not distinguish. The record
  calls coalescing an "index-size trade-off" but then claims exact counts for
  the family without saying that the trade-off is lossy.
* **Zhang and Suel** use content-dependent fragment sharing (winnowing) and a
  document/version table. They do not "index one version and keep delta
  indexes for older versions" (`:80`). Their contract is versioned ranked
  retrieval, not this engine's per-revision count entries and order.
* **Anand et al.** maintain a time-travel index. That supports exact
  time-travel retrieval, but it does not define this engine's entry order or
  count contract.

What the citations do support is the **mechanism**: term postings with
version or validity filtering, exact in the non-lossy configuration. The
repository's R120 `validity` table and FTS5 phrase query
(`experiments/round-120/active_rank.py:19-23,67-70`) and
`research/paper/formal-contract.md` §3 supply the exact count form on this
repository's data. The record should say "the content-aware mechanism is
prior art; the generation predicate supplies the exact count form, as R120
does", not "This is G1–G3". The kill survives the narrowing, but the claim as
written overstates a partial match into a full one.

### NOTE N1 — The 148/148 is over the metadata+vocabulary partition

`metadata_signature` (`gate_check.py:140`) includes the store vocabulary, so
the 212 classes are **finer** than Theorem 1's metadata-only classes. Every
multi-state class in that finer partition separates. That does not enumerate
every coarser metadata-only class: a metadata-only class can split into
vocabulary sub-classes that each hold one state, and those sub-classes are not
tested. The general claim is Theorem 1, not the 148. The report says the
general claim is Theorem 1 and that the check is not exhaustive over all
stores, so this is a wording issue. Change "it occurs in every metadata class
with more than one state" to "every metadata+vocabulary class in the declared
space" to make the scope exact.

### NOTE N2 — The final PRIOR-ART was edited after the check

`681b810` adds only `PRIOR-ART.md` (356 lines). `b1bf7ea` changes that file by
107 lines and adds the check code and results. The header at
`PRIOR-ART.md:3-5` still says the file "was written before any code in this
directory was written or run." That is true of the first version, not the
final text. The gate decision (stop) is in `681b810` and predates the check;
`REPORT.md` §1 discloses the tightening. The order requirement is met at the
decision level, but the header is now inaccurate. Say "the first version of
this gate was written before..." or move the tightening to a later,
separately labelled edit.

### NOTE N3 — Generation 0 is not in the enumeration

The engine starts with a committed generation 0 (`cdg/engine.py:406-408`).
`commit_plan` returns only generations 1 and 2, so the 2,800 generations and
11,200 cells exclude generation 0. Generation 0 has an empty active set and
no frames, so it cannot hide a pruned frame. Still, "every committed
generation" and "2,800 committed generations" should say "the 2,800
generations created by the plans". If generation 0 is counted, the totals are
4,400 generations and 17,600 cells. This is a scope-wording issue, not a
counterexample.

### NOTE N4 — "Prunes no frame" should say "prunes no active frame"

The interval rule does skip retired frames; the full scan does not read them.
`REPORT.md` §2 and the PR body say "prunes zero frames" and "prunes no frame".
In context this means no frame the full scan reads. A reader can misread it as
"the rule keeps every historical frame". Add "active" or "frame the scan
reads" to the claim.

### NOTE N5 — The 24-second wall time is a timing observation

`REPORT.md` §4 says there is no measured run and no timing, but it also says
the wall time here is "about 24 s on the workspace" and calls it incidental.
The JSON has `measured: false` and `timing: null`, and the report does not
use the number as a result. A strict reading of "no measured run" should
remove the number or label it as a single incidental observation. It is not a
hidden benchmark.

### NOTE N6 — PostgreSQL does not "prune invisible entries"

`PRIOR-ART.md:112` says "Exact snapshot visibility with pruning of invisible
entries." The cited PostgreSQL pages say index entries are candidates and
visibility is decided per tuple; index-only scans use the visibility map to
avoid heap visits. They do not remove invisible entries from the index. The
section's conclusion (MVCC does not close the gap) is correct. Fix the
wording.

### NOTE N7 — The corollary's "a complete summary is a term index" is too strong

`PRIOR-ART.md` §5 says a complete content-derived summary "is a term (and for
phrases, position) index over the active corpus". Other exact content
indexes (suffix arrays, FM-indexes) can answer phrase counts and are also
prior art. The conclusion "the content-aware mechanism is prior art" survives,
but the sentence should not imply that the inverted index is the only complete
summary.

### FIXED-BEFORE-HEAD F1 — The "forty" commit message is disclosed

The second commit message says "forty metadata classes with different content
answers". `REPORT.md` and the PR body say 148. The PR body explicitly
discloses the discrepancy and says the report's number is correct. The checked
number is 148, and I confirmed it independently. The disclosure is adequate in
the PR body. `REPORT.md` itself does not mention the commit message; a reader
of the commit history without the PR body sees "forty" and no correction in
the record file. Add one line to `REPORT.md` if the record must stand alone.

## 4. What the evidence supports, claim by claim

### Claim 1 — the interval rule is exact on the active scope and prunes no frame

**Supported, with two scope caveats.** The rule is
`[gen(r), gen(successor(r)))` for the revisions of one document. The active
scope is `Scope.active(g)`, and `engine._select` reads the generation's active
map and drops tombstones (`cdg/engine.py:1396-1404`). The interval rule keeps
the newest revision committed at or before `g` for each document; an older
revision ends at its successor's generation; a tombstone closes the previous
range and is excluded. A revision committed in the same generation as its
successor has an empty interval, and the active map holds the later revision by
`seq`, so the two sides still agree. A pending revision is not a committed
successor in the rule's chain; its generation is later than `g`, so the
interval still contains `g`. I found no reachable state in which the rule drops
a live frame.

The replay returns 0 set mismatches, 0 answer mismatches and 0 frames pruned
across 2,800 generations and 11,200 query cells. The caveats are N3
(generation 0 is not enumerated) and N4 (the claim means no frame the full
scan reads, not no historical frame). Neither is a counterexample.

### Claim 2 — the metadata counter-example holds, and 148 classes separate

**The witness holds. The 148 number holds. The conclusion does not follow
from the 148 alone.** The witness states `a-in-d0` and `a-in-d1` have the
same metadata SHA-256 `46881fcb78d0bfe97e29628b3dff55a25112f63e60923efb39876f8d6f4d86e3`
and different answers, `[(d0, r0, 1)]` and `[(d1, r0, 1)]`. Both are
reachable through `add_revision` and `commit_generation`. The independent
member-wise recount gives 212 classes, 148 with two or more states, 148
separating.

The evidence supports:

* a concrete pair of reachable states with identical declared metadata and
  different per-revision answers;
* separation for every multi-state **metadata+vocabulary** class in the
  declared finite space (two documents, at most two revisions per document,
  four one-token sources, four queries);
* the general impossibility through Theorem 1, whose proof applies to every
  live revision and every metadata-only rule that must return per-revision
  answers.

The evidence does **not** support, by enumeration:

* every metadata-only rule (the theorem does that, not the 148 count);
* every store, every query, or every revision count (the report says this in
  §3);
* the coarser metadata-only partition (N1).

The record's conclusion "no commit-metadata-only rule can skip a live frame"
is correct because of Theorem 1. It is not proved by the 148 classes alone.
The report already says the general claim is Theorem 1; the wording should not
let the count stand in for the proof. B1 is the separate defect that the
committed script does not compute the 148 by the method it describes.

### Claim 3 — the content-aware guarantee is prior art

**The conclusion is fair; the citation claims are not fully accurate.** A
versioned inverted index with validity intervals, and the repository's R120
`validity` table with an FTS5 phrase query, give the content-aware mechanism
and an exact count form. The generation-only version is impossible by
Theorem 1. So the kill is justified.

The citations need the corrections in B2 and B3. In particular, the record
cannot say the four §3.1 works give G1–G3 as a group. It can say they give the
term-posting-plus-validity mechanism, and that adding the generation
predicate, as R120 already does, gives the exact count form. That is a fair
negative result.

### Claim 4 — the gate came before implementation, and there was no measured run

**Yes, at the decision level.** `681b810` contains only `PRIOR-ART.md`; the
gate decision table is in that commit. The check code, results and report are
all in `b1bf7ea`. No file under `cdg/` changed, and no protocol, timing file,
benchmark file or measured artifact exists in the diff. The only qualification
is N2: the final `PRIOR-ART.md` was edited in the check commit, and its header
still says the whole file was written before any code. The decision predates
the check; the final text does not. The report discloses the tightening.

### Claim 5 — the record is honest

**Yes, with minor record-level gaps.** No product code changed. The record
marks itself LOCAL and says it is not reviewed, accepted or merged; no
REVIEWED or ACCEPTED marker appears. The "forty" discrepancy is disclosed in
the PR body (F1). The limits of the check are stated in `REPORT.md` §3 ("not
exhaustive over all stores") and §4 ("no protocol and no measured run"). N2,
N4 and N5 are wording issues, not claims of a review or a measurement.

## 5. What I could not verify

* The CDG-PRUNE-001 assignment brief is not in the repository. I assessed the
  gate against the record's definition of G1–G3 and the PR description. If the
  brief's guarantee is different (for example, only a total count, or a
  generation-only heuristic that does not need exact per-revision entries),
  the fairness of the gate could change.
* I read the Berberich SIGIR abstract and the VLDB 2007 demo, not the full
  SIGIR paper. The exact non-coalesced baseline is inferred from the posting
  design; the approximate coalescing is explicit in both sources.
* I read the Zhang and Suel PDF excerpt, not every page. The fragment-sharing
  mechanism and the document/version table are clear enough to reject the
  "one version plus deltas" description, but I did not verify every experiment.
* I inspected R120; I did not run it. The claim that its interval query gives
  the exact count form is supported by the SQL and the `cdg_count` call, not by
  a run.
* I did not audit the author's shell history or machine. I verified that the
  committed JSON has `measured: false` and `timing: null`, and that the diff
  has no measurement artifact. The "about 24 s" figure is the author's
  observation and is not independently verified.
* I did not run a new state space or a new measurement. The independent class
  recount reused the author's 1,600 states and engine in a scratch copy. It
  verifies the count, not a new experiment.

## 6. Verdict

The prior-art gate is fair and the kill is justified: the generation-only
rule cannot skip a live frame, and the content-aware mechanism is prior art.
The record is a valid bounded negative result, but it needs the script fix
(B1), the DOI correction (B2) and the narrowed prior-art claim (B3) before it
can be accepted as a clean record.

**Verdict: ACCEPT WITH CHANGES — head `b1bf7ea9b81a03262fded3928e2b47f3f1f94152`.**
