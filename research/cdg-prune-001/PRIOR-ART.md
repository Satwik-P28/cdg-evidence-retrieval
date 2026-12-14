# CDG-PRUNE-001 — prior-art gate, written before any implementation

Status: **gate failed; bounded negative result.** The first version of this file
was written before any code in this directory existed or ran, and was committed
at `681b810`. The text below was tightened after the check had run; `REPORT.md`
§1 records what changed and why. It records the guarantee the
consultant asked for, the published methods that bear on it, and the reason the
task stops here instead of building a candidate.

Every statement below is marked **LOCAL** (this record, not reviewed) or
**PUBLISHED** (a named source, checked against a publisher page, an official
document or a free full text on 2026-12-14). Nothing here is called reviewed or
accepted.

Task: CDG-PRUNE-001, an exact, generation-aware candidate-pruning algorithm for
`Satwik-P28/cdg-evidence-retrieval` at `c02eef1`. Zero spend. No product-code
change in this gate. No merge.

## 1. The guarantee, stated exactly

Let a *store state* `S` be a state reachable through the public engine API:
documents, revisions, deletions, committed generations, and the immutable frame
and source bytes that belong to each revision. Let `g` be a committed
generation, `K` a scope kind in `{active, all_history, revision_range}`, and `q`
a phrase query. Write `scan(S, g, K, q)` for the answer of the current engine,
which selects the candidate revisions and reads one frame per selected revision
that is live.

The requested guarantee has three parts:

* **G1 (exactness).** `prune(S, g, K, q) = scan(S, g, K, q)` for every reachable
  `S`, every committed `g`, every `K`, and every `q`: the same per-revision
  counts, the same total and the same entry order.
* **G2 (sound skip).** The pruned path never reads a frame that is not in the
  candidate set of `(S, g, K)`, and never omits a revision that the scan counts.
* **G3 (the point of the exercise).** For active scope, the candidate set is
  strictly smaller than the active set for at least one reachable
  `(S, g, q)`: the query does not scan every active frame.

The consultant's mechanism is pruning **by generation**. Two readings are
possible, and they have different fates:

* **G-gen:** the skip decision is a function of commit metadata only — the
  document and revision identities, `seq`, the commit generation, the deletion
  flag, each generation's `max_seq` and active map — and the query text. Frame
  bytes, source bytes, the store vocabulary and content digests are not inputs.
  The vocabulary is a content summary, not generation metadata; §5 shows the one
  prune it permits.
* **G-any:** the skip decision may use frame content. The only requirement is
  G1–G3.

The gate question is: does a published method already give G1–G3, and if not,
can G-gen give them?

## 2. Verdict

| Reading | Verdict | Why |
| --- | --- | --- |
| **G-any** | **Mechanism is prior art; no cited work is shown to give G1 as stated.** | Postings that carry version validity, filtered by a validity interval, select matching candidates under snapshot visibility. That mechanism is published (§3.1), and the repository holds it in interval form (R120). No cited work is shown to return this engine's exact answer contract (per-revision counts, total, entry order) at a historical generation; §3.1 says which part each source supplies and which part is the repository's own. |
| **G-gen** | **Impossible.** | Generation metadata carries no information about which frame holds which token. Theorem 1 in §5 constructs two reachable states with identical generation metadata and identical vocabulary, where the correct active answer differs. Any skip decision that both states share is wrong in one of them. |

**What this record claims, and what it does not.** It claims that the
content-aware *mechanism* is prior art: term postings filtered by a validity
interval, exact in the non-lossy configuration. It does not claim that a cited
work gives G1 for this engine — the same per-revision counts, total and entry
order at a historical generation. No cited work is shown to do that. The exact
count form comes from the repository: R120's `validity` table feeding an FTS5
phrase query (`experiments/round-120/active_rank.py:19`–`:23`, `:67`–`:70`), and
the active-set contract in `research/paper/formal-contract.md` §3. To claim
more, the record would need a result-form match, argument by argument, between a
cited work and `Engine.count_phrase`; it does not make that demonstration. The
kill does not depend on the wider claim: the mechanism is known, and the
generation-only rule is impossible (Theorem 1).

The conjunction that the task asks for — exact, generation-driven, and actually
skipping active frames — therefore has no instance: the generation-only version
is impossible, and the content-aware version is prior art. The honest outcome is
a bounded negative, not a reimplementation of a published index.

## 3. What each published family gives, and why it does not leave a gap

### 3.1 Versioned and immutable-segment inverted indexes

* **PUBLISHED.** Apache Lucene keeps immutable segments and a per-segment
  *live docs* bitset. A delete marks a bit; every search skips the deleted
  documents; the bytes and the ghost terms remain until a merge.
  `LeafReader.getLiveDocs()` returns the bitset, and `null` means that every
  document is live:
  <https://lucene.apache.org/core/9_12_2/core/org/apache/lucene/index/LeafReader.html>.
  The per-segment bitset and the skip rule are described in the Lucene
  documentation and in McCandless, "Lucene's Handling of Deleted Documents",
  Elastic, 2015: <https://www.elastic.co/blog/lucenes-handling-of-deleted-documents>.
  The filter acts on the current state of the index. These pages do not describe
  a query at an arbitrary historical generation.
* **PUBLISHED.** Zhang and Suel, "Efficient search in large textual collections
  with redundancy", WWW 2007, pp. 411–420,
  doi:10.1145/1242572.1242628. They index archival collections of many crawls,
  exploit redundancy between versions by content-dependent fragment sharing,
  and evaluate the index-size/CPU trade-offs of that framework. Their contract
  is versioned retrieval, not this engine's per-revision count entries.
* **PUBLISHED.** Berberich, Bedathur, Neumann and Weikum, "A Time Machine for
  Text Search", SIGIR 2007, pp. 519–526, doi:10.1145/1277741.1277831. They
  extend the inverted file index with version validity. "Approximate temporal
  coalescing" is their tunable, lossy way to reduce index size, so the exact
  form is the non-coalesced index.
* **PUBLISHED.** Anand, Bedathur, Berberich and Schenkel, "Index maintenance for
  time-travel text search", SIGIR 2012, pp. 235–244,
  doi:10.1145/2348283.2348318. Maintenance of the time-travel index.

**What these four give.** The mechanism: a posting is a candidate only for the
versions in which its term occurs, and a validity filter keeps the version the
query asks for, so the candidate set is a subset of the versions that exist. In
the non-lossy configuration the result is exact for the versions the postings
cover.

**What they do not give.** They are not a demonstration of G1 for this engine.
The four works answer ranked or boolean retrieval over versions, each with its
own result form. None is shown here to return per-revision count entries, a
total, and this engine's entry order at a historical generation. Lucene's filter
is for the current index state; Zhang and Suel target archival retrieval;
Berberich's tuned configuration is approximate, and only the non-coalesced index
is exact; Anand et al. maintain that index.

**What supplies the exact form.** The repository. R120's `validity` table feeds
an FTS5 phrase query (`experiments/round-120/active_rank.py:19`–`:23`,
`:67`–`:70`), and `research/paper/formal-contract.md` §3 states the active-set
contract. The record does not claim a cited work gives G1 as stated.

**Why it is not this task's gap.** The pruning key is the **term**, not the
generation. The generation only says which posting is visible. A generation tag
with no term postings behind it cannot choose a candidate. The repository's own
prior-art record already names this family and marks it as prior art
(`research/cdg-rq-003/prior-art.md` §4, "Versioned IR deltas").

### 3.2 MVCC visible-set pruning

* **PUBLISHED.** PostgreSQL, "Concurrency Control", chapter 13 of the current
  manual: <https://www.postgresql.org/docs/current/mvcc.html>. A query sees a
  snapshot; index entries are candidates, and visibility is decided per tuple.
* **PUBLISHED.** PostgreSQL, "Index-Only Scans and Covering Indexes": an index
  entry is a candidate and the heap visibility map decides whether the heap
  page must be visited:
  <https://www.postgresql.org/docs/current/indexes-index-only-scans.html>.
* **PUBLISHED.** Berenson, Bernstein, Gray, Melton, O'Neil and O'Neil, "A
  critique of ANSI SQL isolation levels", SIGMOD 1995, pp. 1–10,
  doi:10.1145/223784.223785. Snapshot isolation and its visibility rules.

**What it gives.** Exact snapshot visibility, decided per tuple. An index entry
is a candidate and the visibility rule keeps or drops the row. The index is not
purged of invisible entries, and the cited pages do not claim that it is. The
database community treats the visibility rule as standard.

**Why it is not this task's gap.** It prunes *invisible* entries. Every active
frame is visible at `g`. The visible-set filter therefore removes exactly the
retired revisions, which the engine's `_select` already removes. It cannot
remove a visible frame whose content does not match `q`.

### 3.3 Temporal access methods and the Time Index

* **PUBLISHED.** Salzberg and Tsotras, "Comparison of access methods for
  time-evolving data", ACM Computing Surveys 31(2):158–221, 1999,
  doi:10.1145/319806.319816. A worst-case comparison of temporal indexes,
  including interval stabbing over version lifetimes.
* **PUBLISHED.** Elmasri, Wuu and Kim, "The Time Index: An Access Structure for
  Temporal Data", VLDB 1990, pp. 1–12,
  <https://www.vldb.org/conf/1990/P001.PDF>. A B+-tree over change points, for
  "retrieve versions valid during a period" and for temporal selection.

**What it gives.** Interval stabbing over version lifetimes is exact and it is
old. It answers "which versions are valid at time t".

**Why it is not this task's gap.** That is the *candidate set* question, and the
active map already answers it. It does not answer "which valid version contains
this phrase". The Time Index prunes objects by time, not by content.

### 3.4 Epoch and interval-based reclamation

* **PUBLISHED.** Fraser, "Practical lock-freedom", PhD thesis, University of
  Cambridge, Technical Report UCAM-CL-TR-579, 2004. Epoch-based reclamation.
* **PUBLISHED.** Wen, Izraelevitz, Cai, Beadle and Scott, "Interval-based memory
  reclamation", PPoPP 2018, pp. 1–13, doi:10.1145/3178487.3178488. A block is
  safe to free when its birth-to-retire interval meets no reserved interval.

**What it gives.** Birth and retire intervals, and a safe rule for *when a block
may be freed*.

**Why it is not this task's gap.** Reclamation answers "may I free this?". It
does not answer "may I skip this for this query?". A skipped-but-live frame is a
wrong answer, not a use-after-free; the reclamation rule says nothing about it.
The direction borrows the interval vocabulary, not a candidate-pruning result.

### 3.5 Generational candidate sets and degree ordering

* **PUBLISHED.** Chiba and Nishizeki, "Arboricity and Subgraph Listing
  Algorithms", SIAM Journal on Computing 14(1):210–223, 1985,
  doi:10.1137/0214017. A degree orientation bounds the work of listing
  subgraphs, and the bound is the basis of triangle-listing and triangle-counting
  practice.

**What it gives.** An ordering of vertices that makes each triangle get listed
once, with a bound in terms of arboricity.

**Why it is not this task's gap.** "Generation" there is a position in an
ordered graph, not a version with visibility semantics. The ordering is
justified by the *content* of the graph (its degrees), not by a commit history.
A generation order over documents has no comparable bound: a token can occur in
the oldest frame and in no newer frame.

### 3.6 Worst-case-optimal join pruning

* **PUBLISHED.** Yannakakis, "Algorithms for acyclic database schemes", VLDB
  1981, pp. 82–94. Semi-join reduction gives `O(N + OUT)` for acyclic joins.
* **PUBLISHED.** Ngo, Porat, Ré and Rudra, "Worst-case optimal join algorithms",
  Journal of the ACM 65(3):16, 2018, doi:10.1145/3180143.

**What it gives.** A join plan avoids intermediate tuples that cannot extend to
an output, using the query's relation structure.

**Why it is not this task's gap.** The structure that permits the pruning is the
join graph of the query. The engine's query is a phrase test over an opaque
frame. There is no relation to reorder and no join variable to bind first. The
only way to avoid testing a frame is to hold an index of its content.

### 3.7 Incremental view maintenance and result reuse

* **PUBLISHED.** Gupta, Mumick and Subrahmanian, "Maintaining views
  incrementally", SIGMOD 1993, pp. 157–166, doi:10.1145/170035.170066. Exact
  delta maintenance of a derived answer.
* **LOCAL, existing code.** `Engine` already caches a whole `CountResult` under
  a key that contains the generation and the scope
  (`cdg/engine.py:335`, `:1909`–`:1924`). The prototype R120 keeps an
  `active_stats` row per generation with a trigger
  (`experiments/round-120/active_rank.py:17`–`:31`).

**What it gives.** For a query repeated at `g+1`, an exact answer from the answer
at `g` plus the delta of changed documents. Frames touched fall to the size of
the delta.

**Why it is not this task's gap.** The guarantee is for *every* query, including
a first query at `g`. Delta reuse cannot help that query; it must still see the
content of every active frame or consult a content index. The repository already
has the generation-keyed result cache, so this is not a missing mechanism
either.

## 4. Repository check

The mechanism the direction proposes is already in the repository, in the
prototype that was kept for historical ranking:

* **LOCAL.** `experiments/round-120/active_rank.py` creates a `validity` table
  with `start_g` and `end_g` per revision (`:19`–`:20`) and maintains it with a
  trigger (`:23`). Its query filters on the same interval:
  `v.start_g = docs.rowid AND (v.end_g IS NULL OR v.end_g > c)` (`:67`–`:70`).
  The file also audits that the interval table equals the generation history
  (`def audit`, `:45`).
* **LOCAL.** `research/paper/formal-contract.md` §3 states the contract: the
  active revision per article is the maximum generation at or before the cutoff,
  and FTS postings are filtered to that active set.
* **LOCAL.** `cdg/engine.py` already selects only the active map and drops
  tombstones (`_select`, `:1396`), and loops over that list once per query
  (`:1930`). The full scan is over the active set, not over every frame ever
  written.
* **LOCAL.** `engineering/cdg-eng-001/algorithmic-gap-audit.md` classifies every
  gap it found and records: "No category D finding exists" (§1, §6). Its
  reduction table rejects new-algorithm claims for the same layer.
* **LOCAL.** `docs/consolidation/research-index.md` records that discovery is
  stopped and that layout grouping is prior art (R156). The programme decision
  is not to reopen retrieval-hypothesis work without an approved protocol.

So the repository already contains a working generation-interval index for the
historical-ranking path, and the engine's own `_select` already restricts the
active scan to the active map. There is no unbuilt mechanism here to contribute.

## 5. Why generation-only pruning is impossible

**Definitions.** For a reachable store `S`, let `M(S)` be its commit metadata:
the document and revision identities, each revision's `seq`, commit generation
and deletion flag, and each generation's `max_seq` and active map. `M(S)` does
not include frame bytes, source bytes, the store vocabulary, a source digest or
a frame digest. It does not include any content summary.

**Theorem 1.** No deterministic rule that takes `(M(S), g, K, q)` as its only
input can satisfy G1 and G2 and still skip a live revision on the active scope.

**Proof.** The smallest witness needs one document and one revision. Build
state `S0` with one generation, where `d0/r0` is committed at generation 1 with
source `x` and is live. Build state `S1` with the same document, the same
revision id, the same `seq` (0), the same single generation, the same `max_seq`
and the same active map (`d0 -> r0`), where `d0/r0` is committed at generation 1
with source `y` and is live. Both states are reachable through `add_revision`
and `commit_generation`, and `M(S0) = M(S1)`.

For the query `q = x` and active scope at generation 1, the full scan of `S0`
returns the entry `(d0, 1)`; the full scan of `S1` returns no entry. A
deterministic rule on `(M, g, K, q)` receives the same input in both states, so
it chooses the same candidate set `K`. If `d0/r0` is not in `K`, the rule is
wrong on `S0`. If it is in `K`, the rule keeps the only live revision, so it
prunes nothing. Either way, no live revision is skipped.

The argument applies to every live revision: replace that revision's source
with the query token and leave `M` unchanged. A rule that skipped it would be
wrong whenever the token is there, and the rule cannot see the difference.
Hence exactness forces every live revision into `K`. ∎

The proof uses the engine's exact answer, which is per revision and ordered, not
a bare total. That is the right target: `count_phrase` returns entries, and
`find_matches` returns spans per revision. A rule could return the same total
and still be wrong.

**Corollary.** For a query whose token occurs somewhere in the store, an exact
pruning rule must read a content-derived summary of each active frame (or of
each candidate), and that summary must separate `x` from `y` at frame
granularity. A complete such summary is a content index over the active corpus:
a term-and-position inverted index, a suffix array and an FM-index all qualify.
Validity filtering added to such an index gives content-aware exactness; that
mechanism is prior art (§3.1), and the exact count form is the repository's own
(R120 and `research/paper/formal-contract.md` §3). A Bloom filter or a token-set
summary is smaller, but a false positive forces a read and a false negative is a
wrong answer; it is not exact pruning unless it is complete.

**The one prune the vocabulary permits, and why it is not the direction.** A
rule may read the store vocabulary. If the query token occurs in no revision at
all, every active frame can be skipped and the answer is 0. That rule is exact,
and it is content-derived: the vocabulary is built from frame tokens. It helps
only when the token is absent from the whole store. It does not help a query
whose token occurs only in retired frames, which is exactly the case where the
active scan is wasted. It also says nothing about *which* active frame holds the
token, so it does not prune the active set for a query that has active matches.
It is a collection-level existence filter, not generation-aware candidate
pruning, and the check in `REPORT.md` §3 holds the vocabulary equal inside each
metadata class so that this filter cannot explain the separation.

**What is left, and why it is not a contribution.** The only remaining question
is cost: how small can such an index be while it stays exact, and when does it
pay for itself against the full scan? That is the repository's existing
storage/latency trade-off question, already measured on this layer: R112 records
an external positional store **59.36% / 68.73% larger** than native FTS5 on
QASPER / SciFact, and R121 records a packed temporal index **14.95% larger**
than native with no phrase support. A new layout would be another storage
trade-off, not an algorithm, and the research programme is closed to new
retrieval hypotheses (`docs/consolidation/research-index.md`).

## 6. Gate outcome

* **G-any: the mechanism is published prior art.** Content-aware candidate
  selection with validity filtering is a known method, and the repository
  already holds it in interval form (R120) with the exact count contract of
  `research/paper/formal-contract.md` §3. No new algorithm is warranted, and
  implementing one would be the worse reimplementation the assignment forbids.
  The record does not claim that one cited work gives G1 as stated; §3.1 says
  which part each source supplies.
* **G-gen: impossible.** Theorem 1. No generation-only rule can skip a live
  frame and stay exact.

**Decision: stop.** No candidate is implemented, no protocol is frozen and no
measured run is started. `REPORT.md` records the formal rule and its invariant
(the interval rule that is exact but prunes nothing on the active scope), the
exhaustive check over a declared finite state space, and the reason the task
ends before step 2 of the assignment.

## References

1. Apache Lucene, `LeafReader.getLiveDocs()`:
   <https://lucene.apache.org/core/9_12_2/core/org/apache/lucene/index/LeafReader.html>.
2. M. McCandless, "Lucene's Handling of Deleted Documents", Elastic, 2015:
   <https://www.elastic.co/blog/lucenes-handling-of-deleted-documents>.
3. J. Zhang, T. Suel, "Efficient search in large textual collections with
   redundancy", WWW 2007, doi:10.1145/1242572.1242628.
4. K. Berberich, S. Bedathur, G. Neumann, G. Weikum, "A Time Machine for Text
   Search", SIGIR 2007, doi:10.1145/1277741.1277831.
5. A. Anand, S. Bedathur, K. Berberich, R. Schenkel, "Index maintenance for
   time-travel text search", SIGIR 2012, doi:10.1145/2348283.2348318.
6. PostgreSQL, "Concurrency Control":
   <https://www.postgresql.org/docs/current/mvcc.html>.
7. PostgreSQL, "Index-Only Scans and Covering Indexes":
   <https://www.postgresql.org/docs/current/indexes-index-only-scans.html>.
8. H. Berenson, P. Bernstein, J. Gray, J. Melton, E. O'Neil, P. O'Neil,
   "A critique of ANSI SQL isolation levels", SIGMOD 1995, pp. 1–10,
   doi:10.1145/223784.223785. The SIGMOD Record version is 24(2):1–10,
   doi:10.1145/568271.223785.
9. B. Salzberg, V. J. Tsotras, "Comparison of access methods for time-evolving
   data", ACM Computing Surveys 31(2):158–221, 1999,
   doi:10.1145/319806.319816.
10. R. Elmasri, G. T. J. Wuu, Y.-J. Kim, "The Time Index: An Access Structure for
    Temporal Data", VLDB 1990, pp. 1–12,
    <https://www.vldb.org/conf/1990/P001.PDF>.
11. K. Fraser, "Practical lock-freedom", UCAM-CL-TR-579, 2004,
    <https://www.cl.cam.ac.uk/techreports/UCAM-CL-TR-579.pdf>.
12. H. Wen, J. Izraelevitz, W. Cai, H. A. Beadle, M. L. Scott, "Interval-based
    memory reclamation", PPoPP 2018, pp. 1–13, doi:10.1145/3178487.3178488.
13. N. Chiba, T. Nishizeki, "Arboricity and Subgraph Listing Algorithms", SIAM
    Journal on Computing 14(1):210–223, 1985, doi:10.1137/0214017.
14. M. Yannakakis, "Algorithms for acyclic database schemes", VLDB 1981,
    pp. 82–94, <https://dl.acm.org/doi/10.5555/1286831.1286840>.
15. H. Q. Ngo, E. Porat, C. Ré, A. Rudra, "Worst-case optimal join algorithms",
    Journal of the ACM 65(3), Article 16, pp. 1–40, 2018, doi:10.1145/3180143.
16. A. Gupta, I. S. Mumick, V. S. Subrahmanian, "Maintaining views
    incrementally", SIGMOD 1993, pp. 157–166, doi:10.1145/170035.170066.
17. `experiments/round-120/active_rank.py`, repository, R120 validity table and
    interval predicate.
18. `research/paper/formal-contract.md` §3, repository, historical-ranking
    active-set contract.
19. `engineering/cdg-eng-001/algorithmic-gap-audit.md` §1 and §6, repository,
    "No category D finding exists".
20. `docs/consolidation/research-index.md` §3, repository, R112 and R121 storage
    results, and the programme disposition.

## 7. Citation verification, 2026-12-14

Every DOI above was resolved through the Crossref REST API
(`https://api.crossref.org/works/<doi>`) and its title, author list, container,
pages and year compared with this record. Every URL was fetched and its status
and content type recorded. Two items have no DOI and were checked against the
ACM Digital Library and the DBLP record.

### DOI records

| reference | DOI | Crossref title | venue, pages, year | result |
| --- | --- | --- | --- | --- |
| 3 | `10.1145/1242572.1242628` | Efficient search in large textual collections with redundancy | WWW 2007, 411–420 | matches |
| 4 | `10.1145/1277741.1277831` | A time machine for text search | SIGIR 2007, 519–526 | matches |
| 5 | `10.1145/2348283.2348318` | Index maintenance for time-travel text search | SIGIR 2012, 235–244 | matches |
| 8 | `10.1145/223784.223785` | A critique of ANSI SQL isolation levels | SIGMOD 1995, 1–10 | matches |
| 8 (record version) | `10.1145/568271.223785` | A critique of ANSI SQL isolation levels | SIGMOD Record 24(2):1–10 | matches |
| 9 | `10.1145/319806.319816` | Comparison of access methods for time-evolving data | ACM Computing Surveys 31(2):158–221, 1999 | matches |
| 12 | `10.1145/3178487.3178488` | Interval-based memory reclamation | PPoPP 2018, 1–13 | matches |
| 13 | `10.1137/0214017` | Arboricity and Subgraph Listing Algorithms | SIAM J. Comput. 14(1):210–223, 1985 | matches |
| 15 | `10.1145/3180143` | Worst-case Optimal Join Algorithms | J. ACM 65(3), Article 16, 1–40, 2018 | matches |
| 16 | `10.1145/170035.170066` | Maintaining views incrementally | SIGMOD 1993, 157–166 | matches |

The DOI `10.1145/223784.223855`, used in the first version of this file, was also
resolved. Crossref returns Brin, Davis and García-Molina, "Copy detection
mechanisms for digital documents", SIGMOD 1995, pp. 398–409. It is not this
record's reference 8, and the record no longer contains it.

### Items without a Crossref DOI

| reference | checked against | record | result |
| --- | --- | --- | --- |
| 10, Elmasri, Wuu, Kim | DBLP `conf/vldb/ElmasriWK90`; ACM DL `10.5555/94362.94387`; PDF first page | VLDB 1990, pp. 1–12, Brisbane | matches |
| 11, Fraser | Cambridge Computer Laboratory report PDF | UCAM-CL-TR-579, 2004, PDF served | matches |
| 14, Yannakakis | DBLP `conf/vldb/Yannakakis81`; ACM DL `10.5555/1286831.1286840`; author CV | VLDB 1981, pp. 82–94, Cannes | matches |

### URLs

| reference | URL | status |
| --- | --- | --- |
| 1 | `lucene.apache.org/core/9_12_2/.../LeafReader.html` | 200, `text/html` |
| 2 | `elastic.co/blog/lucenes-handling-of-deleted-documents` | 200, `text/html` |
| 6 | `postgresql.org/docs/current/mvcc.html` | 200, `text/html` |
| 7 | `postgresql.org/docs/current/indexes-index-only-scans.html` | 200, `text/html` |
| 10 | `vldb.org/conf/1990/P001.PDF` | 200, `application/pdf`, 1,074,484 bytes |
| 11 | `cl.cam.ac.uk/techreports/UCAM-CL-TR-579.pdf` | 200, `application/pdf` |

The `doi.org` redirects for the ACM entries answer `403` to an automated client
and land on `dl.acm.org`; the metadata above comes from Crossref, not from the
landing page. No citation in this record is marked unverified: every one either
resolved through Crossref or was checked against DBLP and the ACM DL.
