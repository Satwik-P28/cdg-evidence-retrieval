# Research campaign register

Dispositions of named campaigns, with the evidence revision they rest on.
Entries marked **provisional** are not certified final results: the evidence or
the review is incomplete. A provisional entry may be corrected or replaced, but
it must not be quoted as a settled result.

## CDG-FB-003 — provisional

**Status: provisional negative result. Independent evidence audit incomplete.**

Evidence revision: `c74eb25ea167a2b351a11a9e9f3189023397a442` (tree
`f91a66af0d844068cefda9cbee3c5cf323684706`), branch
`freebuff/6f1f2d6c0382beb73a39b972`. Reconciliation:
`research/campaigns/freebuff-cdg-003/reconciliation-addendum.md`.

CDG-FB-003: Equivalent-baseline and adaptive representation campaign.
Disposition: Negative against the stated performance target; independent
evidence audit incomplete. Evidence revision: c74eb25. On the measured BIPs
cohort, CDG positional recorded active-scope phrase-count p50 latency of
0.01831 ms and durable storage of 567,606 bytes. Native FTS5 with
Zstd-compressed varint span storage recorded 0.02081 ms and 588,290 bytes. The
observed ratios were approximately 1.14x count speedup and 3.5% lower durable
storage. The joint target of 1.25x speedup and 20% lower storage was not
achieved. The R300 gap control occupied 531,692 bytes and recorded 0.02906 ms
count p50, demonstrating a measured latency/storage trade-off rather than CDG
dominance. The campaign reports substantial compact-representation
storage savings accompanied by increased retrieval and update costs. The
selected adaptive policy did not establish a necessary advantage over a
constant all-compact control. Results are bounded to the evaluated workloads,
implementations and measurement conditions. Sequential arm execution, limited
timing replication, incomplete retained query-level timing observations and
repeated out-of-family evaluation restrict statistical and generalization
claims. No general superiority, algorithmic novelty, prospective confirmation,
external replication or power-loss durability claim is established. Exactness
and migration results remain author-reported pending independent implementation
and execution review.

### Why this entry is provisional

- Hosted CI has not been observed.
- The 174 tests, 100,000 randomized comparisons and 180 oracle checks are
  author-reported; no independent execution exists.
- PEPS and RFCS were evaluated at least three times, twice before the final
  policy was selected. They are repository-disjoint, repeatedly evaluated
  out-of-family results, not prospective confirmation.
- Arms ran sequentially; five blocks per comparison; no interleaved rerun.
- Per-query timing rows for the equivalent-baseline run are unavailable.
- Migration provides integrity binding, not authentication.
- Adaptive cost accounting is partial (selected-policy update overhead, target
  construction and configuration search are not charged to a reported total).

Superseding evidence must be a new revision with new artifacts. This entry must
not be upgraded in place.
