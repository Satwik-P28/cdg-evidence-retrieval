# Research campaign register

Dispositions of named campaigns, with the evidence revision they rest on.
Entries marked **provisional** are not certified final results: independent
experimental reproduction is outstanding, or the evidence or review is
incomplete. A provisional entry may be corrected or replaced, but it must not be
quoted as a settled result.

## CDG-FB-003 — accepted bounded negative result (provisional)

CDG-FB-003: Accepted bounded negative result. Status: Provisional negative
result accepted following independent documentation and evidence reconciliation.
Independent experimental reproduction remains outstanding. Evidence revision:
c74eb25ea167a2b351a11a9e9f3189023397a442. Accepted documentation revision:
68470bfda9a8ce08adf08a4b113c5aeb44c9a20a. On the measured frozen BIPs cohort,
CDG positional recorded active-scope phrase-count p50 latency of 0.0183125 ms
and durable storage of 567,606 bytes. Native SQLite FTS5 with Zstd-compressed
varint span storage recorded 0.0208125 ms and 588,290 bytes. The observed CDG
count speedup was approximately 1.137x, with 3.52% lower durable storage. The
stated joint target of 1.25x active-scope phrase-count speed and 20% lower
durable storage was not achieved. Against the R300 gap configuration, CDG
recorded approximately 1.587x faster count latency and 6.75% greater durable
storage. This is an observed latency/storage trade-off, not dominance. Compact
representation reduced storage in the evaluated configurations but increased
active-scope count latency and measured constant-compact update costs. The
selected learned policy did not demonstrate an advantage over the constant
all-compact control under the reported measurement conditions. Adaptive
lifecycle cost accounting remains incomplete. PEPS and RFCS constitute
repository-disjoint, repeatedly evaluated out-of-family results, not untouched
prospective confirmation. Bootstrap intervals are descriptive block-index
resampling results from sequentially executed arms. Independent documentation
review closed R1-B1 through R1-B7 and verified preservation of the committed
measurement artifacts. This acceptance does not certify independent experimental
reproduction, implementation correctness, statistical equivalence, causal
representation advantage, general algorithmic superiority, novelty,
cryptographic authentication or power-loss durability. The campaign is closed as
a bounded negative scientific result. Stronger claims require separately
identified evidence and a new evidence revision. Merge clearance is a separate
engineering decision.

### Records

- Evidence revision: `c74eb25ea167a2b351a11a9e9f3189023397a442` (tree
  `f91a66af0d844068cefda9cbee3c5cf323684706`). It is unchanged by the R2 repair
  and by this register entry.
- Accepted documentation revision:
  `68470bfda9a8ce08adf08a4b113c5aeb44c9a20a`. A later administrative commit
  attaches the review and applies the reviewer's three editorial precision
  points; it changes no measurement artifact.
- Attached independent review:
  `research/campaigns/freebuff-cdg-003/independent-review-r2.md`.
- Reconciliation: `research/campaigns/freebuff-cdg-003/reconciliation-addendum.md`;
  R1 blocker closure: `research/campaigns/freebuff-cdg-003/reconciliation-r2.md`.
- Merge clearance: separate engineering decision, not granted by this entry. No
  merge was made.

### Why this entry is provisional

Independent experimental reproduction remains outstanding. Open items are
independent execution of the 174 tests, an independent randomized oracle
campaign, independent verification of the 180 baseline cases, hosted CI, the
missing per-query baseline timings and oracle records, an untouched prospective
confirmation, controlled replicated measurements, complete adaptive lifecycle
costs, concurrent migration and power-loss behaviour, upstream corpus provenance,
and prior-art novelty clearance.

The documentation review is complete: the reviewer accepted this bounded
negative result at `68470bf`. This entry must not be upgraded in place. Stronger
claims require a new evidence revision.
