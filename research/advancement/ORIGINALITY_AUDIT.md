# Originality audit

Basis: `research/rounds/round-234/report.md` (full matrix, five questions per family) plus
the measured results of R235–R237. No external implementation was executed; every statement
about a published system is from its paper or official documentation.

## 1. What already exists and is therefore not claimed

| idea | owner | consequence for this sprint |
|---|---|---|
| versioned inverted index with per-version delta lists | He–Yan–Suel 2009; He–Zeng–Suel 2010 | the storage objective is not ours |
| positional index for versioned collections with fragment partitioning | He–Suel 2012 | closest prior art; our layout is a variant in a space they opened |
| partitioning / query-directed block selection under time constraints | He–Suel 2011 | our "block sweep" is a re-derivation |
| compressed differential inverted lists without a version graph | Navarro et al. 2016 | the storage competitor class |
| relative pointers from a reference string | RLZ (Kuruppu–Puglisi–Zobel) | the projection is RLZ-shaped over occurrence sets |
| blocked, independently decodable postings with a terms dictionary | Lucene; PISA block codecs | blocked postings are not new |
| integer codecs (EF, PFor, Stream VByte) | Ottaviano–Venturini; Lemire et al. | not used, not claimed, not beatable here |
| persistent/piece-table/interval-map versioning | persistent data structures | the map is an application, not a new structure |

## 2. What remains, stated at the strength the evidence supports

**(a) A layout claim.** *Term-major anchor slices over one composed monotone interval map per
(document, revision), with term-major absolute exceptions and directory-free arithmetic
blocking, measured against a compact positional control at equal persistent bytes and equal
cache bytes.* Not found in this audit. It is an engineering variant: the space is He–Suel's,
the blocking is Lucene's, the map composition is R219's. What is new is the combination and
the measurement that shows the access shape was the whole difference between "unusable" and
"a trade-off".

**(b) A conditional complexity statement.** The projection costs
`O(a log I + a + e + o)` and is independent of document length, demonstrated at 1000×
length. Related bounds exist for rank/select and for random access into compressed text;
this audit did not find the statement for *occurrence projection through a composed interval
map*, and it is stated conditionally on the monotone-equal-block assumption with the
non-monotone case routed to exceptions.

**(c) A contract formulation with a measured price.** A per-term activation contract of the
form `A(r) ≤ F + α·L(r)`, with the additive term measured (0.9–30.5 kB depending on
isolation) and the storage cost of tightening it measured (2.8% for 16×, 24.5% for 188×).
Not found as a *per-term* contract in the versioned-index literature; per-query decode-cost
budgeting exists.

## 3. What must not be claimed

* No new compression primitive, no new codec, no ratio claim against PISA/Lucene/EF.
* No "up to 10× faster decompression" style claim: the R235 speed-up is relative to R224's
  own arm on the same harness (34× at zero cache, 1.3× at 4 MiB), not against an external
  system.
* No claim that the projection beats the compact positional control on latency at equal
  memory: it does not (1.79× P95 at −19.1% bytes).
* No claim of submodularity, optimality or approximation guarantees for any selection
  procedure (none was implemented).
* No generalization claim beyond two previously examined corpora.
* No claim that dedup, native decoding or joint source/index certification would help: all
  three are untested or measured to be inapplicable here.

## 4. Reviewer-grade summary

If a reviewer asks "what is new here?", the defensible answer is:

> a term-addressable storage layout for a document-shared edit transformation, with an
> explicit per-term activation contract and a measured storage/contract/​latency frontier
> against the strongest compact positional control at equal byte and cache budgets.

If the reviewer asks "is that a contribution or an optimisation?", the honest answer is:
an optimisation with a measurement and a bound, in a space where the published systems
report throughput rather than equal-budget frontiers. The sprint's own per-family data
shows the optimisation is real but bounded: it removes the checkpoint-decode cost entirely
and leaves the per-occurrence projection cost, which is the price of storing 19% fewer
bytes.
