# CDG-ROUTE-001 — Stage A record: the prior-art screen, as ruled

Status: **recorded, not performed.** The screen was run and ruled on by the
consultant before this task began. This file records it, states what it removes
from the claim space, and does not redo it: no new literature search was run for
this record, and no search absence is used as evidence of anything.

## 1. The screen

| work | identifications verified for this record | what the screen found it establishes here |
|---|---|---|
| Kester, Athanassoulis, Idreos, *Access Path Selection in Main-Memory Optimized Data Systems: Should I Scan or Should I Probe?*, SIGMOD 2017, DOI 10.1145/3035918.3064049 | yes — citation and DOI already carried by `research/cdg-cost-002/PRIOR-ART.md`; title and DOI page confirmed | a two-path access decision driven by selectivity and hardware, with a **sloped** break-even rather than a fixed threshold. Cost-based routing between a scan-like and a probe-like path is this paper's subject |
| Zeng et al. 2023, extended version, **section 5.6.2 and Figure 13** | no — recorded as the screen names it; the bibliographic record was **not** re-verified here | the screen assigns it to the same theme: a cost or selectivity driven choice between access alternatives, with the extended version's §5.6.2 and Figure 13 as the specific location |
| *Smooth Scan: robust access path selection without cardinality estimation*, Borovica-Gajic, Idreos, Ailamaki, Scanlon, Binnig, The VLDB Journal 27(4):521–545, 2018, DOI 10.1007/s00778-018-0507-8 | yes — title, venue, pages and DOI confirmed | access-path choice **without** a reliable cardinality estimate, by morphing between the paths as data is observed. The adaptive-access-path theme, and the argument that the decision must cope with a wrong estimate |
| Tolosa and Mallia, *Many are Better than One: Algorithm Selection for Faster Top-K Retrieval*, Information Processing & Management 60(4):103359, 2023, DOI 10.1016/j.ipm.2023.103359 | yes — authors, title, venue, article number and DOI confirmed | per-query **algorithm selection** among retrieval execution strategies, chosen from cheap query-side information. The same structure as this task's routing question, one layer up |
| Lemire, Boytsov, Kurz, *SIMD Compression and the Intersection of Sorted Integers*, Software: Practice and Experience 46(6), 2016, DOI 10.1002/spe.2326 | yes — already carried by `research/cdg-cost-002/PRIOR-ART.md` | block-at-a-time vector decoding of compressed sorted integers at a known cost per integer. It is why a per-block term and a per-fetched-byte term are legitimate inputs to a cost model here |
| Faghih et al. 2026 | no — recorded as the screen names it; the bibliographic record was **not** re-verified here | the screen's most recent entry on the adaptive or cost-informed access theme |

Two entries are recorded without a verified citation. That is deliberate: this
file may not invent a title or a DOI for a work it did not read, and re-running
the screen is out of scope. A reader who needs those two records goes to the
consultant's screen, not to this file.

## 2. What the screen removes from the claim space

The screen is a **gate**, and the gate closed on three themes:

1. **Crossover discovery.** That two access paths cross, and that the crossing is
   a region rather than a point, is established by Kester et al. 2017 and by
   Smooth Scan 2018. A measured crossing at this store is therefore a *record of
   this mechanism*, never a discovery.
2. **Cost-based routing.** Choosing between two paths by evaluating a cost model
   on query and data features is the subject of Kester et al. 2017, of Zeng et
   al. 2023 at §5.6.2, and of Tolosa and Mallia 2023 in retrieval. A router that
   does this is a reimplementation of a published idea at a new store, not a new
   idea.
3. **Adaptive access-path selection.** Choosing per query, from information
   available at query time, and adapting when the estimate is wrong, is Smooth
   Scan 2018 and the Faghih et al. 2026 entry. "Decide per query instead of
   always" is not available as a contribution.

The ruling that follows, and that binds `PROTOCOL.md` §2 and `REPORT.md`:
**no novelty claim is permitted for crossover discovery, cost-based routing or
adaptive access-path selection.** This record may report a measured regret, the
measured cost of the decision, and the region where the decision cost outweighs
the decision. It may not report a new mechanism.

## 3. What remains available to this record

What the screen does **not** settle, and what is therefore the only thing this
record asks:

* whether, **at this store**, cheap pre-traversal features separate the winning
  cells from the losing ones, on measurements that already exist;
* what the decision itself costs, measured on this engine's own caches and
  side-car format, and whether that cost is small against the difference it
  decides, including in the resident-cache regime where the difference is a few
  microseconds;
* whether the byte selectivity that makes a partial read's win predictable is
  itself only reachable by paying a side-car traversal — that is, whether the
  predictable route and the cheap route are the same route.

Those three are measurement questions about one mechanism at one store. They are
not novelty claims, and this record does not make any.

## 4. What this file does not do

* It does not re-run the screen, and it does not search for additional work.
* It does not treat the absence of a screened work as evidence that no such work
  exists.
* It does not claim that the six works are the complete relevant literature. They
  are the screen the work order names.
* It does not restate the two unverified entries' contents.
