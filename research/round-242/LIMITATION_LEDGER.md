# LIMITATION_LEDGER.md — R242

Manuscript audited: `research/paper/manuscript-v0.34.md` (publication branch
`acmse-2027` @ `54e9ac14`, frozen). Formal contract: `research/paper/formal-contract.md`.
Evidence read: R237, R238, R240 reports and raw files; frozen implementation under
`experiments/`.

Severity: **C** correctness defect (a number or verdict is wrong), **S** scientific
scope restriction (true but narrow claim), **P** performance/measurement limitation.

Resolution: **E** experimental, **T** theoretical/documentary, **H** requires
unaffiliated human participation.

| id | current manuscript claim | supporting evidence | likely reviewer objection | sev | required experiment or correction | acceptance criterion | resolution |
|---|---|---|---|---|---|---|---|
| L1 | §4.11/§6 and abstract: bounded source coding is the evaluated source policy; R240 adds "any claim of general source-coding efficiency is withdrawn" | R136 AP, R129 Git cohorts, R240 `cdc-*` arm | R240's CDC arm compressed the whole chunk store into one Zstandard frame yet charged only requested chunk lengths. Its 1.0× decode ratio is therefore not a decoder measurement, and its 192,593 B Flask result pays a whole-store decompression for any chunk read | **C** | Re-measure CDC with individually compressed chunks, grouped independently addressable frames and a whole-store control; charge every byte; decode from the serialized files; report decompressor output separately | every arm reconstructs every revision byte-exactly from disk; retained bytes decompose with zero residual; the whole-store control's measured decompressor output equals the store, not the requested chunk sum | E |
| L2 | §4.11 and R240: "content-defined chunking dominates CDG on two of three corpora at ratio 1.0" | R240 `raw/codecs-*.json` | the ratio is an upper-bound artefact, and the comparison used payload+index of CDC against CDG payload only, not equal accounting | **C** | recompute the CDC frontier at 512 B–32 KiB under one accounting schema alongside a source-only CDG measurement | the corrected table reports both arms on identical components; any surviving CDC advantage is stated with its actual activation | E |
| L3 | §4.10 and R240: native Git packs are smaller than CDG but need 4.3–11.9× decode | R240 `verify-pack` parsing | `verify-pack`'s `size` column is not always the reconstructed length a reviewer expects; the arm did not parse delta instructions or verify chain sizes, and the R240 headline mixes payload with complete-archive numbers | **C** | parse the pack, inflate each entry, read reconstructed lengths from `git cat-file -s`, charge index and inflated delta instructions, validate on a known fixture, and separate offline from segmented | parser reproduces the fixture's known sizes; corrected table marks R240 values SUPERSEDED with the delta in bytes | E |
| L4 | §3.4/§4.4: the receipt's `prefix_sha256` is a chained prefix commitment | production receipts, R240 reference report | the construction is unspecified, so an outside implementer cannot recompute it; R240's reference differs in 44/44 | **C** | read the construction from `experiments/round-119/atomic_receipts.py`, publish it, implement it independently in Node and require exact agreement on every receipt | 100% agreement on all receipts and on ≥100 randomized histories, or the claim "independently checkable" is withdrawn from the manuscript | E+T |
| L5 | §4.4: corrupted results are rejected | R117/R240 adversarial | `abs(NaN - x) > tol` is false, so a NaN score passes `rank_replay.verify` | **C** | add a versioned strict verifier that rejects non-finite values before comparison and route every R242 verification through it; leave the frozen module intact | every declared corruption is rejected by the production-path predicate actually used; no committed result carries a non-finite score | E |
| L6 | §4.11: WikECD 0.1.1 is a baseline; R240 says its value model rejects all deltas | R135, R240 | the observed literal-only output may be an input-representation or parameter error by the authors, not a property of WikECD | **C** (attribution) | read the installed upstream source, reproduce a minimal history where differential coding must win, test whether upstream selects a delta, and check every exposed parameter | a minimal fixture with a clear storage benefit, the exact code path taken, and a verdict that distinguishes implementation defect from algorithm property | E |
| L7 | §4.16: "a pinned TimIR scoring-component reproduction" | R140 CI component run | a compile and a SQL recount are not a service reproduction; no native ingestion/retrieval over a shared history | **S** | attempt a real JDK 11 build and, if a service cannot start, publish a capability matrix plus component-level comparison; never call it a service result | either a genuine ingestion+retrieval run or an explicit capability matrix with the blocker and the exact component boundary | E |
| L8 | general: results reproduce | R237/R238 archive verification, CI | the reviewer archive was not executed end-to-end from a clean extraction; no Docker, no second platform | **S** | build an extracted-archive workflow that runs smoke, tables, adversarial checks and one representative corpus with no access to the source tree; record exact exit codes | all steps exit 0 from the extracted copy; anything that fails is reported as a failure, not smoothed | E |
| L9 | §4.1/§5: corpora span NewsEdits and technical documentation | R129/R136/R206/R240 | all evaluation and holdout corpora are English technical documentation or derived news text chosen by the author; no encyclopedic, legal, regulatory or scientific-manuscript history | **S** | add at least one non-technical prospective corpus fetched under a frozen title list (native Wikipedia article histories) and characterise it; reuse AP as the news corpus | frozen rule committed before fetch; every revision exact; complete-archive reduction and decoded bound reported; corpus properties measured | E |
| L10 | §5: "timing is descriptive, not cold device I/O" | R153/R159 | process I/O counters were not reproducible; page cache dominates; no device-level measurement; no paired CI | **P** | run paired, counterbalanced arms (warm, reopened, advisory-eviction, cold-if-verifiable), ≥5 repetitions, report median/IQR, keep `/proc/self/io` as diagnostics and label page-cache effects | raw samples committed; distinguishes requested, returned, decompressed and device bytes; no claim of guaranteed cold cache | E (partial) |
| L11 | §5: deletion/rename/merge semantics are not evaluated | formal contract scope | what does the system do when asked? Silently plausible behaviour is worse than rejection | **C** (behaviour) | exercise each unsupported operation against the writer and classify it; add actual subprocess kill + reopen tests for the transactional path | every operation classified; any operation accepted with wrong state is marked INCORRECTLY_ACCEPTED and either rejected in a versioned writer or documented as unsupported | E |
| L12 | abstract/§1: "the contribution is the measured joint source/index/replay contract" | R129–R240 | the individual components (delta compression, BM25 replay, hash chains, positional indexes) are all prior art; the joint contract may be an engineering combination | **S** | literature-position each claimed contribution, cite the nearest prior work, and withdraw any claim contradicted by R242 measurements | every claim in `FINAL_CLAIM_LEDGER.md` has a nearest-prior-work row and a measured differentiator, or is withdrawn | T |
| L13 | §4.9: greedy policy vs restricted offline optimum | R133 oracle | exactness of the greedy policy is unknown outside small instances; "nondominated" is only over a finite grid | **S** | keep the existing small-instance exhaustive statement; no general ratio is claimed; extend the exact reference only where it is exact | the manuscript never states or implies an approximation guarantee; the exact scope is stated with document counts | T |
| L14 | R240: adjacent-diff composition is smaller than CDG at 15–104× decode | R240 `wikecd-partition-cdg.json` | it is the authors' own composition, not an external system, and it is outside CDG's budget; a hybrid might close the gap legitimately | **S** | build a hybrid (shared chunks + bounded local deltas) only if it satisfies exactness, both budgets and append-time dependency availability; otherwise report not admitted | hybrid admitted only with all five conditions; compared against the strongest single representation on held-out histories | E |
| L15 | R240 generalization: 31.5–34.9% complete-archive reduction on three unused histories | R240 `generalization-*.json` | corpora chosen by the author, all documentation; no property analysis explaining which representation wins | **S** | characterise corpus properties (revision count, length distribution, similarity, duplication, reverts, unchanged fraction, edit sizes) and relate them to arm outcomes; label correlations exploratory | properties measured for every corpus used; any explanatory claim labelled exploratory and not used to tune CDG | E |
| L16 | §4.11: CDG is 1.84–11.93× smaller than WikECD | R240 partition comparison | partitions are disjoint halves and do not sum to the corpus; totals use different serializations | **S** | keep partition matching and state that the comparison is against a literal-only store; do not attribute it to WikECD's algorithm | manuscript sentence names the implementation, the partition rule and the non-delta caveat | T |
| L17 | §4.1: query workload is distinct quoted phrases with AND/OR, top-10 | R116–R160 | no observed user queries; no vector/hybrid retrieval; no answer quality | **S** | no expansion; state the grammar and that no semantic quality claim exists | limitation text matches the implemented grammar exactly | T |
| L18 | §5: independent human reproduction outstanding | R237/R238 | an agent cannot be an independent human | **H** | prepare a minimal anonymous reviewer package with expected outputs, resources and a report template; leave status PENDING | package exists and is executed by this agent only as a smoke test; no human, signature or affiliation is invented | H |
| L19 | §4.8/R240: cross-environment determinism | R240 `cross-environment.json` | same host, same distro; a workflow definition that never ran is not evidence | **S** | run the workflow on GitHub-hosted runners and record the returned conclusions; attempt a second compiler/toolchain for the artifact extension | CI conclusions retrieved from the API for the exact head; a second toolchain build recorded with digests | E |
| L20 | abstract: "the binding constraint is the retrieval index, not the source payload" | R136/R147/R159 | on documentation corpora the index dominates, but on high-duplication corpora source coding may not be the binding constraint at all; also, with corrected CDC accounting, source bytes may dominate differently | **S** | recompute the index/source split under corrected source accounting for every corpus measured in R242 | the sentence is either supported per corpus or qualified with the corpora and the accounting under which it holds | E |

## Correctness defects versus scope restrictions

**Correctness (must be fixed before the affected number is used):** L1, L2, L3, L4,
L5, L6, L11. Each produces a wrong number, a wrong verdict or a wrong attribution.

**Measurement limitations (reported, not "fixed"):** L10, L19. These are properties
of the environment; the obligation is to state them and not to overclaim.

**Scientific scope restrictions (state, do not widen):** L7, L9, L12, L13, L15, L16,
L17, L20.

**External human participation only:** L18.

## Rules applied in this round

1. A limitation is closed only when its acceptance criterion is met by executed code
   and a committed raw file. A document that says "fixed" is not evidence.
2. A superseded R240 number stays in its file, is marked **SUPERSEDED** in the R242
   report that replaces it, and is never deleted or silently rewritten.
3. If a limitation cannot be resolved with the available resources, it is reported as
   unresolved in `FINAL_CLAIM_LEDGER.md`, and the manuscript claim that depends on it
   is weakened or withdrawn rather than left standing.

## Resolution status after executed work (R242, 2026-11-30)

Closed means the acceptance criterion above is met by a committed raw file and executed
code, not by prose. Evidence paths are relative to `research/round-242/`.

| id | status | evidence and residual gap |
|---|---|---|
| L1 | **CLOSED** | `CORRECTED_CDC_RESULTS.md`, `raw/cdc-*.json`: every arm reconstructs every revision from disk; the whole-store control measures 4,084–68,042× decompressor output. Residual: three documentation corpora. |
| L2 | **CLOSED** | `tables/cdc.csv`: CDG is smaller than every individually addressable CDC arm on all three corpora; the only smaller arm is the whole-store control on flaskdocs at 68,042× work. |
| L3 | **CLOSED** | `CORRECTED_GIT_RESULTS.md`: instruction-level parse, fixture checks pass, 10.4–23.3× worst decode at depths 9–18. Residual: segmented flaskdocs decode is unmeasured (field 0). |
| L4 | **CLOSED** | `INDEPENDENT_REFERENCE_REPORT.md`: specification published; 0 failures on 954 entries, 1,354 receipts, 2,308 prefix comparisons. |
| L5 | **CLOSED** | `raw/defect-audit.json` D3: frozen verifier accepts NaN, `strict_verify` rejects it; 133 files scanned, 0 non-finite. Frozen module untouched. |
| L6 | **CLOSED** | `WIKECD_INVESTIGATION.md`: value is a length heuristic and the default budget is in revision-count units; deltas are structurally unaffordable. |
| L7 | **CLOSED AS CAPABILITY RESTRICTION** | `TEMPORAL_BASELINE_REPORT.md`: no JVM/MonetDB on this host; capability matrix and R140 recount only. No service claim. |
| L8 | **CLOSED** | `PORTABILITY_REPORT.md`: clean extraction, byte-identical extensions, identical reference; R238 archive receipt PASS. |
| L9 | **PARTIAL** | `GENERALIZATION_REPORT.md`: 8 new articles, 480 revisions, CDG 3.34% vs gear 4.57% vs literal 30.60%; one of eight articles contradicts the direction; retrieval not re-run on this family. |
| L10 | **OPEN** | `PERFORMANCE_METHODOLOGY_REPORT.md`: one run per arm, no cache control, no counterbalanced repetitions. Descriptive only. |
| L11 | **CLOSED** | `FORMAL_SCOPE_AND_CORRECTNESS.md`: 9 operations classified, 4 verified, 1 insufficiently tested, 4 unsupported, 0 incorrectly accepted; 10-stage `os._exit` recovery passes. |
| L12 | **PARTIAL** | `NOVELTY_REASSESSMENT.md`: nearest systems named and claims re-scoped; no systematic external literature search was run in R242. |
| L13 | **CLOSED** | No approximation guarantee is stated; the exact scope is unchanged. |
| L14 | **CLOSED (negative)** | `HYBRID_REPRESENTATION_REPORT.md`: 9/9 cells rejected because CDG is smaller; the hybrid is not adopted. |
| L15 | **PARTIAL** | `raw/properties.json`: properties for 11 corpora; the association with arm outcomes is exploratory and no causal model is claimed. |
| L16 | **CLOSED** | WikECD is described in the manuscript delta as a literal-only implementation; the comparison is against a literal store, not its algorithm. |
| L17 | **CLOSED VIA DELTA** | `PUBLICATION_DELTA.md` states the exact query grammar and the absence of a semantic-quality claim. |
| L18 | **PENDING** | No unaffiliated human has run the package. The reviewer template exists; this round did not and cannot satisfy it. |
| L19 | **OPEN** | A workflow is committed but no CI conclusion was observed; no second compiler or architecture was run. |
| L20 | **OPEN** | The index/source split under corrected accounting is not recomputed for every corpus; the abstract sentence remains unsupported as written and is qualified in `PUBLICATION_DELTA.md`. |
