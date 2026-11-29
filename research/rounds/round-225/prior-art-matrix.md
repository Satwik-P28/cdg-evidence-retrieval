# R225 — closest prior art

Scope note: this is a literature-only audit. No upstream code was executed in this round;
no external system is described as reproduced. Retrieval happened in this session against
the sources cited; where a statement is from a paper abstract it is marked as such.

## A. Versioned / temporal inverted indexes

| work | mechanism | relation to this programme |
|---|---|---|
| He, Yan, Suel, *Compact Full-Text Indexing of Versioned Document Collections* (2009) [pdf](https://research.engineering.nyu.edu/~suel/papers/archive.pdf) | per-version delta lists, organisation and compression of the inverted file for versioned collections; experimental comparison on Wikipedia/Internet Archive | establishes the problem and the storage objective this programme measures |
| He, Zeng, Suel, *Improved Index Compression Techniques for Versioned Document Collections* (2010) [pdf](https://research.engineering.nyu.edu/~suel/papers/version.pdf) | bitwise and faster variants for version deltas | the compression-vs-decode-speed tension is theirs, not ours |
| He, Suel, *Faster Temporal Range Queries over Versioned Text* (2011) [pdf](https://research.engineering.nyu.edu/~suel/papers/range.pdf) | index partitioning under time-range constraints; 85M Wikipedia versions | query-directed block selection, measured as throughput; R219-I and R227 block addressing are re-derivations of this idea inside a different archive |
| **He, Suel, *Optimizing Positional Index Structures for Versioned Document Collections* (2012)** [pdf](https://research.engineering.nyu.edu/~suel/papers/frag.pdf) | positional indexes for versioned collections, fragment partitioning, integrated non-positional + positional top-k | **closest prior art to R226**: fragment-based positional deltas with top-k-first evaluation |
| Navarro et al., *Universal Indexes for Highly Repetitive Document Collections* (2016) [arxiv](https://arxiv.org/pdf/1604.08897) | run-length / LZ / grammar compression of *differential* inverted lists; universal (no version graph needed) | the closest storage competitor class; also notes He–Suel's positional scheme partitions documents into fragments |

## B. Repetitive text indexing

| work | mechanism | relation |
|---|---|---|
| Kuruppu, Puglisi, Zobel, *Optimizing Relative Lempel-Ziv* | RLZ: parse target against a reference; relative pointers | theoretical basis for "stable segment copied from an anchor"; our projection is an RLZ-style pointer set restricted to *positions of one term* |
| RLE-BWT / grammar self-indexes (Navarro) | compressed self-indexes over highly repetitive text | out of scope: they answer pattern matching, not BM25 ranking at a historical cutoff, and none of the implementations were available offline here |
| locally consistent / edit-sensitive parsing | stable token segmentation under edits | would make the alignment independent of `difflib` and let segments survive reordering; **not implemented**, and no library was available |

## C. Posting execution and codecs

| work | mechanism | relation |
|---|---|---|
| Ottaviano, Venturini, *Partitioned Elias-Fano Indexes* (SIGIR 2014) [pdf](https://pages.di.unipi.it/rossano/assets/pdf/papers/SIGIR14.pdf) | chunked Elias-Fano with optimised partitioning; random access + compression | the natural codec for the position lists in `ckpt`/`pexc`; not used here (delta-varint + zstd), so no codec claim is made |
| Vigna, *Quasi-succinct indices* (WSDM 2013) | Elias-Fano for postings | as above |
| PISA [docs](https://pisa.readthedocs.io/en/latest/compress_index.html) | reference implementation of EF/Pfor/partitioned layouts, WAND-style traversal | the faithful external control the brief asks for; **not executed** (not vendored, no offline build in this workspace) |
| Plaisance, Kurz, Lemire, *Vectorized VByte Decoding*; Stream VByte; SIMD-BP128 | SIMD integer decoding | R229's profile says decoding is not the bottleneck here (see below), so a faster varint would not move the result |

## D. Incremental computation

| mechanism | relation |
|---|---|
| differential dataflow / incremental view maintenance | "update many term lists from one edit" is exactly a delta-maintenance problem; the shared alignment is a hand-rolled, exact, non-incremental-query version of it |
| persistent data structures, ropes, piece tables, persistent segment trees | the *edit region + halo* view of phrase correction (R228 hypothesis 1) is a piece-table statement; not implemented |
| interval maps | the representation R226 actually uses: a monotone interval map per revision, composed from step maps |

## E. Joint cost optimisation

Facility location / materialised-view selection / cache-aware layout: R219's frontier and
R222's greedy marginal selection are instances. R197–R205 already showed learned selection
over an inferior search space does not help; this round adds no learner.

## Remaining gap (what is actually new here)

Not "relative positions for versioned indexes" (He–Suel 2012), not "delta lists over
versions" (He et al. 2009/2010), not "shared alignment" (R219). The gap this round can
defend is narrower:

> a term-addressable read of a *document-shared* alignment, with absolute term-major
> exceptions and an explicit additive-plus-proportional activation contract, measured
> against the strongest compact positional control at equal byte budgets.

That is an engineering contribution with a measurement, not a new algorithmic primitive.
`FINAL_NOVELTY_MATRIX.md` records it at that strength.
