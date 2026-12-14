# CDG-COST-002 — Stage C prior-art screen

Scope: partial and positional reads in columnar formats, compressed positional
indexes, page-level caching, range reads from object storage, and the known
storage-latency trade-offs. Real references only; each was checked by fetching
the publication or documentation page during this task. A search that finds
nothing is not a novelty certificate, and this screen is a lead list, not a
novelty review.

## 1. Partial and positional access in columnar formats

| work | what it establishes here |
|---|---|
| **Page Index**, Apache Parquet format documentation, parquet-format 2.4.0 (2018), https://parquet.apache.org/docs/file-format/pageindex/ | `ColumnIndex` (per-page min/max) and `OffsetIndex` (page byte offset, size, first row) exist so a reader can skip and seek pages; without them a reader "reads most of the column data from disk". The canonical per-page positional metadata for a compressed file. |
| **ORC specification v1 / Indexes**, Apache ORC, https://orc.apache.org/docs/indexes.html | Three-level index (file, stripe, row group of 10,000 rows). Row-index streams sit at the front of a stripe and are "only loaded when predicate push down is being used or the reader seeks to a particular row". The same mechanism as a side-car, with the same lazy-load contract. |
| **Apache Iceberg table spec**, https://iceberg.apache.org/spec | Manifest lists and manifests carry per-file partition tuples and column metrics; the manifest list "acts as an index over the manifest files", so planning avoids reading every manifest. The layer above the file format that decides whether a byte range is worth fetching. |

## 2. Compressed positional indexes and block access

| work | what it establishes here |
|---|---|
| Ottaviano, Venturini, **Partitioned Elias-Fano Indexes**, SIGIR 2014, DOI 10.1145/2600428.2609615 | Two-level Elias-Fano over monotone doc ids: better compression while keeping query-time efficiency, i.e. O(1) random access into a compressed sequence. The index-side basis for "seek into a compressed list". |
| Ding, Suel, **Faster Top-k Document Retrieval Using Block-Max Indexes**, SIGIR 2011, DOI 10.1145/2009916.2010048 | Posting lists split into compressed blocks with one max-impact value per block, so whole blocks are skipped. The block as the unit of decompression and of skipping. |
| Akritidis, Bozanis, **Positional Data Organization and Compression in Web Inverted Indexes**, DEXA 2012, DOI 10.1007/978-3-642-32600-4_31 | Block-based positional layout with a skip table so a block can be decompressed without touching frequencies or positions of other blocks. Closest prior art to a positional side-car with per-block boundaries. |
| Lemire, Boytsov, Kurz, **SIMD Compression and the Intersection of Sorted Integers**, SPE 46(6), 2016, DOI 10.1002/spe.2326 | Block-at-a-time vector decoding (~0.7 cycles per integer) beats scalar decoding at the same compression ratio. Decoding a block is cheap per integer and the constant is known. |
| Boncz, Zukowski, Nes, **MonetDB/X100: Hyper-Pipelining Query Execution**, CIDR 2005, https://www.cidrdb.org/cidr2005/papers/P19.pdf | Tuple-at-a-time execution is dominated by per-item interpretation overhead; vector size ~1000 is fastest, with degradation past cache. The general reason a per-block term and a per-item term both exist in a cost model. |

## 3. Page-level caching, buffer pools, mmap

| work | what it establishes here |
|---|---|
| Crotty, Leis, Pavlo, **Are You Sure You Want to Use MMAP in Your Database Management System?**, CIDR 2022, https://www.cidrdb.org/cidr2022/papers/p13-crotty.pdf | The OS page cache is not a substitute for a DBMS buffer pool for larger-than-memory data (page-table contention, single-threaded eviction, TLB shootdowns). The partial-read mechanism keeps its own bounded cache for this reason. |
| Leis, Alhomssi, Ziegler, Loeck, Dietrich, **Virtual-Memory Assisted Buffer Management**, SIGMOD 2023 / PACMMOD 1(1), DOI 10.1145/3588687 | A cached page access can take about 1 ns; an uncached one may take milliseconds when the OS must fault it in. The cold/warm gap is about seven orders of magnitude, so the cache state is a first-class cost dimension, not a nuisance. |
| Tan et al., **Choosing A Cloud DBMS: Architectures and Tradeoffs**, PVLDB 12(12), 2019, DOI 10.14778/3352063.3352133 | Cold-versus-warm TPC-H runtimes differ by 1.03× to 1.70× depending on storage tier, and caching from cheap remote storage "is disadvantageous in cold start cases". System-level evidence that the warm/cold split changes conclusions. |

## 4. Range reads from object storage

| work | what it establishes here |
|---|---|
| Durner, Leis, Neumann, **Exploiting Cloud Object Storage for High-Performance Analytics**, PVLDB 16(11), 2023, DOI 10.14778/3611479.3611486 | The measurement paper for the shape of the model: first-byte latency dominates small reads, cost depends on the number of requests rather than bytes, and latency ≈ base + size·per-MiB (about 30 ms + 20 ms/MiB in their setting). |
| Duwe et al., **The Five-Minute Rule for the Cloud: Caching in Analytics Systems**, CIDR 2025, https://vldb.org/cidrdb/papers/2025/p4-duwe.pdf | Break-even thresholds for caching versus re-reading from the object store (about 2 requests/hour latency-oriented, about 7 requests/second throughput-oriented), and that under a 150 ms p99 target smaller requests can be cheaper than larger ones. A published break-even, in requests, not bytes. |
| Kadekodi, Fan, Madan, Gibson, Ganger, **A Case for Packing and Indexing in Cloud File Systems**, HotCloud 2018, https://www.usenix.org/system/files/conference/hotcloud18/hotcloud18-paper-kadekodi.pdf | Argues for downloading only the required bytes of an object to avoid whole-object latency, with per-request pricing. The qualitative range-read-over-whole-object argument, without a per-query crossover measurement. |
| Amazon S3 `GetObject` `Range` header, https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html | The primitive: one byte range per GET. Bounds what any object-store partial read can do. |

## 5. Cost models with a fixed term and a per-byte term, and storage tiers

| work | what it establishes here |
|---|---|
| Lomet, **B-tree Page Size When Caching is Considered**, SIGMOD Record 27(3), 1998, https://sigmodrecord.org/publications/sigmodRecord/9809/pdfs/290593.290598.pdf | The classic `k1/P + k2 + k3·P` access cost with a seek term and a transfer term, minimised at a page size that depends on both. The direct ancestor of the equation in `REPORT.md` §4. |
| Kester, Athanassoulis, Idreos, **Access Path Selection in Main-Memory Optimized Data Systems: Should I Scan or Should I Probe?**, SIGMOD 2017, DOI 10.1145/3035918.3064049 | A rigorous crossover analysis between two access paths, driven by selectivity and hardware latency, with a *sloped* break-even rather than a fixed threshold. The methodology this report borrows. |
| Liu, Salem, **Hybrid Storage Management for Database Systems**, PVLDB 6(8), 2013, https://www.vldb.org/pvldb/vol6/p541-liu.pdf | Measured per-page I/O cost differences between device classes (HDD versus SSD) change the replacement decision. A page's cost is a property of the device, so the read term must be reported per profile. |
| Boncz et al., **SPA: Economical and Workload-Driven Indexing for Data Analytics in the Cloud**, ICDE 2023, DOI 10.1109/ICDE55515.2023.00302 | Index economics: secondary indexes are large, costly to maintain and often avoided, and an index is worth building when its build-plus-store cost is repaid by the query saving. The reuse term ρ in this report's equation is that trade, made explicit. |

## 6. Is the crossover already characterised?

**No, not in the form this work order asks for.** No screened work states a rule
of the form "for this query on this object, reading range [a, b) beats reading
all of it", with cold and warm states, a measured per-term decomposition, and the
selectivity at which the sign flips, for a local content-addressed store.

What the literature does supply, and what this report therefore borrows rather
than claims:

* the **model shape** — a fixed per-access term plus a per-byte term (Lomet 1998),
  and request count rather than bytes as the driver on object stores (Durner et
  al. 2023);
* the **sloped crossover as a method**, not a threshold (Kester et al. 2017);
* **published break-evens** between caching, re-reading and re-requesting (Duwe
  et al. 2025);
* the **machinery** of positional access to compressed blocks (Parquet page
  index, ORC row groups, PEF, block-max, Akritidis and Bozanis);
* the **cache-state magnitudes** that make warm and cold different problems
  (Leis et al. 2023; Tan et al. 2019; Crotty et al. 2022).

The claim narrows accordingly. This record offers a measured crossover **for one
mechanism, one synthetic family, one machine and two profiles**, with every term
of the equation measured rather than inferred, and it offers the decomposition as
the reusable artifact. It does not claim that the crossover point, the constant
shares, or the loss region transfer to another format, another block size,
another filesystem, or an object store. Where a screened work already gives a
number — for example the object-store latency model — this report cites it and
does not recompute it.

Two things could **not** be verified and are therefore not used as evidence: a
single canonical head-to-head for "block-at-a-time beats term-at-a-time" (the
verified components are vector-at-a-time versus tuple-at-a-time, block-max versus
TAAT, and SIMD versus scalar block decoding), and an unrefereed preprint that
would be the nearest explicit per-request treatment, which is excluded for lack
of a verifiable publication record.
