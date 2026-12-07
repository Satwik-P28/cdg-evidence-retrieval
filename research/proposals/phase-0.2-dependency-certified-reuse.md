# Phase 0.2 proposal: dependency-certified reuse across revision boundaries

**Status: proposal only. Nothing here is implemented, benchmarked or claimed.** This document exists because the plan says to stop after the Phase 0.1 PR and prepare a research proposal; no code for Phase 0.2 has been written, and none should be written until this gate is reviewed.

**What this proposal is not.** It is not a rescue of the Phase 0.1 co-access layout hypothesis. That hypothesis is rejected ([R156 report](../../research/rounds/round-156/report.md)), its stated mechanism measured at zero incremental value, and no variant of it is proposed here. Phase 0.2 attacks a different quantity: whether *reuse across a revision boundary* can be made both cheaper and auditable, which Phase 0.1 deliberately did not model (it credited no cross-query caching at all).

---

## 1. What Phase 0.1 leaves on the table, precisely

Phase 0.1 established three things that bound this proposal:

1. **Layout headroom is a storage/read exchange rate, not structure.** Everything the joint oracle found was reproducible by a fixed frame-size policy. Any successor must therefore measure a quantity that a fixed policy cannot obtain.
2. **Read cost was deliberately uncached.** `J` charges every frame read once per query; `protocol.json` records that cross-query frame reuse is *not* credited, so `C` is an upper bound on a caching system's cost. The repository's own `cdg/engine.py` does have in-process caches, but its stated scope is single-process: *"No multi-writer, distributed or cross-process cache coherence is claimed."*
3. **Deployable arms lose to under-acquisition long before they lose on cost.** The R34 arms recovered a complete witness on 0.2-12% of queries. A reuse mechanism that is correct but only fires on exact repeats would be a similar kind of non-result, so reuse *volume* must be a measured workload property, not an assumption.

## 2. Capability inventory (what already exists in this repository)

This is the honest starting point. Phase 0.2 must add something these do not already do, or it should not start.

| Mechanism | Where | What it already gives | What it does not give |
| --- | --- | --- | --- |
| Revision-addressed occurrence structures | `cdg/temporal.py` (`rev_to_ref`, `token_id_at`), `cdg/posting` layer | Postings resolvable at a specific `(document, revision)`; a revision id invalidates by construction | No partial validity: a revision bump discards derived state wholesale, even if 99% of it is unchanged |
| Content-addressed frame pack | `cdg/compressed_store.py` | Deduplication of identical frames; CDC boundaries; exact byte accounting validated against a materialised store | Sharing only on **exact** content hash; one changed byte in a paragraph loses the frame |
| In-process caches | `cdg/engine.py` (`_frame_cache`, `_shared_cache`, `_query_cache` with byte-bounded LRU, `_endpoint_prepared_cache`, `_reference_occurrence_cache`) | Real, measured amortisation inside one process, with byte-bounded eviction | No persistence, no cross-process validity, no provenance: nothing states *why* an entry may be reused or what it depends on |
| Durable receipts | `cdg/receipts.py`, R134 work | Auditable record of what a computation did | Records completed work; does not certify that a *reused* artifact is still valid for a new revision |
| Prepared/interned endpoints | `scripts/benchmark_prepared_endpoint.py`, `scripts/benchmark_interned_projection.py`, `tune_remote_gap_cursor.py` | Measured cost of prepared endpoint construction and interning | Measurement scripts, not a reuse mechanism; no dependency tracking |
| Subtree projection | `scripts/subtree_projection_experiment.py` | Measured projection cost for subtree-shaped queries | Per-run; no reuse across revisions |
| Temporal/fragment work | `experiments/round-121/temporal_postings.py`, `round-125/fragment_index.py`, `round-126/boundary_counts.py`, `round-120/active_rank.py` | Fragment-level and boundary-count structures; temporal posting experiments | No certificate tying a fragment to the revision state it was derived from |

The gap is consistent across the table: **the repository can reuse within a process and can invalidate by revision id, but it cannot say, verifiably, "this derived artifact is still valid for revision r+1 because these specific inputs are unchanged."** Every mechanism available today forces the conservative choice — recompute — as soon as a revision changes.

## 3. Prior art: what is already occupied

Researched for this proposal; the point of listing it is to narrow the claim to something defensible.

| Area | Representative work | Already established |
| --- | --- | --- |
| Incremental view maintenance | Gupta/Mumick/Subrahmanian DRed; DBToaster | Delta rules for maintaining derived relations under updates; exact maintenance is standard |
| Self-adjusting computation | Acar; Adapton | Change propagation with dependency graphs, including demand-driven variants; memoisation keyed on input identity |
| Incremental dataflow | Differential dataflow (CIDR 2013); Shared Arrangements (PVLDB 2020) | Collections as differences; arrangements shared across computations with compaction |
| Temporal / dynamic indexing | He & Suel (SIGIR 2011, 2012); Anand et al. (SIGIR 2012); FluxCapacitor; Ferragina (1997); Chan/Hon/Lam/Sadakane | Index maintenance under insert/delete; merging policies; the read/update trade-off is thoroughly mapped |
| Repetitive / self-indexing | RLCSA; LZ-index; grammar-compressed indexes | Reuse of repeated structure for storage, not for revision-scoped validity |
| IR result caching | Blanco et al. (SIGIR 2010); Alici et al. (SIGIR 2011) | Result and posting-list caching with static/dynamic admission policies |
| Build-system caching | Bazel, Nix, ccache; "Build Systems à la Carte" | Content-addressed reuse with dependency hashing; the closest existing analogue to certified reuse |
| Authenticated data structures | Goodrich et al.; vSQL; Chiesa-Tromer | Verifiable computation and proofs of correctness for outsourced results |

**Honest assessment: "incremental reuse" is not novel and cannot be the claim.** Nor is "hash the dependencies and reuse if unchanged" — that is ccache/Bazel, and Adapton's memoisation is a formal version of it. The only claim with a plausible gap is narrower:

> Certifying *why* a derived artifact remains valid across a revision boundary — a compact, checkable dependency witness that costs sublinear bytes to verify relative to the artifact it licenses — and showing that the certificate's cost is repaid by avoided recomputation on revision-stream workloads.

Authenticated data structures prove a *server's answer* is correct given a commitment; IVM and Adapton assume the dependency graph is trusted and in memory; build caches assume the build is deterministic and trusted. None of them prices a *verification* step inside the objective, which is exactly where a negative result is plausible: verification can easily cost more than recomputation for small artifacts. **That risk is the reason this is a proposal with a gate and not an implementation.**

## 4. Differentiated hypothesis

**H0.2:** On workloads where queries are re-issued against a corpus undergoing bounded revision deltas, reusing derived query state across revisions under a dependency certificate reduces total modelled work — recomputation avoided, plus delta application, plus certificate generation and verification — by **at least 15% net**, relative to recomputing from scratch, on **at least two of three** workload families; and this reduction is not obtained by an uncertified cache of equal reuse volume.

Three parts must hold together, and each is separately falsifiable:

- **H0.2a (magnitude):** net win ≥ 15% on ≥ 2 families.
- **H0.2b (attribution):** the certified arm beats the *uncertified* arm of identical reuse volume — otherwise the win is reuse, and reuse is prior art.
- **H0.2c (cost):** verification bytes per licensed artifact stay below the recomputation bytes they avoid, at realistic delta rates.

## 5. Required experiment before any implementation

One metric, declared before the run, in declared units of compressed bytes plus a declared operation charge (the same accounting discipline as Phase 0.1, which validated modelled storage against a materialised store to 0 mismatches).

```
net_reuse_headroom(W) = (W_recompute - W_certified_reuse) / W_recompute

W_recompute       = sum over queries of build_cost(q, r)            # full rebuild at each revision
W_certified_reuse = sum over queries of [ apply_delta(q, r-1, r)
                                        + cert_gen(q, r-1→r)
                                        + verify(q, r) ]
                  + lambda_cert * cert_bytes
W_uncertified     = same as above without cert_gen/verify, trusting the cache
```

`net_reuse_headroom` is an improvement under an explicitly declared exchange rate between stored certificate bytes, verification work and recomputation — **not** a latency claim, in the same sense as Phase 0.1's H. The required output table, one row per cell:

| Column | Meaning |
| --- | --- |
| `family` | workload family (§6) |
| `revision_delta_rate` | fraction of corpus bytes changed per revision |
| `query_reuse_rate` | fraction of queries whose derived state is reusable |
| `W_recompute` | denominator |
| `W_uncertified` | reuse volume held constant, no certificate |
| `W_certified_reuse` | treatment |
| `verify_bytes` | cost of checking certificates |
| `cert_bytes` | certificate storage, charged at `lambda_cert` |
| `net_reuse_headroom` | the headline quantity |
| `deployable` | whether the row used only observable information |

## 6. Workload classes and negative controls

| Class | Construction | Expectation |
| --- | --- | --- |
| **W1 append-only stream** | New documents and appended sections; no rewrites | Favourable: deltas are additive, reuse should be maximal |
| **W2 localised revision** | Real scientific-paper revision patterns — paragraphs edited in place, sections reordered locally | The realistic case; the one that must carry the result |
| **W3 adversarial rewrite** | Substantial paraphrase/reordering of the same content | Must show ≈ 0 or negative; if it shows a gain, the metric is broken |

Negative controls, all declared before the run:

- **N1 no-delta:** `revision_delta_rate = 1` (everything changes). Certified reuse must not beat recompute; a gain here means the accounting is wrong.
- **N2 no-reuse:** queries never repeat and derived state is never reusable. `net_reuse_headroom` must be ≈ 0, never positive.
- **N3 wrong-provenance plan:** identical reuse *volume* but a deliberately corrupted dependency mapping. Must produce a large negative and must be *caught* by verification; if verification passes it, H0.2c is void.

## 7. Controls A-F (arm structure)

| Arm | Description | Role |
| --- | --- | --- |
| **A** | Recompute from scratch at every revision | Denominator; also the incumbent |
| **B** | Content-hash-only cache (exact repeat only), no dependency tracking | The prior-art incumbent a reviewer will demand |
| **C** | Reuse of equal volume, no certificate, trusting the cache | Isolates the certificate's cost — H0.2b |
| **D** | Certified reuse: dependency witness + verification | The treatment |
| **E** | Shuffled-provenance reuse of identical volume | Negative control; must not show a gain |
| **F** | Gold-informed oracle reuse plan (knows exactly what is reusable) | Upper bound; never deployable, reported only as a ceiling |

Arm F exists so that a null result is interpretable: if F is also below 15%, the mechanism has no headroom and no deployable version can help.

## 8. Gate

Proceed to implementation **only if all of the following hold**:

1. `net_reuse_headroom ≥ 15%` on **at least two** of W1/W2/W3, with the primary cell declared in advance.
2. Arm D beats arm C by a material margin on those families (H0.2b): reuse alone is not the finding.
3. Arm E ≈ 0 or negative, and N3 is caught by verification (H0.2c soundness).
4. The result is distinguishable from prior art on the §3 axis: a priced, sublinear-cost validation step, not merely "we cached derived state".
5. `deployable = true` rows produce the number; arm F does not.

**Otherwise: recommend rejecting Phase 0.2 and stopping the joint-compression/evidence program at the Phase 0.1 negative result.** The most likely failure mode, stated now so it cannot be rationalised later, is that certificate generation plus verification costs more than the recomputation it avoids for anything but enormous artifacts — in which case the honest output is a second, smaller negative result and no Phase 1.

## 9. Threats to validity

- **The exchange rate decides the answer.** As in Phase 0.1, `lambda_cert` and the verification charge are declared, not discovered. The proposal must report the sensitivity surface, not a single point.
- **Reuse volume is a workload property.** If W1/W2 only show a gain because deltas are tiny, the finding is about corpora, not about the mechanism. Delta rate must be swept, not chosen.
- **Prior-art proximity.** Bazel/ccache and Adapton already do content-addressed, dependency-keyed reuse. A reviewer is entitled to ask what is new; the answer must be the priced verification step and its measured sublinearity, or there is no answer.
- **Scope.** No distribution, no multi-writer coherence, no concurrency claims, no semantic/answer-quality claims. This stays inside the single-process, single-writer model the engine already declares.

## 10. If approved: deliverables and effort

1. `experiments/dependency-certified-reuse/protocol.json` — frozen objective, units, weights, arms, workloads, gate, before any run.
2. A certificate format: dependency witness over `(document, revision, byte-span)` inputs, with a verification routine; sized in bytes, not hand-waved.
3. A driver that measures all six arms on all three workload classes plus negative controls, emitting the required table.
4. An independent audit script in the same style as `experiments/joint-evidence/audit_results.py`, written against raw artifacts only.
5. A report that states the gate outcome first, and if the gate fails, a termination recommendation.

Effort is deliberately not estimated here: the gate's purpose is to decide whether it is worth estimating.

## 11. Recommendation

**Recommendation: prepare Phase 0.2 as specified above and run only the measurement, with the standing instruction that a sub-15% result terminates the program rather than triggering a redesign.** The proposal is worth one measurement because Phase 0.1 showed the repository's reuse machinery is real but revision-scoped, because that gap is not closed by the prior art reviewed in §3, and because the most likely outcome — verification cost exceeding avoided recomputation — is itself a cheap, publishable negative. It is not worth an implementation until `net_reuse_headroom` clears 15% on two families with arm D beating arm C.
