# CDG temporal routing confirmation protocol (proposed, Dec 4 2026)

Status: development roadmap, not completed independent confirmation. Do not alter this protocol retrospectively to make results positive. Existing Wiki, Rust, Go, CPython, BIP, IteraTeR, WikiSplit, FiQA, SciFact, NFCorpus and prior pilot families are exposed development sources. Keep any future confirmatory source-family and date selections frozen in a separate manifest before inspecting outcomes.

## Primary question

Can an exact, generation-bound compressed revision-membership directory and inexpensive cost policy improve end-to-end temporal phrase retrieval relative to the best feature-matched nonlearned strategy, with full archive costs charged? Do not frame generic Zstd-level classification as the main contribution.

## Candidate mechanisms

1. Token membership per revision, compressed as document-major or revision-major bitmaps, with exact scope intersection. A phrase occurrence implies all its token IDs occur in the revision; candidate intersection may produce false positives but not false negatives under a trusted, verified directory.
2. Compare against document union, full scan, positional, native FTS5 with identical token identity, and compressed research indexes (Move-r/r-index) when the latter can provide the required scope and evidence semantics. Report incompatibilities instead of calling unmatched arms equivalent.
3. Evaluate direct bit enumeration, packed bitmaps, sparse lists and licensed Roaring implementation. No arbitrary code executed in credential-bearing jobs. Choose representation using measurable cardinality, byte and latency costs, not test outcomes.
4. Only train query-level policy after exact paired measurements exist. Candidate features: phrase length, token posting cardinalities, intersection cardinality, scope size, reference frequency, local/edit density, and measured cache state where observable before choosing. Charge all feature extraction, candidate materialization, inference, build/reopen and update overhead.

## Data and leakage

Public Hugging Face datasets: pinned immutable revision, per-shard digest, source license, purpose and row-accounting. Private CDG datasets: numeric evidence and original source manifests. Preserve attribution. Never use different projections of the same Wikipedia revision as true edit pairs. Separate static compression, conditional pair compression, temporal routing and semantic relevance tasks. Source-family, document and shared-content grouping; deduplicate exact content and near duplicates before confirmation. Fix train/validation/test manifests and hyperparameters before final evaluation. Query selection independent of performance outcomes. Include realistic negative, frequent, rare, repeated-token, boundary-crossing and historical-only phrases. BEIR relevance judgments are relevant only if separately evaluating ranked/semantic retrieval; exact phrase correctness is not BEIR nDCG.

## Correctness gates

No false-negative or positive occurrence, byte span, revision scope, receipt or source integrity mismatches. Independent source-token oracle; randomized adversarial tests with distinct seeds; absent and repeated terms; Unicode; deletes and appends; historical/range scopes; corruption, stale sidecar, concurrent append and interruption recovery. An optional accelerator must preserve declared corruption semantics or explicitly expose a different API contract; never silently skip validation. Bound sidecar to loaded immutable generation and vocabulary. Verify exact artifacts and code/source hashes. A failure blocks promotion.

## Evaluation and decision rules (proposed before confirmation)

- Use feature-equivalent archives and native implementation, with exact reconstruction of original evidence bytes. Charge every persisted index/source/metadata byte, checkpoint and mapping.
- Report paired raw timing blocks, median/p95/p99, cold and warm runs, build/update/reopen costs and RSS, CPU/compiler/dependency/source versions. Use independent process runs and randomized paired arm ordering; avoid treating correlated queries as independent replications.
- Compare always-use baselines, best validation-selected fixed, length/cardinality rule, cost-weighted tree/boost and per-instance oracle with feature/inference overhead. Report regret and amortization break-even.
- Candidate engineering target (not established result): >=1.25x median speedup and >=20% lower complete durable storage against the strongest feature-matched baseline on at least two untouched families, with no correctness failures; report tail regressions and uncertainty even if the target fails. Otherwise report the actual Pareto frontier, negative results, and narrower supported scope.
- Report paired uncertainty at appropriate document/source/process clusters. No post-hoc cherry-picked weights or query subsets. Independent human replay is not replaced by a second hosted run or another AI.
- No publication or production promotion until evidence reviewed. A narrow verified engineering result may still be valuable if the primary research target is not met.

## Prior art to compare

Bao, SIGMOD 2021, DOI 10.1145/3448016.3452838; ASlib, Artificial Intelligence 2016; Move-r, SEA 2024, DOI 10.4230/LIPIcs.SEA.2024.1; BEIR, arXiv:2104.08663; How Good are Learned Cost Models, Really?, arXiv:2502.01229. Prior art is not a novelty proof. Review temporal versioned indexing, repetitive text indexing, and dynamic compressed index literature before writing claims.

## Resource limits

Private visible HEAD inventory cap 95 GB, no paid compute or extra raw mirroring; use public pinned HF sources in place. Bound and shard work, use existing verified artifacts, stop low-value repeat experiments. Keep code and protocols on GitHub, publish original numeric measurements/model artifacts with hashes and source manifests only after checks.
