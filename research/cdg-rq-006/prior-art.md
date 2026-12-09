# Prior art — CDG-RQ-006

This file lists the results that bear on rank transitions under changing collection statistics,
with the exact statement of each and what it implies. The derivation is in `proofs.md`; the
audit is in `reduction-audit.md`.

**Reading note.** The bibliographic facts below were checked against publisher pages and
abstracts (SIGIR 2007, SIGMOD 2010, VLDB 2007, the 2024 time-travel paper, the kinetic-sorting
line, and the top-k sensitivity paper). The full texts of the Berberich 2007 and SIGMOD 2010
papers were **not** read in this pass. Statements attributed to them are limited to their
abstracts and to what the search excerpts show. That limit is repeated in
`reduction-audit.md` section 6.

## 1. Historical and time-travel BM25

**Berberich, Bedathur, Neumann, Weikum, *A Time Machine for Text Search*, SIGIR 2007,
pp. 519–526, doi:10.1145/1277741.1277831.** Extends the inverted index for temporal search
over versioned collections, with approximate temporal coalescing as a tunable index-size
trade-off, and evaluates on two large real collections.

Implication: historical retrieval where BM25 statistics depend on the archive generation is
published prior art. Our scoring setting is theirs, not new.

**U, Mamoulis, Berberich, Bedathur, *Durable Top-k Search in Document Archives*, SIGMOD 2010.**
Defines durable top-k: the objects that stay in the top-k throughout a query time interval,
where "the order of a document may change if the document is replaced" and different rankings
are "sensitive to the change of documents during the query interval".

Implication: rank changes caused by document replacement with time-dependent statistics are
published, and even the top-k stability question is published. The pairwise reversal count
`I(g, g+1)` is a finer measurement of the same phenomenon, not a new phenomenon.

**Reproducible Hybrid Time-Travel Retrieval in Evolving Corpora, 2024,
arXiv:2411.04051, doi:10.1145/3673791.3698421.** States that when documents are added or
updated, global term statistics change, and "such changes cause different result rankings", so
historical states of corpus statistics must be stored to reproduce ranked lists.

Implication: the causal chain "statistic change -> rank change" is a published observation.

## 2. Score-bound pruning

**WAND (Broder, Carmel, Hershkovich, Soffer, Zobel, ICIP 2003) and MaxScore (Turtle and Flood,
1995; Strohman, Turtle and Croft, CIKM 2005), and later dynamic-pruning variants.** These
methods make safe ranking decisions from per-document score upper bounds and a threshold: a
document can be skipped when its bound cannot beat the current threshold.

Implication: "independent score intervals imply safe pruning decisions" is published and
standard. A bound derived only from per-document score intervals cannot be a contribution.
This is the baseline that the assignment's T4 must beat.

## 3. Parametric and kinetic sorting

**Basch, Guibas, Hershberger, *Data Structures for Mobile Data*, J. Algorithms 31 (1999)
1–28 (SODA 1997).** Introduces kinetic data structures; for kinetic sorting, adjacent items
swap when their keys cross, and each pair is expected to swap `O(1)` times.

**Abam, de Berg, *Kinetic Sorting and Kinetic Convex Hulls*, Computational Geometry 37 (2007)
16–26, doi:10.1016/j.comgeo.2006.02.004.** Proves tight lower bounds for kinetic sorting: with
a subquadratic maintenance cost one cannot obtain any significant speed-up on the time needed
to generate the sorted list, compared to the trivial time, even for linear motions. Their
Theorem 6 states the matching upper bound for `n` points on a line where any pair swaps
`O(1)` times.

Implication: the single-term case of this assignment is an instance of kinetic sorting of keys
that depend on one parameter, with at most one crossing per pair. The total number of order
changes over the whole parameter range is at most `C(n,2)`, and that is tight. A subquadratic
maintenance guarantee is impossible in this model.

**Allowable sequences and arrangements.** The order type of a planar point set under a
rotating direction changes by adjacent transpositions, and every pair exchanges once per half
turn (Goodman and Pollack, *Allowable Sequences and Order Types*, 1993). Sorting points by a
linear functional is the same object.

Implication: the two-term case of this assignment is the projection order of points in `R^2`
under a changing direction, i.e. an allowable sequence, **when the average length does not
change**. When it also changes, the document points move and this reduction does not apply.

## 4. Top-k sensitivity and stability

**Sensitivity index to measure dependence on parameters for rankings and top-k rankings
(2022), PMC9041578.** Proposes a rank sensitivity index for the whole ranking and for top-k
rankings under parameter variation.

Implication: measuring rank sensitivity to parameter change is published. The index is
statistical, not an exact transition characterization, but the question is not new.

## 5. CDG's existing results

**`research/paper/formal-contract.md` section 3 (historical ranking).** For cutoff `c`, the
active revision per article is the maximum generation `<= c`; FTS postings are filtered to the
active set, and the active document count, total token count and phrase document frequencies
are computed on that set, then the declared FTS5 BM25 formula and deterministic tie-breaking
are used. The claim is rebuild-equivalence with an FTS5 index over the active documents, with
the explicit limit that zero observed numerical error is empirical.

**H19-E rank certificate (`research/living-record-rounds-19-25.md`, and the scorer strings in
`experiments/round-119/atomic_receipts.py` and `experiments/round-120/active_rank.py`).** "A
deterministic ranking certificate certifies ordering for a frozen scorer and eligible corpus."
The recorded scorer is
`sqlite-fts5-unicode61-one-column-unweighted-bm25-prefix-k1=1.2-b=.75`.

Implication: CDG already certifies an ordering for a frozen scorer and corpus, and already
defines historical ranking as rebuild-equivalent. A transition certificate is an engineering
extension of these, not a new theorem.

## 6. What was not found

No paper was found that states a pairwise rank-reversal bound for BM25 under a single-document
replacement, or an exact transition characterization in terms of IDF and `Λ`. The quantity
`I(g, g+1)` appears to be unnamed.

That absence does not create a research gap: the structure that controls `I` is one-parameter
kinetic sorting in the single-term case and, when the average length does not change, planar
projection order in the two-term case; both are published, and the trivial bound is attained.
Naming a corollary is not a contribution.
