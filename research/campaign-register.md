# Research campaign register

Dispositions of named campaigns, with the evidence revision they rest on.
Entries marked **provisional** are not certified final results: the evidence or
the review is incomplete. A provisional entry may be corrected or replaced, but
it must not be quoted as a settled result.

## CDG-FB-003 — provisional

**Status: provisional negative result. Documentation corrections await
independent review; no independent experimental reproduction.**

Evidence revision: `c74eb25ea167a2b351a11a9e9f3189023397a442` (tree
`f91a66af0d844068cefda9cbee3c5cf323684706`), branch
`freebuff/6f1f2d6c0382beb73a39b972`. Reconciliation:
`research/campaigns/freebuff-cdg-003/reconciliation-addendum.md`; R1 blocker
closure: `research/campaigns/freebuff-cdg-003/reconciliation-r2.md`.

CDG-FB-003: Equivalent-baseline and adaptive representation campaign.
Disposition: negative against the stated performance target; documentation
corrections await independent review. Evidence revision: c74eb25. On the
measured BIPs cohort, CDG positional recorded active-scope phrase-count p50
latency of 0.01831 ms and durable storage of 567,606 bytes. Native FTS5 with
Zstd-compressed varint span storage recorded 0.02081 ms and 588,290 bytes. The
observed ratios were approximately 1.14x count speedup and 3.5% lower durable
storage. The joint target of 1.25x active-scope phrase-count speed and 20% lower
durable storage was not achieved. The R300 gap control occupied 531,692 bytes
and recorded 0.02906 ms count p50, demonstrating a measured latency/storage
trade-off rather than CDG dominance. The campaign reports substantial
compact-representation storage savings accompanied by increased active-scope
phrase-count latency and update costs. The selected adaptive policy did not
demonstrate a reproducible advantage over the constant all-compact control under
the reported measurement conditions. Results are bounded to the evaluated
workloads, implementations and measurement conditions. Sequential arm execution,
limited timing replication, unavailable query-level timing and successful
oracle-check records for the BIPs baseline comparison, and repeated
out-of-family evaluation restrict statistical and generalization claims. No
general superiority, algorithmic novelty, prospective confirmation, external
replication or power-loss durability claim is established. Exactness and
migration results remain author-reported pending independent implementation and
execution review.

### Why this entry is provisional

No hosted CI run has been independently verified for this evidence revision.
There is no independent execution of the tests or oracle checks, and no
single-access prospective confirmation; the confirmation families were
evaluated at least three times, twice before the final policy was selected.
The full list of open items is in
`research/campaigns/freebuff-cdg-003/reconciliation-addendum.md` section 12.

Superseding evidence must be a new revision with new artifacts. This entry must
not be upgraded in place.
