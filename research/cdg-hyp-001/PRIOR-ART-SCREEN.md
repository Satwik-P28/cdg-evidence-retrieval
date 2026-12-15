# CDG-HYP-001 — prior-art and feasibility screen

Status: **screen only.** Zero spend. No implementation. No code, test, frozen
record or maintenance-state change. This is the only new file. Branch
`research/cdg-hyp-001`, based on `main` at `b33f6e1`.

Closed records are preserved and are not reopened: CDG-COLD-001, CDG-FB-003,
CDG-ROUTE-001, CDG-LOOKUP-001, CDG-PRUNE-001 and RM-09. The programme decision
in `docs/consolidation/research-index.md` remains in force: discovery is stopped,
and maintenance and reproducibility continue.

Sources below were checked against publisher, DOI or full-text pages on
2026-12-15. A failed search is not used as evidence of a gap. Each verdict rests
on the cited mechanism matching the proposed mechanism.

## Result

| Direction | Verdict | Reason in one line |
| --- | --- | --- |
| 1. Joint compression and retrieval representations | **KILLED BY PRIOR ART** | Compressed self-indexes already combine the text and the index in one representation. |
| 2. Information-theoretic storage bounds with exact verification | **NO PLAUSIBLE ADVANTAGE OVER ESTABLISHED ALTERNATIVES** | Lossless coding and correlated-source bounds are established, and exact verification adds only hash-commitment overhead. |
| 3. Query-dependent decoding | **KILLED BY PRIOR ART** | Lazy decompression, late materialization and block skipping are old and already measured at this store. |
| 4. Evidence-specific data layouts | **KILLED BY PRIOR ART** | Workload-driven co-access layouts are published, and CDG's own co-access headroom is about zero. |
| 5. Amortized indexing across repeated workloads | **KILLED BY PRIOR ART** | Workload-driven, adaptive and incremental indexing are established, including for immutable cloud data. |

## 1. Joint compression and retrieval representations

**Verdict: KILLED BY PRIOR ART.**

**Strongest prior art.** Ferragina and Manzini (2000) introduced the FM-index, a
compressed self-index whose space is tied to the text entropy and which supports
substring search and extraction of text portions from the index alone
[1]. Navarro and Mäkinen (2007) survey self-indexes that replace the text while
supporting search and reproduction of any text portion [2]. Zobel and Moffat
(2006) cover compressed inverted indexes and their query-evaluation trade-offs
[3]. A self-index is therefore a single representation that serves both storage
and retrieval; the idea is not new.

**Is there a defensible gap?** No algorithmic gap. A narrow engineering residue
exists: the cited self-index work was not designed for generation-bound evidence
receipts and immutable versions. That is an application contract layered on a
known representation. CDG evidence also constrains any custom joint format: the
external positional codec in R112 was 59.36% larger on QASPER and 68.73% larger
on SciFact than native FTS5, and the bounded-anchor archive in R129/R130 was only
1.3–1.4% smaller than its strongest matching depth-1 arm
(`docs/consolidation/research-index.md` §3).

**Falsifiable hypothesis.** A single joint representation over one pinned
generation preserves exact per-revision counts, ranked and phrase queries, exact
byte-span reconstruction and generation-bound receipts, while using at least 10%
fewer complete archive bytes at equal or lower cold query cost than FTS5 plus
Zstandard frames.

**Cheapest first test that kills it.** Before any prototype, check the operation
set on paper: if per-revision scoring and historical generation semantics need
extra metadata that cancels the joint storage saving, the hypothesis fails. If a
test is later authorized, use one pinned generation and measure complete archive
bytes and one cold count-and-extract query; stop unless both the 10% storage
threshold and the exactness checks pass.

## 2. Information-theoretic storage bounds with exact verification

**Verdict: NO PLAUSIBLE ADVANTAGE OVER ESTABLISHED ALTERNATIVES.**

**Strongest prior art.** Shannon (1948) gives the lossless source-coding bound:
a faithful reproduction needs at least the source entropy, plus redundancy that
can vanish only asymptotically [4]. Slepian and Wolf (1973) extend the lossless
bound to correlated sources and show that joint reproduction is limited by
joint entropy [5]. Merkle (1988) gives hash-tree commitments that verify blocks
against a short root [6]. Charikar et al. (2005) show that finding the smallest
grammar description is hard to approximate, which limits any claim of a
computable exact minimum description [7].

**Is there a defensible gap?** No defensible gap that yields an algorithm. Exact
byte verification does not create a new coding regime: an archive that must
reproduce the evidence still needs at least the entropy of those bytes, and a
hash tree adds verification metadata without changing that bound. A tighter
bound for a restricted random-access or verification model would be a theorem,
not an algorithm that beats an established alternative. Under CDG's standard,
that is not a candidate for implementation.

**Falsifiable hypothesis.** For a specified source distribution, every archive
that supports exact verification of any byte span needs at least `H(source) + δ`
bits, where `δ > 0` is a verification cost large enough to change codec choice.

**Cheapest first test that kills it.** Instantiate a small finite source model,
compute its entropy and the smallest hash-tree commitment, and compare the gap
to the overhead already paid by the current archive. If the verification term is
negligible, or a self-index already approaches the bound, the hypothesis has no
practical consequence and stops.

## 3. Query-dependent decoding

**Verdict: KILLED BY PRIOR ART.**

**Strongest prior art.** Graefe and Shapiro (1991) propose keeping data
compressed and decompressing only when necessary [8]. Abadi et al. (2007) show
late materialization in a column store: decode only the columns and tuples a
query reaches [9]. Zukowski et al. (2006) provide block-wise compressed formats
with random access, decompressed at query time [10]. Ding and Suel (2011) skip
compressed posting blocks using per-block maxima [11]. Query-dependent decoding
is therefore a family of published mechanisms, not an open direction.

**Is there a defensible gap?** No. The CDG-specific version is already recorded:
CDG-COLD-001 uses a manifest-bound side-car to fetch verified posting blocks on
the cold path; it records the cold-path gain, the warm-path cost and the partial
verification limit. CDG-ROUTE-001 measures the cost of deciding between reads
and finds that the cheap decision consumes 51.8% of the gross saving against
always-partial, so the frozen rule gives `NEGATIVE-BASELINE`. Reopening either
record is out of scope. The exact-verification twist narrows the contract; it
does not add a new decoding algorithm.

**Falsifiable hypothesis.** A decoder that chooses per query which compressed
substreams to read and decode lowers end-to-end cold latency by at least 20%
against fixed block decoding, at equal archive bytes, equal exact answers and
equal verification strength.

**Cheapest first test that kills it.** Use the already measured split between
parse work, byte-read work and decision cost. If the saved parse work is smaller
than the added index lookup plus decision cost, including in the warm state,
stop without writing a decoder. The existing records already make this test
unfavourable on the measured profile.

## 4. Evidence-specific data layouts

**Verdict: KILLED BY PRIOR ART.**

**Strongest prior art.** Ailamaki et al. (2001) introduce PAX, which groups
attribute values within a page for cache locality [12]. Abadi et al. (2008)
measure when column and row layouts help and show that layout must be matched by
execution [13]. Curino et al. (2010) build a workload-driven partitioner from a
graph whose edges join tuples accessed by the same transaction [14]. Idreos et
al. (2007) reorganize data in response to query access through database cracking
[15]. Co-access-driven placement is therefore prior art.

**Is there a defensible gap?** No. The closest CDG evidence is R156 (Phase 0.1):
matched-format arm B has 10.042701% modeled headroom, but co-access contributes
0.003203 percentage points, nonzero on 2 of 1,000 instances; native-format arm C
has 3.0114% headroom and exactly zero incremental co-access. The falsification
gate did not pass (`docs/consolidation/research-index.md` §3). A byte-span layout
specific to evidence is an engineering variant of layout grouping, and the
measured co-access effect at this store is negligible.

**Falsifiable hypothesis.** A layout selected from held-out query co-access
statistics reduces complete archive bytes or cold bytes read by at least 5% over
stable-hash grouping, at equal exactness, equal metadata bytes and equal query
cost.

**Cheapest first test that kills it.** Compute the maximum possible co-access
saving from the existing R156 headroom table and query-pair counts. If the upper
bound is below 5%, or the measured co-access contribution is within noise of
zero, kill the direction without building a layout.

## 5. Amortized indexing across repeated retrieval workloads

**Verdict: KILLED BY PRIOR ART.**

**Strongest prior art.** Chaudhuri and Narasayya (1997) select indexes for a
query workload by estimated cost [16]. Agrawal et al. (2006) treat the workload
as a sequence and account for the cost of changing the physical design [17].
Idreos et al. (2007) build indexes incrementally as a side effect of queries [15].
Lester et al. (2006) compare in-place, re-merge and rebuild strategies for online
inverted-index maintenance [18]. Boncz et al. (2023) present SPA, an economical
workload-driven indexer for immutable copy-on-write data that tracks maintenance
cost and benefit and builds indexes incrementally [19]. Amortizing index work
over repeated queries is established in both databases and IR.

**Is there a defensible gap?** No. CDG already has immutable index segments,
generation-keyed result caching and an existing repeated-query path; the
programme has already measured its storage and latency limits in R112, R129,
R130, R151 and R153. CDG-FB-003 also found that an adaptive policy selected no
better than the constant compact control on its evaluated configurations. The
remaining question would be a policy or budget trade at this store, not a new
algorithmic contribution.

**Falsifiable hypothesis.** An adaptive amortized-index policy reduces total
cost across a repeated workload - build, updates, queries and retained storage -
by at least 10% against a static FTS5 build and a simple append-only index, with
the selector cost included and exact answers preserved.

**Cheapest first test that kills it.** Replay one existing workload trace and
compute cumulative cost against the break-even query count. If the policy needs
more repetitions than the observed workload provides, or loses to the simpler
incremental index once build, storage and selection are charged, kill it before
implementation.

## References

1. P. Ferragina, G. Manzini. "Opportunistic data structures with applications."
   FOCS 2000, pp. 390–398. DOI: 10.1109/SFCS.2000.892127.
2. G. Navarro, V. Mäkinen. "Compressed full-text indexes." ACM Computing Surveys
   39(1), Article 2, 2007. DOI: 10.1145/1216370.1216372.
3. J. Zobel, A. Moffat. "Inverted files for text search engines." ACM Computing
   Surveys 38(2), Article 6, 2006. DOI: 10.1145/1132956.1132959.
4. C. E. Shannon. "A mathematical theory of communication." Bell System
   Technical Journal 27(3):379–423, 1948. DOI: 10.1002/j.1538-7305.1948.tb01338.x.
5. D. Slepian, J. K. Wolf. "Noiseless coding of correlated information sources."
   IEEE Transactions on Information Theory 19(4):471–480, 1973.
   DOI: 10.1109/TIT.1973.1055037.
6. R. C. Merkle. "A digital signature based on a conventional encryption
   function." CRYPTO 1987, LNCS 293, pp. 369–378 (1988).
   DOI: 10.1007/3-540-48184-2_32.
7. M. Charikar et al. "The smallest grammar problem." IEEE Transactions on
   Information Theory 51(7):2554–2576, 2005. DOI: 10.1109/TIT.2005.850116.
8. G. Graefe, L. D. Shapiro. "Data compression and database performance."
   ACM/IEEE Symposium on Applied Computing, 1991, pp. 22–27.
   DOI: 10.1109/SOAC.1991.143840.
9. D. J. Abadi, D. S. Myers, D. J. DeWitt, S. R. Madden. "Materialization
   strategies in a column-oriented DBMS." ICDE 2007, pp. 466–475.
   DOI: 10.1109/ICDE.2007.367892.
10. M. Zukowski, S. Héman, N. Nes, P. Boncz. "Super-scalar RAM-CPU cache
    compression." ICDE 2006, p. 59. DOI: 10.1109/ICDE.2006.150.
11. S. Ding, T. Suel. "Faster top-k document retrieval using block-max indexes."
    SIGIR 2011. DOI: 10.1145/2009916.2010048.
12. A. Ailamaki, D. J. DeWitt, M. D. Hill, M. Skounakis. "Weaving relations for
    cache performance." VLDB 2001, pp. 169–180.
    https://www.vldb.org/conf/2001/P169.pdf
13. D. J. Abadi, S. R. Madden, N. Hachem. "Column-stores vs. row-stores: how
    different are they really?" SIGMOD 2008, pp. 967–980.
    DOI: 10.1145/1376616.1376712.
14. C. Curino, E. Jones, Y. Zhang, S. Madden. "Schism: a workload-driven approach
    to database replication and partitioning." PVLDB 3(1–2):48–57, 2010.
    DOI: 10.14778/1920841.1920853.
15. S. Idreos, M. L. Kersten, S. Manegold. "Database cracking." CIDR 2007,
    pp. 68–78. https://www.cidrdb.org/cidr2007/papers/cidr07p07.pdf
16. S. Chaudhuri, V. R. Narasayya. "An efficient cost-driven index selection tool
    for Microsoft SQL Server." VLDB 1997, pp. 146–155.
    https://www.vldb.org/conf/1997/P146.PDF
17. S. Agrawal, E. Chu, V. Narasayya. "Automatic physical design tuning: workload
    as a sequence." SIGMOD 2006, pp. 683–694. DOI: 10.1145/1142473.1142549.
18. N. Lester, J. Zobel, H. Williams. "Efficient online index maintenance for
    contiguous inverted lists." Information Processing & Management
    42(4):916–933, 2006. DOI: 10.1016/j.ipm.2005.09.005.
19. P. Boncz et al. "SPA: Economical and workload-driven indexing for data
    analytics in the cloud." ICDE 2023, pp. 3740–3746.
    DOI: 10.1109/ICDE55515.2023.00302.

## Decision

No direction deserves a bounded zero-cost development probe. Four directions are
killed by established prior art, and the information-theoretic direction cannot
beat an established alternative because it can only bound one. CDG stays in
maintenance, with the existing negative records and the maintenance plan
unchanged.
