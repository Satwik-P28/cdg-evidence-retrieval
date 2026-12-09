# Prior art for signed discrepancy-region phrase counting

Scope: what already exists for (a) counting pattern occurrences in a revised string, (b) representing the
difference between two similar strings, and (c) aggregating signed weights over occurrence sets. The
question for each family is: does it already answer **exact phrase-count differences for every phrase
length 1..L**, using a **signed** representation restricted to the **affected** region?

Citations below were checked against publisher or preprint pages during Stage 0. Where a claim is not
verified it is marked unverified.

## 1. Dynamic compressed text indexes (one string, insert/delete)

- Salson, Lecroq, Léonard, Mouchard, *A Four-Stage Algorithm for Updating a Burrows–Wheeler Transform*,
  TCS 410(43):4350–4359, 2009, doi:10.1016/j.tcs.2009.07.016. Turns bwt(T) into bwt(T') given the edit
  operations, worst case O(n log n (1 + log σ / log log n)), and reasons explicitly about the limited set
  of *preceding suffixes affected* by an edit. It maintains a BWT; it does not answer counts and has no
  signed representation.
- Salson et al., *Dynamic Extended Suffix Arrays*, JDA 8(2):241–257, 2010, doi:10.1016/j.jda.2009.02.007.
  Same setting, maintains the extended suffix array.
- Prezza, *A Framework of Dynamic Data Structures for String Processing*, SEA 2017,
  doi:10.4230/LIPIcs.SEA.2017.11. An engineering framework of dynamic FM-index components.
- Nishimoto, Tabei, *Dynamic r-index: An Updatable Self-Index in LCP-bounded Time*, arXiv:2504.19482 (2025),
  and *Dynamic Grammar-Compressed Self-Index in δ-Optimal Space*, ESA 2026, doi:10.4230/LIPIcs.ESA.2026.6.
  Update time proportional to the affected LCP range; a single string under edits, not a difference query.
- Bille, Cording, Gørtz, Skjoldjensen, Vildhøj, Vind, *Dynamic Relative Compression, Dynamic Partial Sums,
  and Substring Concatenation*, ISAAC 2016, doi:10.4230/LIPIcs.ISAAC.2016.18. Maintains an RLZ parse of a
  string relative to a static reference, random access only.

None of these answers a *difference of phrase counts*. All of them also index the whole string, so their
space is a function of n, not of the number of affected starts.

## 2. Relative indexes and relative suffix trees

- Farruggia, Gagie, Navarro, Puglisi, Sirén, *Relative Suffix Trees*, The Computer Journal 61(5):773–788,
  2018, doi:10.1093/comjnl/bxx108 (arXiv:1508.02550). Simulates full suffix-tree functionality for
  sequences that are similar to a reference, compressing LCP and differential-LCP arrays with RLZ. It uses
  the "only a limited number of preceding suffixes are affected" reasoning, but it **simulates a suffix
  tree of an individual sequence**: queries are count/locate/parent/child/LCA on one sequence, not the
  difference between two sequences.
- Kuruppu, Puglisi, Zobel, *Relative Lempel-Ziv Compression of Genomes for Large-Scale Storage and
  Retrieval*, SPIRE 2010, doi:10.1007/978-3-642-16321-0_20. Base compression scheme for the above.

Closest structural relative: a relative suffix tree over the *whole* revised string. The proposed
structure is not that: it is built only over the discrepancy support and carries signs instead of
sequence labels.

## 3. Universal / grammar / LZ / run-length indexes for repetitive collections

- Kärkkäinen, Ukkonen, *Lempel-Ziv parsing and sublinear-size index structures for string matching*, WSP
  1996. First LZ-based index (unverified page numbers).
- Claude, Navarro, *Self-Indexed Grammar-Based Compression*, Fundamenta Informaticae 111(3):313–337, 2011.
- Gagie, Navarro, Prezza, *Fully Functional Suffix Trees and Optimal Text Searching in BWT-Runs Bounded
  Space*, J. ACM 67(1):2, 2020, doi:10.1145/3375890. The r-index: O(r) space, count in O(m log log n),
  optimal O(m) with slightly more space.
- Navarro, Prezza, *Universal Compressed Text Indexing*, TCS 762:41–50, 2019, doi:10.1016/j.tcs.2018.09.007.
- Christiansen, Ettienne, Kociumaka, Navarro, Prezza, *Optimal-Time Dictionary-Compressed Indexes*,
  arXiv:1811.12779 (ACM TALG 2021).
- Kociumaka, Navarro, Prezza, *Towards a Definitive Measure of Repetitiveness*, LATIN 2020,
  arXiv:1910.02151, for the δ measure.

These compress a *collection* and answer count/locate. None has a difference mode, a sign, or a contract
restricted to changed starts.

## 4. Document listing and document retrieval, including repetitive and versioned collections

- Muthukrishnan, *Efficient Algorithms for Document Retrieval Problems*, SODA 2002: document listing in
  O(m + docc) (DOI and page numbers unverified).
- Sadakane, *Succinct data structures for flexible text retrieval systems*, JDA 5(1):12–22, 2007,
  doi:10.1016/j.jda.2006.03.011: listing, ranking, and document counting in O(1) after 2n + o(n) bits.
- Hon, Shah, Vitter, *Space-Efficient Framework for Top-k String Retrieval Problems*, FOCS 2009,
  doi:10.1109/FOCS.2009.19.
- Gagie, Navarro, Puglisi, Sirén, *Document retrieval on repetitive string collections*, Information
  Retrieval Journal, 2017, arXiv:1605.09362.
- **Navarro, *Document Listing on Repetitive Collections with Guaranteed Performance*, CPM 2017,
  doi:10.4230/LIPIcs.CPM.2017.4 (TCS 2018).** This is the closest prior art found. It is parameterized by
  the number of differences s from a base string: O((n lg σ + s lg² N) lg D) bits. But it answers
  *document listing* over a collection of near-copies, and the differences are stored as a grammar plus
  document lists. There is no sign, no per-phrase-length count, and no discrepancy-only suffix structure.
- Versioned IR deltas: Zhang, Suel, *Efficient search in large textual collections with redundancy*, WWW
  2007, doi:10.1145/1242572.1242628 (index the newest version, add delta postings backwards); Zhang, Suel,
  *Improved index compression techniques for versioned document collections*, CIKM 2010,
  doi:10.1145/1871437.1871594; Berberich et al., *FluxCapacitor: Efficient Time-Travel Text Search*, VLDB
  2007 (temporal coalescing, lossy); Anand et al., *Index maintenance for time-travel text search*, SIGIR
  2012, doi:10.1145/2348283.2348318. These are term-level and document-level, and the coalescing one is
  approximate.

## 5. Differential and incremental inverted indexes

- Severance, Lohman, *Differential files: their application to the maintenance of large databases*, ACM
  TODS 1(3):256–267, 1976, doi:10.1145/320473.320484. Static reference plus physically localized
  modifications. This is the origin of the "reference plus delta" idea; it has no substring content.
- Tomasic, Garcia-Molina, Shoens, *Incremental Updates of Inverted Lists for Text Document Retrieval*,
  SIGMOD 1994, doi:10.1145/191839.191896; Brown, Callan, Croft, *Fast Incremental Indexing for Full-Text
  Information Retrieval*, VLDB 1994. Term-level list maintenance.
- Zobel, Moffat, *Inverted files for text search engines*, ACM Computing Surveys 38(2):6, 2006,
  doi:10.1145/1132956.1132959. Surveys gap/delta posting compression and update strategies.
- Claude, Fariña, Martínez-Prieto, Navarro, *Universal Indexes for Highly Repetitive Document Collections*,
  Information Systems 61:1–23, 2016, doi:10.1016/j.is.2016.04.002. Compresses **differential inverted
  lists** with run-length/LZ/grammar for near-copy collections. This is the closest prior art on the
  "differential representation" axis, but the unit is a document's posting list, not a bounded-length
  phrase count, and there is no common alignment and no sign.
- No paper was found that indexes the difference of n-gram or phrase occurrence counts between two related
  strings. The nearest real work is k-mer set algebra (union/intersection/**difference** of k-mer lists,
  e.g. GenomeTester4 GListCompare, coloured de Bruijn / SBWT indexes): fixed k, per-k-mer reporting, not
  bounded-length phrase counts.

## 6. Weighted aggregation over occurrence sets

Summing a per-position weight over endpos sets by propagating through suffix links is textbook. The
canonical statement is the standard suffix-automaton occurrence-count construction (initialize cnt = 1 per
non-clone state, then add cnt[v] into cnt[link(v)] in decreasing len order), and the
weighted variant is the same linear propagation. The academic counterpart in the distinct-items setting is
Sadakane's document counting, which is a weighted/subtractive aggregation over suffix-tree subtrees. **This
machinery is prior art and is not claimed.**

## What the proposed algorithm claims, and what it does not

Not claimed: a suffix automaton, a weighted endpos aggregation, a signed prefix trie, a dynamic compressed
text index, a relative suffix tree, a new compression algorithm, superiority over compressed self-indexes,
or that the alignment (maximal equal runs) is new.

Proposed as the distinction: the correction is a *signed multiset over maximal affected-start intervals*,
built from the alignment complement, each interval consolidated into one token slice plus one signed tail
slice, so that (i) the surviving correction text holds `S <= 3A + 4(L-1)` symbols rather than `A·L`
per-context symbols, (ii) validity of an offset is carried by a subtractive tail pair instead of a
per-context length or marker, and (iii) cancellation is applied to interval blocks before any query is
evaluated. The avoided computational operation, relative to a conventional signed trie or signed n-gram
dictionary, is *per-start context materialization, insertion and validity bookkeeping*.

Correction B5 applies to (i): the surviving-symbol count is a representation-size statement, and the
recorded arm counters behind it are not a common measure of construction work. The per-context arms still
do their own insertion, comparison and copying work, and this campaign does not present the 83.0% figure
as a reduction in total construction work.

## Stage 0 comparison verdict: provisional

No cited work provides a signed discrepancy-region structure for exact phrase-count differences, so no
cited work was found to be equivalent to the proposed mechanism. That is a statement about what this
search found, not a proof of algorithmic novelty (correction B8). The Stage 0 gate is therefore recorded
as **PROVISIONAL**, never as passed:

- Absence of an identical published contract is not proof that none exists. The search covered six
  families and the closest prior art named above, not the whole literature.
- Every component of the mechanism is prior art: the alignment (maximal equal runs), subtractive counting
  of valid offsets, and weighted suffix-link aggregation. The proposed contribution is their combination
  over a signed, restricted support for one contract, and that is the most this document claims.
- The closest structural prior art named here (Navarro's difference-parameterized document listing, and
  differential inverted lists over near-copy collections) is close enough that a future reader could
  argue for equivalence. The campaign does not settle that question.

Two residual risks are recorded, because they decide the later gates and must not be discovered after the
measurement:

1. A path-compressed signed trie over the same affected contexts (arm E2) is the strongest conventional
   representation and may be *smaller in serialized bytes* than a weighted suffix automaton, even though it
   touches Θ(A·L) symbols to build. Arm E2 exists for exactly this reason.
2. Phrase-count-only queries over a small correction text are cheap to answer by direct scanning at C
   speed, which is arm C. If C wins the amortized comparison, the honest conclusion is that the prefix
   structure does not pay for itself at 128 queries on documents of at most 16,384 tokens.
