# R234 — deep prior-art investigation and originality matrix

Method note (what this round did and did not do): this round re-reads the committed
literature audit `research/rounds/round-225/prior-art-matrix.md` (whose URLs were retrieved
in that round) and adds the families the sprint needs. **No upstream implementation was
executed in this round or in this sprint.** PISA, FastPFor, Stream VByte, Lucene, CRoaring
and the versioned-index prototypes are not vendored in this workspace and cannot be built
offline, so every statement about their behaviour is from the paper or the official
documentation, and is marked as such. No claim in this sprint rests on reproducing them.

For each family the five required questions are answered in order:
(1) what is already solved, (2) what remains unsolved, (3) does CDG's proposed contribution
already exist, (4) can an existing implementation be reused, (5) is a fair experimental
comparison possible here.

## A. Historical and versioned retrieval

**He, Yan, Suel — Compact Full-Text Indexing of Versioned Document Collections (2009).**
(1) The versioned inverted index problem, delta lists per version, organisation and
compression of the inverted file. (2) The positional case, and per-query decode cost under
a fixed memory budget. (3) The *problem* is theirs; the *storage objective* is theirs.
(4) No implementation was available; the paper's schemes are described, not shipped.
(5) Not executable here. Consequence: "delta lists over versions" is prior art and is not
claimed as novel.

**He, Zeng, Suel (2010) — Improved index compression for versioned collections.**
(1) Bitwise variants and faster decoding of version deltas. (2) The systems trade-off
between the best ratio and the best decode rate. (3) The same trade-off is what R235
measures; it is not new. (4) No. (5) No. Consequence: a decode-rate-vs-bytes frontier on a
versioned index is *replication of a known tension*, useful as context, not a contribution.

**He, Suel (2011) — Faster temporal range queries.** (1) Index partitioning under
time-range constraints at 85M Wikipedia versions. (2) Selective partitioning on a *positional*
index with per-term contracts. (3) Query-directed block selection is their idea; R219-I and
the R227 block sweep re-derive it. (4) No. (5) No.

**He, Suel (2012) — Optimizing positional index structures for versioned collections.**
This is the closest prior art in the whole programme. (1) Positional indexes for versioned
collections, fragment partitioning, integrated non-positional + positional top-k. (2) A
term-major read of a *document-shared* transformation with absolute exceptions, and an
explicit per-term resource contract. (3) The storage trick (fragments, positions derived
from a fragment anchor) is theirs. The specific combination in R235 — one composed monotone
interval map per (doc, revision) + term-major anchor slices + term-major absolute
exceptions, measured at equal byte budgets against a compact positional control — is not
described in the paper as retrieved. (4) No. (5) No. This is the honest limit of the claim:
**R235 is an engineering variant in a space He–Suel opened**, not a new primitive.

**Navarro et al. (2016) — Universal indexes for highly repetitive document collections.**
(1) Run-length/LZ/grammar compression of *differential* inverted lists without a version
graph. (2) Random access to one term's list at bounded cost. (3) The closest *storage*
competitor class. (4) No. (5) No. Consequence: any claim of the form "our index is small"
must be scoped to "small among indexes that answer exact BM25 + exact phrase frequency at
an arbitrary historical cutoff."

**WikECD, TimIR, multi-version indexes, temporal df maintenance, ranking reproducibility.**
(1) Encoding versioned collections compactly; time-travel text search; df maintenance.
(2) Reproducibility of *rankings* (not just documents) at a cutoff, and the cost of proving
it. (3) CDG's receipts (R119/R128/R184) address ranking reproducibility as a first-class
object; that is a different contribution from the ones in this family. (4) No. (5) No.

## B. Compressed text and document retrieval

**Relative Lempel-Ziv (Kuruppu, Puglisi, Zobel).** (1) Parsing a target against a reference
with relative pointers. (2) Applying it to *occurrence sets* rather than text, with exact
exceptions. (3) The projection is an RLZ-shaped pointer set restricted to one term's
positions; the mechanism is not new, the object it points at is. (4) No RLZ implementation
available offline. (5) No.

**Relative self-indexes, grammar-compressed indexes, RLE-BWT, compressed suffix arrays,
locally consistent / edit-sensitive parsing, grammar-based random access, compressed-domain
pattern matching.** (1) Pattern matching in compressed repetitive text with strong space
bounds. (2) Answering *ranked* retrieval with per-cutoff statistics and exact positions —
these structures answer pattern matching, not BM25 at a cutoff, and none is available here.
(3) No overlap with R235's contribution. (4) No. (5) No. Consequence: none of these can be
used as a baseline in this environment, and claiming superiority over them would be
unfounded.

**Pangenome indexing.** (1) Indexing many closely related genomes (a versioned collection
under another name) with variation graphs and haplotype-aware indexes. (2) Transferable
idea: a *variation graph over tokens* is the same object as the edit map. (3) Nothing in
R235 is claimed to be new relative to this; the analogy is not evidence and is not used as
such. (4) No. (5) No.

## C. Efficient exact query processing

**PISA (official docs), Partitioned Elias-Fano (Ottaviano–Venturini), FastPFor, Stream
VByte, Roaring, rank/select.** (1) Compressed integer sequences with random access and
fast intersection; PISA ships EF/Pfor and WAND-style traversal. (2) The *codec* question is
solved; what is open here is the *layout* question — which lists to put in which frame so
that a term query does not pay for unrelated lists. (3) A per-frame block layout exists in
Lucene (terms dictionary → postings slices) and in PISA's block codecs; R235 does not claim
to invent blocked postings. (4) **Not reusable offline** — this is a hard blocker for any
codec claim. (5) No. The consequence is recorded as a negative: R235 uses delta-varint +
zstd, so its byte results are a *lower bound on what a real codec would achieve* and its
latency results contain a varint-decoding cost that a native codec would remove.

**WAND / Block-Max WAND / lazy positional intersection / output-sensitive retrieval.**
(1) Pruning candidate documents without full evaluation. (2) Output-sensitive *position
projection* for a versioned index. (3) Not previously stated for this object as far as this
audit found. (4) No. (5) Not applicable: pruning changes the algorithm, and R235 answers
exact counts for the whole active set, so a WAND comparison would not be feature-matched.

## D. Persistent and incremental data structures

**Persistent ropes, piece tables, interval maps, persistent segment trees.** (1) Cheap
versioning of a mutable sequence. (2) Exact positions of *terms* under such a structure —
a rope gives you characters, not a positional index. (3) The interval map in R235 is a
persistent-structure idea applied to a positional index; not new as a structure. (4) No.
(5) No.

**Differential dataflow, incremental view maintenance.** (1) Maintaining derived views under
updates. (2) Maintaining a *positional* view with a bounded activation contract per query.
(3) The projection is a hand-rolled, non-incremental special case. (4) No. (5) No.

**Content-addressed storage, dependency-bounded compression, random-access differential
storage.** (1) Dedup and dependency DAGs over stored objects. (2) Enforcing a per-object
resource contract at admission time (R237). (3) The admission idea is specified but not
implemented; nothing is claimed. (4) No. (5) No.

## E. Mathematical optimisation

**Facility location, bounded dependency graphs, materialised-view selection, cache-aware
algorithms, multi-objective optimisation, hypergraph coverage, dependent-benefit knapsack,
online optimisation, competitive analysis.** (1) Selection under a budget with interacting
benefits. (2) Whether the *interaction* between a shared map and per-term slices is
submodular — unproven here and therefore unclaimed. (3) No. (4) No. (5) Not attempted
(R240 not executed).

## Originality matrix (what the sprint may and may not claim)

| candidate claim | already exists? | evidence | allowed wording |
|---|---|---|---|
| delta lists over versions save storage | yes (He et al. 2009/2010) | literature | not claimed |
| positional fragment deltas for versioned text | yes (He–Suel 2012) | literature | cited as the closest prior art |
| one shared edit transform per revision instead of per term | yes in spirit (fragments, RLZ) | literature + R219 | "a re-derivation", not novelty |
| blocked/independently decodable postings | yes (Lucene, PISA) | literature/docs | not claimed |
| term-major anchor slices over a document-shared composed interval map, with term-major absolute exceptions, measured at equal byte budgets and equal cache budgets | **not found in this audit** | this audit | the sprint's only layout claim |
| projection work is output-sensitive in (a, I, e, o) and independent of document length | **not found in this audit** | R236 | conditional theorem with explicit assumptions |
| a per-term contract of the form fixed + proportional on activated and decoded bytes | closest: per-query decode-cost accounting in the versioned-index literature; no per-*term* contract found | R227/R235 | a contract formulation, not a codec |
| exactness of the projection against an independent oracle over 9,028,300 (term, revision) pairs | measurement, not a claim | R235 | reproducible result |

**Verdict.** After this audit the sprint's defensible originality is narrower than the brief
hoped and stronger than R224's: not a new compression primitive, not a new retrieval
algorithm, but (i) a specific layout for a known space whose access shape was previously
wrong, (ii) a conditional complexity statement for the projection, and (iii) a measurement
discipline (equal bytes, equal cache, physical accounting, independent oracle) applied to a
comparison that the literature reports only as throughput. Everything else in the graph is
replication, and is labelled as replication.
