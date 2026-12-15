# Phase 0.2 proposal: dependency-certified reuse across revision boundaries

**Status: proposal only. Nothing here is implemented, benchmarked or claimed.** This document exists because the plan says to stop after the Phase 0.1 PR and prepare a research proposal; no code for Phase 0.2 has been written. **Phase 0.2 is not approved for implementation**, and the recommendation at the end is to audit further, not to build.

**What this proposal is not.** It is not a rescue of the Phase 0.1 co-access layout hypothesis. That hypothesis is rejected ([R156 report](../../research/rounds/round-156/report.md)), and no variant of it is proposed here. Phase 0.2 attacks a different quantity: whether *reuse across a revision boundary* can be made both cheaper and checkable, which Phase 0.1 deliberately did not model (it credited no cross-query caching at all).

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
| Content-addressed frame pack | `cdg/compressed_store.py` | Deduplication of identical frames (including identical whole frames across documents); CDC boundaries; exact byte accounting validated against a materialised store | Sharing only on **exact** content hash; one changed byte loses the frame, and the shipped per-source record cannot map a document onto a subrange of a frame that also holds other documents |
| In-process caches | `cdg/engine.py` (`_frame_cache`, `_shared_cache`, `_query_cache` with byte-bounded LRU, `_endpoint_prepared_cache`, `_reference_occurrence_cache`) | Real, measured amortisation inside one process, with byte-bounded eviction | No persistence, no cross-process validity, no provenance: nothing states *why* an entry may be reused or what it depends on |
| Durable receipts | `cdg/receipts.py`, R134 work | Auditable record of what a computation did | Records completed work; does not certify that a *reused* artifact is still valid for a new revision |
| Prepared/interned endpoints | `scripts/benchmark_prepared_endpoint.py`, `scripts/benchmark_interned_projection.py`, `tune_remote_gap_cursor.py` | Measured cost of prepared endpoint construction and interning | Measurement scripts, not a reuse mechanism; no dependency tracking |
| Subtree projection | `scripts/subtree_projection_experiment.py` | Measured projection cost for subtree-shaped queries | Per-run; no reuse across revisions |
| Temporal/fragment work | `experiments/round-121/temporal_postings.py`, `round-125/fragment_index.py`, `round-126/boundary_counts.py`, `round-120/active_rank.py` | Fragment-level and boundary-count structures; temporal posting experiments | No certificate tying a fragment to the revision state it was derived from |

The gap is consistent across the table: **the repository can reuse within a process and can invalidate by revision id, but it cannot say, checkably, "this derived artifact is still valid for revision r+1 because these specific inputs are unchanged."** Every mechanism available today forces the conservative choice — recompute, or revalidate everything — as soon as a revision changes.

## 3. Prior art: what is occupied, and what is not established

Researched for this proposal; the point of listing it is to narrow the claim to something defensible, and to say plainly where the overlap is unresolved.

| Area | Representative work | Already established |
| --- | --- | --- |
| Incremental view maintenance | Gupta/Mumick/Subrahmanian DRed ([SIGMOD 1993](https://doi.org/10.1145/170035.170066)); DBToaster ([PVLDB 2012](https://arxiv.org/abs/1207.0137), [VLDB J. 2014](https://doi.org/10.1007/s00778-013-0348-4)) | Delta rules for maintaining derived relations under inserts, deletes and updates; exact maintenance is standard |
| Self-adjusting computation | Acar ([overview](https://doi.org/10.1145/1480945.1480946), [thesis](https://csd.cs.cmu.edu/academics/doctoral/degrees-conferred/umut-a-acar)); Adapton ([PLDI 2014](https://doi.org/10.1145/2594291.2594324)) | Change propagation over a dependency graph; memoisation keyed on input identity, including demand-driven variants |
| Incremental dataflow | Differential dataflow ([CIDR 2013](https://www.cidrdb.org/cidr2013/Papers/CIDR13_Paper111.pdf)); Shared Arrangements ([PVLDB 2020](https://doi.org/10.14778/3401960.3401974)) | Collections as differences; arrangements shared across concurrently maintained queries, with compaction |
| Temporal / dynamic indexing | He & Suel (SIGIR 2011, *Faster temporal range queries over versioned text*; SIGIR 2012, *Optimizing positional index structures for versioned document collections*, pp. 245-254); Anand/Bedathur/Berberich/Schenkel (SIGIR 2012, *Index maintenance for time-travel text search*, pp. 235-244); FluxCapacitor ([VLDB 2007 demo](https://www.vldb.org/conf/2007/papers/demo/p1414-berberich.pdf)); Ferragina (1997); Chan/Hon/Lam/Sadakane | Index maintenance under insert/delete/versioning, merging policies, and the read/update trade-off; this area is thoroughly mapped |
| Repetitive / self-indexing | RLCSA ([project page](https://www.cs.helsinki.fi/group/suds/rlcsa/), [SPIRE 2008](https://users.dcc.uchile.cl/~gnavarro/ps/spire08.3.pdf)); LZ-index (Navarro); grammar-compressed indexes ([JCSS 2021](https://doi.org/10.1016/j.jcss.2020.12.001)) | Reuse of *repeated structure* for storage and search cost; versioned collections are explicitly in scope for these structures |
| IR result caching | Blanco et al. ([SIGIR 2010](https://doi.org/10.1145/1835449.1835466)); Alici et al. ([SIGIR 2011](http://www.cs.bilkent.edu.tr/~oulusoy/sigir11_1.pdf), [ECIR 2012](https://doi.org/10.1007/978-3-642-28997-2_34)) | Result and posting-list caching with admission and invalidation policies, including invalidation under incremental index updates and freshness bounds |
| Build-system and build-cache reuse | Bazel ([bazel.build](https://bazel.build)), Nix ([nixos.org](https://nixos.org)), ccache ([ccache.dev](https://ccache.dev)); "Build Systems à la Carte" ([ICFP 2018](https://doi.org/10.1145/3236774)) | Content-addressed reuse keyed on dependency hashes, with rebuild-on-mismatch; the closest existing analogue to anything proposed here |
| Authenticated data structures and proofs | Goodrich & Tamassia ([authenticated skip lists](http://cs.brown.edu/cgc/stms/papers/hashskip.pdf)); vSQL ([S&P 2017](https://eprint.iacr.org/2017/1145)); proofs of storage ([Ateniese/Kamara/Katz, ASIACRYPT 2009](https://www.cs.umd.edu/~jkatz/papers/pdp.pdf)) | Cryptographic verification that an untrusted party's answer or stored file is consistent with a commitment |

### 3.1 What this reading does *not* establish

An earlier draft of this document asserted that prior work "does not price a verification step inside the objective". **That claim is not supported by the works reviewed above and is withdrawn.** What can be said is narrower and merely descriptive:

- The systems cited maintain derived state incrementally, or reuse content-addressed state, or verify a remote party's answer cryptographically. Each does its own thing well.
- What none of the reviewed *IR index* systems appear to do is attach to an individual derived artifact a compact dependency witness that is checked against a corpus revision and **charged as a cost term inside the reuse decision**; the IR caching literature cited above prices invalidation indirectly (freshness, staleness, TTL) rather than as a per-artifact verification cost.
- That is an observation about the papers read for this proposal, not a proof of absence. It is the weakest link in the whole case, and it is treated as such in §10.

**Unresolved prior-art overlap, stated honestly.** Dependency-keyed reuse with hash comparison is exactly what Bazel, Nix, ccache and Adapton already do; the difference proposed here would be *where the check sits in the cost model*, which may be an accounting difference rather than a mechanism difference. If a reviewer judges that difference insufficient for novelty, the correct outcome is to reject Phase 0.2 rather than to reframe it. This proposal does not claim that the gap is novel; it claims only that the gap is worth one measurement.

## 4. Hypothesis

**H0.2:** On workloads where queries are re-issued against a corpus undergoing bounded revision deltas, reusing derived query state across revisions under a compact dependency certificate reduces total modelled work — delta application, plus certificate generation, plus verification, plus certificate storage — by **at least 15% net** relative to the strongest applicable **correctness-equivalent** incumbent, on **at least two of three** workload families.

Correctness-equivalent means the comparison arm is allowed to be expensive but must be at least as trustworthy as the certificate arm: full exact recomputation, or conservative full dependency validation (which validates every dependency before reuse). Optimistic, unverified reuse is **not** such an incumbent and is not a comparator the certificate must beat (§6).

Three parts, each separately falsifiable:

- **H0.2a (magnitude):** `net_reuse_headroom ≥ 15%` against the strongest correctness-equivalent incumbent, on ≥ 2 families of §7.
- **H0.2b (attribution):** the gain is attributable to the certificate through at least one of the three channels in §6.2 — reduced validation cost, additional safely reusable state, or a defined assurance gain — and not merely to reuse volume that a conservative comparator would also have achieved.
- **H0.2c (verification is not vacuous):** verification detects corrupted and stale artifacts (a correctness requirement, §5.4), and its cost is reported per licensed byte rather than assumed negligible.

## 5. Trust model, dependency assumptions, verification contract, failure conditions

Phase 0.2 is only meaningful inside a stated trust model. These definitions precede any measurement and are part of the gate.

### 5.1 Trust model

- **Setting:** single writer, single process, one local store. No distribution, no multi-writer coherence, no concurrency claims — the same scope `cdg/engine.py` already declares.
- **Adversary:** silent corruption (bit rot, partial write, truncated file, stale artifact left behind by an interrupted revision) and ordinary staleness after a revision. The model does **not** defend against a malicious server, a compromised process, or an adversary who can rewrite the certificate and the artifact together.
- **Cryptographic assumption:** SHA-256 collision resistance only. No signatures, no commitments, no zero-knowledge machinery; if those are wanted later they are a different proposal.
- **What the model therefore cannot promise:** that a reused artifact is *semantically* correct, or that a verifier on another machine sees the same bytes.

### 5.2 Dependency-completeness assumptions

The certificate is only as good as the dependency set recorded for an artifact. The measurement assumes:

1. **Extractor soundness (over-approximation).** The declared dependency extractor records *every* input byte range an artifact was derived from, and may record more than necessary. Under-recording is the failure mode that verification cannot detect, and it is the central assumption of the whole proposal.
2. **Determinism.** Given identical dependency contents and the same extractor/compiler version, the derived artifact is identical. Non-determinism invalidates reuse regardless of verification.
3. **Byte-range granularity.** Dependencies are recorded as `(document_id, revision_id, start, end)` ranges. Changes outside a recorded range are assumed not to affect the artifact; for a tokenizer or index this is the assumption most likely to be false in practice (a change elsewhere can shift positions), so the measurement must include at least one workload where it is violated.
4. **Revision identity.** A `(document, revision)` pair identifies exactly one byte string; the repository already enforces this (`cdg/errors.py` rejects a reused `(document, revision)` id with different bytes).

### 5.3 Verification contract

Verification of a candidate artifact proves exactly three things:

1. **Coverage of the declared dependency set** — every dependency the artifact records is present in the certificate, and the certificate is internally consistent (no unknown revisions, no ranges outside the document).
2. **Freshness of each dependency** — every recorded range's digest equals the digest of that range in the revision being served.
3. **Artifact identity** — the artifact's own digest matches the certificate's recorded digest, so the bytes being reused are the bytes that were certified.

Verification does **not** prove: that the artifact computes what its name says; that the extractor recorded every dependency (assumption 5.2.1); that a dependency set is minimal; that the artifact is fresh with respect to a later revision; or anything about another process or machine. The report must quote this list verbatim next to any claim that reuse was "verified".

### 5.4 Failure conditions (fail-closed)

Verification fails, and the artifact must be rebuilt, if any of the following holds: a dependency range is missing from the current revision; any dependency digest mismatches; the artifact digest mismatches; the certificate is truncated or its own checksum fails; the extractor or compiler version recorded in the certificate differs from the running one; or the certificate references a revision the store cannot resolve. Every failure is counted and reported, and a run that silently rebuilds on failure without counting it is a defect.

## 6. Required experiment before any implementation

One metric, declared before the run, in declared units of compressed bytes plus a declared operation charge (the same accounting discipline as Phase 0.1, which validated modelled storage against a materialised store to 0 mismatches).

### 6.1 Metric and arms

```
net_reuse_headroom(arm) = (W_incumbent - W_arm) / W_incumbent

W_incumbent = min(
    W_full_recompute,
    W_cdg_cached_shared,
    W_prepared_temporal,
    W_conventional_incremental,
    W_conservative_validation
)
```

`W_incumbent` is the *strongest* correctness-equivalent arm available on that cell: the cheapest incumbent that is applicable, produces the same output semantics, is as correct, is charged the same resource accounting (storage, rebuild, verification work), and lives inside the declared trust model. Full exact recomputation and conservative full dependency validation are two members of that set, not the whole of it. Coupled compression with the shipped caches and shared frames, prepared/temporal incremental evaluation, and conventional exact incremental view maintenance all qualify whenever they apply, and a cheaper valid incumbent is **not** excluded merely because it lacks the proposed certificate format.

Anything cheaper than the minimum — in particular trusting, uncertified reuse — is an optimistic cost floor, not a denominator; the gold-informed arm remains an opportunity ceiling. The certificate arm is charged everything needed to return a correct result, including rebuild-on-verification-failure and any other work a failed check forces.

Each arm is the same accounting sum, differing only in what it does per query:

```
W_full_recompute        = sum_q build_cost(q, r)
W_cdg_cached_shared     = per-query cost with the shipped in-process caches and
                          content-addressed frame sharing, cold and warm reported separately
W_prepared_temporal     = per-query cost of prepared endpoints / subtree projection /
                          temporal increment where the mechanism applies
W_conventional_incremental = per-query cost of exact incremental maintenance (delta rules)
W_conservative_validation  = sum_q [ apply_delta + validate_every_dependency + rebuild_on_failure ]
W_certificate           = sum_q [ apply_delta + cert_gen + verify ] + lambda_cert * cert_bytes
W_trusting_reuse        = sum_q [ apply_delta ]                       # optimistic floor, never a denominator
W_gold_reuse            = reuse plan computed with knowledge of what is in fact reusable  # ceiling
```

`net_reuse_headroom` is an improvement under an explicitly declared exchange rate between stored certificate bytes, verification work and recomputation — **not** a latency claim, in the same sense as Phase 0.1's H.

| Arm | Correct role |
| --- | --- |
| Full exact recomputation | Reference and correctness oracle |
| Existing CDG cached/shared execution (in-process caches + content-addressed frame sharing, `cdg/engine.py`, `cdg/compressed_store.py`) | Incumbent |
| Existing applicable prepared-kernel and temporal incremental execution (`cdg/temporal.py`, prepared endpoints, subtree projection) | Strong practical comparator |
| Conventional exact incremental maintenance | Strong practical comparator |
| Conservative full dependency validation (validate every dependency before reuse) | Correctness-equivalent comparator |
| Proposed compact dependency certificate | Experimental treatment |
| Trusting uncertified reuse | Optimistic cost floor — explicitly **not** a baseline the certificate must beat |
| Gold-informed reuse | Opportunity ceiling |

### 6.2 What the certificate is claimed to buy

The certificate is **not** claimed to be cheaper than trusting an unverified cache: adding generation and verification to otherwise identical work cannot reduce cost, and no arm is asked to demonstrate that it does. The claim is one (or more) of three, each measured separately:

1. **Reduced validation cost** — `W_conservative_validation - W_certificate > 0`: checking a compact witness is cheaper than revalidating every dependency of every artifact. This is the primary channel.
2. **Increased safely reusable state** — the conservative comparator must reject artifacts whose dependency sets are large or partially changed; the certificate can license reuse when only a declared subrange changed. Measured as additional avoided recomputation at equal correctness, reported separately from channel 1 so the two are not double-counted.
3. **Improved assurance at equal cost** — under the trust model of §5.1, the certificate supplies a checkable freshness witness where the incumbent has none. This is a *property*, reported as such; it is not converted into bytes and cannot carry the 15% gate on its own.

If none of the three holds, the treatment is a more expensive way to do what the incumbent already does, and the correct conclusion is to stop.

### 6.3 Required output table

One row per cell, no aggregation that hides a sign:

| Column | Meaning |
| --- | --- |
| `family` | workload family (§7) |
| `revision_delta_rate` | fraction of corpus bytes changed per revision |
| `query_reuse_rate` | fraction of queries whose derived state is reused |
| `W_full_recompute`, `W_cdg_cached_shared`, `W_prepared_temporal`, `W_conventional_incremental`, `W_conservative_validation`, `W_certificate`, `W_trusting_reuse`, `W_gold_reuse` | the arms of §6.1 |
| `W_incumbent` | the denominator actually used, and which arm supplied it |
| `verify_bytes`, `cert_bytes` | verification work and certificate storage (charged at `lambda_cert`) |
| `cert_gen_bytes` | certificate generation cost |
| `validation_saved` | channel 1, `W_conservative_validation - W_certificate` |
| `extra_reuse_bytes` | channel 2, additional avoided recomputation at equal correctness |
| `net_reuse_headroom` | headline quantity, always against `W_incumbent` |
| `verify_failures` | count of failures per §5.4, by cause |
| `deployable` | whether the row used only observable information |

## 7. Workload classes and negative controls

| Class | Construction | Expectation |
| --- | --- | --- |
| **W1 append-only stream** | New documents and appended sections; no rewrites | Favourable: deltas are additive, reuse should be maximal |
| **W2 localised revision** | Real scientific-paper revision patterns — paragraphs edited in place, sections reordered locally | The realistic case; the one that must carry the result |
| **W3 position-shifting edit** | Edits early in a document that move every later byte offset (insertions, deletions) | Expected to break byte-range dependency assumptions (§5.2.3); must show the failure being *detected*, not a silent wrong answer |

Negative controls, all declared before the run:

- **N1 full-change workload:** every byte of the corpus is rewritten between revisions. This does **not** by itself imply that nothing is reusable — derived state with coarser dependencies may survive — so the control asserts the *accounting*: any reuse claimed in this cell must be backed by a measured dependency overlap in the certificate, and any gain not traceable to recorded overlap fails the cell. No cost outcome is required.
- **N2 no-reuse workload:** queries never repeat and derived state is never reusable. `net_reuse_headroom` must be ≈ 0, never positive.
- **N3 wrong-provenance plan:** identical reuse *volume*, deliberately corrupted dependency mapping. This is a **correctness** control, not a cost control: the requirement is that verification (or the conservative comparator) *detects* it and the run reports the failure. Its modelled cost may be lower or higher than the treatment; that number is not evidence either way, and a cell in which the corruption goes undetected invalidates H0.2c regardless of the cost figures.
- **N4 gold-vs-deployable gap:** the difference between the gold-informed ceiling and the certificate arm, reported so that a strong result cannot be confused with an unattainable one.

## 8. Gate

Proceed to implementation **only if all of the following hold**:

1. `net_reuse_headroom ≥ 15%` on **at least two** of W1/W2/W3, with the primary cell declared in advance, measured against the strongest correctness-equivalent incumbent (`W_incumbent`, §6.1) — never against `W_trusting_reuse`.
2. At least one attribution channel in §6.2 holds materially, with channel 1 (validation saved) reported explicitly and channels 2 and 3 reported separately.
3. Verification detects every corruption and staleness case in N3 and §5.4; `verify_failures` is accounted for, and no silent rebuild occurs.
4. `deployable = true` rows produce the headline number; the gold-informed ceiling does not.
5. The result is distinguishable from the prior art in §3 on the narrow axis of §3.1 — a priced, per-artifact check inside the reuse decision — and that distinction is stated as an accounting difference, not as a new mechanism.

**Otherwise: reject Phase 0.2** and stop the joint-compression/evidence program at the Phase 0.1 negative result. The most likely failure mode, stated now so it cannot be rationalised later, is that certificate generation plus verification costs more than the recomputation it avoids for anything but enormous artifacts — in which case the honest output is a second, smaller negative result and no Phase 1.

The 15% threshold and the two-family requirement are fixed in advance and are not to be adjusted after seeing the numbers.

## 9. Threats to validity

- **The exchange rate decides the answer.** As in Phase 0.1, `lambda_cert` and the verification charge are declared, not discovered. The proposal must report the sensitivity surface, not a single point.
- **Reuse volume is a workload property.** If W1/W2 only show a gain because deltas are tiny, the finding is about corpora, not about the mechanism. Delta rate must be swept, not chosen.
- **Extractor completeness is assumed, not verified.** If the dependency extractor under-records, every arm looks good and every verification passes while returning stale results. Only W3 and N3 probe this, and only weakly.
- **Prior-art proximity is unresolved** (§3.1). The nearest neighbours — Bazel/Nix/ccache and Adapton — already do dependency-keyed reuse; the proposed difference may be accounting alone, which may be insufficient.
- **Scope.** No distribution, no multi-writer coherence, no concurrency claims, no semantic/answer-quality claims, no cryptographic soundness beyond SHA-256 collision resistance.

## 10. If approved: deliverables

1. `experiments/dependency-certified-reuse/protocol.json` — frozen objective, units, weights, arms, workloads, gate, trust model and failure conditions, before any run.
2. A certificate format: dependency witness over `(document, revision, byte-span)` inputs plus an artifact digest and extractor version, with a verification routine; sized in bytes, not hand-waved.
3. A driver that measures all eight arms of §6.1 on all three workload classes plus N1-N4, emitting the required table.
4. An independent, fail-closed audit script in the same style as `experiments/joint-evidence/audit_results.py`, recomputing the headline quantities from raw artifacts only and exiting nonzero on inconsistency.
5. A report that states the gate outcome first, quotes the §5.3 contract next to any "verified" claim, and if the gate fails, recommends termination.

Effort is deliberately not estimated here: the gate's purpose is to decide whether it is worth estimating.

## 11. Recommendation

**Recommendation: AUDIT FURTHER.** Phase 0.2 is not approved for implementation. The proposal is worth one measurement because Phase 0.1 showed the repository's reuse machinery is real but revision-scoped, and because the most likely outcome — verification cost exceeding avoided recomputation — is itself a cheap, informative negative. But the case rests on a distinction between this and dependency-keyed build caching that §3.1 cannot yet establish, so the next step is to audit that prior-art overlap and the metric's arithmetic, not to write code. Implementation would be justified only if `net_reuse_headroom` clears 15% on two families against a correctness-equivalent incumbent, with at least one attribution channel demonstrated.
