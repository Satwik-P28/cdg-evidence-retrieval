# FINAL_NOVELTY_MATRIX

| contribution | closest prior art | identical part | differentiated part | strength of claim |
|---|---|---|---|---|
| Historical evidence receipts / transactional source-index consistency (R144, R153) | provenance and audit logs in versioned stores; Git pack integrity | idea that a query result can cite an exact byte range | byte-exact receipt across a *deltified* archive with a reconstruction chain bound | strong (own mechanism, measured, paper-ready) |
| Bounded source reconstruction (R148–R151) | He et al. version-delta indexes; Git packfile deltas | storing a revision as a delta from an anchor | explicit per-query reconstruction contract and admission test | strong |
| Content-quotient indexing (R150) | RLZ / relative pointers (Kuruppu et al.) | "point at a shared reference instead of storing bytes" | quotient over token windows with exact rank preservation | medium (mechanism known, application measured) |
| Temporal TF events (R218) | differential inverted lists (He et al. 2009/2010; Navarro et al. 2016) | per-revision add/remove of postings | event stream as the *only* TF structure with exact historical tf at a cutoff | medium (measured, but no positions) |
| **Stable-segment occurrence projection (R226)** | **He & Suel, positional indexes for versioned collections (SIGIR 2012)** — fragment-based positional deltas; He et al. temporal range partitioning; Navarro et al. differential lists | exploiting a shared edit description to avoid per-occurrence deltas | (a) a *per-query* term-specific read of a document-shared interval map, (b) absolute term-major exceptions instead of per-revision windows, (c) depth-1 composed map, (d) an explicit activation contract | **weak as a primitive, medium as a measured read-shape result**. Relative positions over versions are prior art; do not claim otherwise |
| Bounded, query-addressable index reconstruction (R227) | temporal index partitioning (He & Suel 2011); block-max / skip structures (Ding & Suel) | partition to avoid reading irrelevant data | the additive-plus-proportional contract and the finding that depth bounds do not bound work | medium (conceptual, measured) |
| Compact positional control + corrected equal-budget harness (R219/R224) | standard IR benchmarking practice | equal-memory comparison | the measured reversal of a prior conclusion when charges are fixed | strong as methodology, not as novelty |
| Exclusion/negative results (N30–N50) | — | — | falsified mechanisms with localized causes | strong (this is what a careful reader will trust) |

## Remaining research gap (precise)

> No published versioned positional index reports, for a *shared* edit description, the
> bytes activated per term query, nor the latency cost of a document-level anchor when the
> read is term-specific. This sprint measures both and shows the anchor, not the replay, is
> the binding cost. A format that makes the anchor term-addressable at SQLite page
> granularity is the open problem.

What would make the contribution strong: that format, with the same battery, showing
P95 within 20% of the compact control while keeping ≥15% of the archive. That is the
recommended next paper (`FUTURE_PAPER_OPPORTUNITIES.md`, direction 1).
