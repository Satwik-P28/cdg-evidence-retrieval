# CDG-DISCOVERY-001 — discovery decision: no new algorithmic question

**Decision: NOTHING SURVIVES.** Six candidate questions were derived from properties CDG must
hold. All six were killed. No design note is written, because a design note is written only for a
survivor.

| Item | Value |
| --- | --- |
| Branch | `research/cdg-discovery-001` |
| Base | `main` at `000b276847fecc9d7f82fe0c10f170e776eee028` (merge of PR #168) |
| Nature of this change | One documentation file. No code, no schema, no revision root, no experiment. |
| Spend | 0.00. No corpus, no dataset, no paid resource, no API. |
| Closed campaigns reopened | None. |
| Old draft pull requests touched | None. |
| New measurements | None. Nothing in this file is a measurement. |

This document records a search that ended in a negative result. It does not reopen engineering
work (CDG-ENG-001, CDG-ENG-002), and it does not propose Stage 1 of anything. The last
independent review of CDG (the prior-art assessment recorded in
[`engineering/cdg-eng-001/independent-audit-findings.md`](../../engineering/cdg-eng-001/independent-audit-findings.md) §6.5)
found no category D (unresolved algorithmic) problem, and
[`engineering/cdg-eng-001/decision.md`](../../engineering/cdg-eng-001/decision.md) §6 states that if
further work is prohibited, the correct response is to suspend CDG rather than to open another
research question. This file applies the reopening test that the review implies:

> A closed line may reopen only with (i) a demonstrated limitation, (ii) a precise mathematical or
> computational problem, (iii) the nearest prior art, and (iv) the exact point where the known
> reduction fails.

No candidate met all four. Section 6 records the two triggers that would change this verdict.

---

## 1. Step 1 — the closed campaigns, so that nothing is repeated

Seven research lines are closed as negative or rejected. The table states what each asked, what it
established, and why it closed. Numbers are restated from the committed records; none is
recomputed here.

| # | Campaign | What it asked | What it established | Why it closed | Record |
| --- | --- | --- | --- | --- | --- |
| 1 | **Co-access compression** (Phase 0.1 joint-evidence oracle, R156, with the compact/shared storage line) | Does optimising the *joint* choice of evidence layout and evidence selection — where evidence that is read together is stored together — beat a strong acquisition-blind layout under a declared cost `J = λ_s·S + Σ_q C + λ_u·U`? | Modelled headroom exists, but it belongs to frame granularity and read amplification, not to co-access structure. Matched-format arm B (budget factor 2): mean headroom **10.042701%**, of which the co-access increment is **0.003203 pp**, non-zero on **2/1,000** instances. The stronger native-format arm C reports **3.0114%** and **exactly zero** incremental co-access. HotpotQA is **0.0062%** in the corrected experiment and **0.030%** after the matched-format ablation. The falsification gate is not passed. The compact/shared storage line does reduce durable bytes (**31.5%** on bips) but at **2.05×** p50 query cost, and the learned selector did not beat constant "compact everything". | The named mechanism is worth nothing measurable, and layout grouping is prior art. The remainder is a storage/latency trade-off, which is a policy choice, not an algorithmic result. | [`docs/consolidation/research-index.md`](../../docs/consolidation/research-index.md) §2.2, §3; [`research/rounds/round-156/report.md`](../rounds/round-156/report.md); [`research/campaigns/freebuff-cdg-003/results.md`](../campaigns/freebuff-cdg-003/results.md) |
| 2 | **Cheap co-access optimization bounds** (CDG-R001) | Is there a *valid*, *nontrivial* and *cheap* upper bound on the co-access headroom `I`, rather than the exact 15-layout evaluation? | Three frozen bounds were derived and tested: the headroom envelope `B0`, a storage/update floor `B1`, and the LP-relaxation floor `B2`, with the admitted certificate `B* = min(B0, B2)`. Validity passed (0 violations in 2,000 instance-rows, 0 in 18,000 query-layout checks). But `B2` equals `I` to all recorded digits on the held-out split (`B*/I = 1.00`), `B* < B0` on only **75.2%** of held-out rows, and the bound costs **1.30×** the exact evaluation (**≈1.44×** once the exact `J_conv` term it also needs is charged). | The three-part test fails on cost and on prior art: the relaxation is the textbook LP relaxation of weighted set cover, applied as a max-plus substitution over three alternatives, and the exact quantity is already computed in seconds. A bound that is exact and more expensive is not a bound. | `research/assignments/CDG-R001/decision.md` — branch `research/cdg-r001-coaccess-bound`, commit `a029ca2`, not on `main` |
| 3 | **Cross-version verifiable retrieval** (CDG-RQ-002) | Does content-equivalence-level proof reuse — one verified fact shared across snapshots, with per-snapshot activation and ranking state proved — offer anything beyond established persistent authenticated indexes? | No. Every block of the proposed verification object is an instance of an established mechanism: content-addressed leaves in a persistent authenticated dictionary (ISC 2001; Crosby–Wallach 2009/2011), a signed per-snapshot manifest carrying the active set and `df`/`IDF` (Pang–Mouratidis, PVLDB 2008; RFC 6962/9162 signed heads), the Pang–Mouratidis threshold completeness proof at the cutoff, and Merkle multiproof aggregation for the two-level commitment. No residual proof obligation, assumption or bound was left over, and the shareable part is not the dominant verification cost. | Stage 0's criterion was reducibility, not a count of publications. The composition adds no new obligation, so the programme closed immediately and no implementation was written. | `research/assignments/CDG-RQ-002/decision.json`, `mechanism.md`, `prior-art.md` — branch `research/cdg-rq-002-stage0`, commit `1c21bf7`, not on `main` |
| 4 | **Signed boundary cancellation** (CDG-RQ-003) | Given two revisions and a verified alignment, can a compact *signed* context representation answer **exact phrase-count differences** for every phrase length `1..L` more efficiently than recomputing the affected windows, with cancellation before query evaluation? | Exactness held (1,950,750 distinct tests, 5,852,250 API calls, 0 mismatches, author-reported), and a size bound survived repair (`S ≤ 3A + 4(L−1)`, a representation bound, not a time bound). But the representation is **+16.8% larger** than the corrected selected control (the path-compressed radix trie), and the corrected amortised cost at 128 queries is **0.511× pooled** and **0.389× median** against that control, and **0.177×** against direct recomputation, which stores nothing. On four committed report pairs it is 51.0% smaller and 1.074× faster, still below the 1.25× gate and still slower than direct counting. | G4 and G6 failed and the second committed-text family could not be collected (G8 incomplete). The mechanism does not pay for itself at 128 queries on documents of at most 16,384 tokens, and the failure ordering is monotone in `L` and edit density, so there is no unexplained regime to chase. | [`research/cdg-rq-003/decision.md`](../cdg-rq-003/decision.md), `corrected-analysis.json` |
| 5 | **Minimum sufficient evidence** (CDG-RQ-004) | What is the minimum evidence that is sufficient for an exact query contract, what is its lower bound, when is it computable exactly, and does greedy fail? | A certificate characterisation (every occurrence fully revealed, every non-occurrence blocked by one revealed mismatch), counting and structural lower bounds, an exact `O(n·2^L)` windowed DP for one phrase, and the greedy counterexample `T = aabaaaa, P = bbb` (greedy 3, optimum 2). All machine-checked on binary instances of length at most 8. | Every item landed on a known result: certificate complexity, standard counting/adversary bounds, the standard bounded-reach covering DP, and the classic set-cover greedy gap. General obligations reduce to set cover. The only non-reducible object — joint two-revision evidence, where a revealed position in one revision certifies a position in the other — is the closed SBC line, and the assignment forbids reopening it. No tight lower bound was obtained. | `research/cdg-rq-004/stage0-decision.md` — branch `research/cdg-rq-004-minimum-sufficient-evidence`, commit `a761e9f`, not on `main` |
| 6 | **String-attractor repair** (CDG-RQ-005) | Fix `T`, a minimum attractor `Γ`, and one substitution giving `T'`. Is the least number `r(T,T',Γ)` of added positions `Θ(√n)`? | The upper bound is a corollary of Lemma 2 of Fujie, Shibata, Nakashima and Inenaga, arXiv:2506.22778 (2025): the construction starts from an arbitrary `Γ` and returns `Γ ∪ A ∪ {i}`, so it *preserves* `Γ` and gives `r ≤ ⌊√n⌋ + ⌈√n⌉ + 2`. The lower bound holds only in the growing-alphabet regime of the 2023 construction, so binary `Θ(√n)` is not established (and the kill does not depend on it). | The retention-constrained problem is minimum hitting set with preselected elements, which is the same NP-hard problem as computing `γ`. The target statement is true and already published, so no new lemma or algorithm exists. | [`research/cdg-rq-005/decision.md`](../cdg-rq-005/decision.md), `proofs.md` |
| 7 | **BM25 rank-transition mathematics** (CDG-RQ-006) | How many document-pair rank reversals can successive generations of a shifting collection produce, and can the transition set be characterised exactly? | For single-term queries the IDF cancels and each pair reverses at most once, so the problem is kinetic sorting with one crossing per pair. For two-term queries the difference is a linear functional of the IDF vector, so at fixed average length the condition is a double-wedge test, i.e. projection order / an allowable sequence. The maximum number of reversals is the trivial counting bound `C(N−1,2)`, attained for `N ≡ 0 (mod 4)`, `N ≥ 8` by making every critical value equal. | All five kill conditions apply: standard parametric sorting, historical BM25 (Berberich et al. 2007; U et al. 2010), conventional score-bound pruning, CDG's own frozen scorer contract, and no substantive theorem — the tight bound is the trivial bound attained, and the exact reversal condition is the definition of comparing two scores. | [`research/cdg-rq-006/decision.md`](../cdg-rq-006/decision.md) |

Two facts about the record are used later and are stated here once. First, the two receipt forms
are **separate implementations with different validation contracts**, and
[`docs/consolidation/engineering-capabilities.md`](../../docs/consolidation/engineering-capabilities.md)
forbids citing their union as one capability: the byte-span form binds `(generation, source digest,
byte range)` and requires equality between the receipt's generation and the reader's manifest
generation; the whole-revision rank form binds `(revision, digest, score, query, cutoff, ledger
prefix)` and tolerates an archive newer than its cutoff. Second, the receipt log has no independent
expected tail (OD-3), so a deleted suffix of valid records leaves an internally consistent chain.

---

## 2. Step 2 — how the candidates were derived

The rule applied: start from a property CDG **must** hold, then ask what problem that property
creates. No candidate was derived from a technique read in the literature.

| Property CDG must hold | Where it is stated | Candidate it generated |
| --- | --- | --- |
| P1 Every returned span belongs to the requested generation and revision and equals the original bytes | `engineering-capabilities.md` #1, #2; ENG-001 E1/E2/E4 | C3, C4 |
| P2 A receipt that was issued successfully must verify later | ENG-001 E5; ENG-002 §2 | C1 |
| P3 Retrieval is oracle-equivalent in exact overlapping phrase counts, at any generation and cutoff | `engineering-capabilities.md` #2, #3b | C4, C6 |
| P4 Reconstruction is exact from independently compressed frames, and unchanged content reuses frames | `engineering-capabilities.md` #1, #4 | C5 |
| P5 A generation is published atomically and the store survives an interruption at a named writer stage | `engineering-capabilities.md` #5 | C1 |
| P6 Query cost and retained bytes are both charged over a collection that keeps changing | README; `research-index.md` §2 | C2, C6 |

The five properties are the whole input. C6 is the only candidate that also touches P3 and P6
together, and it is the one that looked most promising before the reduction was attempted.

---

## 3. Step 3 — candidates, each with its seven fields

Field order in every candidate: (a) problem with definitions and assumptions; (b) strongest
existing baseline; (c) nearest prior art, citation, and the exact place it does not apply;
(d) mechanism by which CDG's semantics differ; (e) plausible path to a theorem, an algorithm or a
measurable advantage; (f) falsification criterion; (g) bounded one-week plan at zero spend.

### C1 — Receipt-log completeness between publication points

**(a) Problem.** The receipt log is `R = (r_1, …, r_n)` with `r_i = (body_i, prev_i = H(r_{i−1}))`.
Heads exist only as generation digests, published at commit time; they do not chain to each other.
Adversary class C1 (inconsistent metadata, commitments not recomputed) is in scope; C2 (coordinated
rewrite with recomputation) is out. Define: a verifier state `V` is `k`-truncation-sound if no
admissible operation can remove the last `k` receipts, and leave every check that `V` can run
passing. Problem: for which `(V, k)` is truncation sound, when heads are published only at
generation commits and receipts are issued asynchronously between them?

**(b) Strongest existing baseline.** Publish a head per receipt, or per fixed batch: then
`k = 0` by construction, at the cost of one published commitment per batching unit. The present
implementation publishes none between commits.

**(c) Nearest prior art.** Crosby and Wallach, *Efficient Data Structures for Tamper-Evident
Logging*, USENIX Security 2009, §2 (security model), §3 (history tree), §8 — free at
<https://www.usenix.org/legacy/event/sec09/tech/full_papers/crosby.pdf>. Their §8 states the
requirement directly: "without auditing, clients cannot detect if a Byzantine logger is
misbehaving by not logging events, removing unaudited events, or forking the log", and §2 states
that tamper-evidence requires auditing, with constant local state reached by sharing commitments.
RFC 9162 (Certificate Transparency v2.0), §§2.1, 4.1, 4.10 — free at
<https://www.rfc-editor.org/rfc/rfc9162.html> — supplies the same guarantee operationally: a signed
tree head, inclusion proofs, consistency proofs between two heads, and a "final STH" if the log is
closed. **Where it does not apply:** both assume an operator that *publishes* heads to clients or
monitors that audit them, and a client whose state is a signed head. CDG has one process that is
both writer and verifier, receipts are consistency commitments and not signatures, and there is no
auditor. So the prior guarantee is not merely unproven for CDG; it is vacuous, because no
commitment exists for the suffix.

**(d) Mechanism.** CDG's heads are *content* commitments (a generation digest over the active set),
not *log-position* commitments. A generation digest says nothing about how many receipts exist.

**(e) Path.** The path is a publication-cadence theorem: with per-commit heads only,
`k ≥ 1` is unavoidable, and the only escape is a commitment for the interval. That is a statement
about publication, not about a data structure, and its proof is an indistinguishability argument
over two execution histories that differ only in the unpublished suffix.

**(f) Falsification.** Exhibit a verifier state that detects deletion of the last receipt issued
after the newest published head, without any additional published commitment. Any such state would
have to record something outside the log, which is a head by another name.

**(g) One-week plan.** None is justified. The problem is decided by the indistinguishability
argument in a day, and the remedy is ENG-004's publication contract.

### C2 — Retention of frames under a live receipt population

**(a) Problem.** Frames `F` are content-addressed. A generation `g` maps each revision to the set
of frames that cover its bytes. Receipts `Q = {(g, rev, [a,b))}` arrive over time. A retained set
`K ⊆ F` of total size `B` keeps a receipt live iff every frame covering its range is in `K` and
verifies. Problem: choose `K` to maximise the number of live receipts. Offline: a 0/1 budgeted
maximum-coverage program. Online: a competitive ratio against that offline optimum, with the
receipt sequence unknown.

**(b) Strongest existing baseline.** Retain everything (the present behaviour: a missing frame is unrecoverable, and lease-aware collection is absent). At small `B` the honest baseline is "retain the newest generation only", which makes every older receipt dead.

**(c) Nearest prior art.** Pang and Mouratidis, *Authenticating the Query Results of Text Search
Engines*, PVLDB 1(1), 2008, §3.2–3.3 and §5 — free at
<http://www.vldb.org/pvldb/vol1/1453875.pdf>. They authenticate a result against a *signed snapshot
of the index* and prove completeness down to a score cutoff using a chain of Merkle trees over
prefixes of the inverted lists. The freshness/versioning goal is also named as a separate
verification goal in the survey by Zhang, Dong and Wang, arXiv:1808.08313 (abstract read only;
full text not opened). **Where it does not apply:** these systems define validity against the
*current* signed snapshot; the question here is the opposite — how much *superseded* state must be
kept so that a claim about an old snapshot stays checkable. Neither paper treats retention as the
decision variable.

**(d) Mechanism.** CDG's frames are shared across generations, so the cost of keeping one receipt
alive is not a page but the union of frames it touches, and that union can serve receipts from
several generations. The accounting is a union, not a sum.

**(e) Path.** The offline optimum is a coverage program, so an exact algorithm is not expected; the
plausible contribution is a competitive online rule for the special case where ranges nest within a
generation. That would be a policy result on a new objective.

**(f) Falsification.** A receipt population on which the natural greedy rule (retain the frames
that keep the most live receipts per byte) is beaten by more than a constant factor by a rule that
uses only frame sharing. This is measurable in principle.

**(g) One-week plan.** Not admissible. The plan requires a receipt-use trace. CDG has none:
R106 recorded that QASPER has no real timestamped read or edit history, and the repository
explicitly forbids synthetic-only superiority claims and new dataset acquisition. Without a trace
the week would produce a simulation, which is exactly the class of result the owner refuses.

### C3 — Portability of a byte-span receipt across later generations

**(a) Problem.** A span receipt is `r = (g, d, [a,b))`. State at time `t` is
`S_t = (manifests, retained sources, retained frames)`. Soundness: if `accept(r, S_t)` then the
bytes served for `r` equal the bytes committed at generation `g` for source `d` in `[a,b)`.
The implemented rule is `g = generation(manifest(S_t))`. Define the candidate weak condition
`C* = (d retained) ∧ (every covering frame verifies against d) ∧ (0 ≤ a < b ≤ len(source(d)))`.
Problem: is `C*` sufficient, and is it the weakest such condition?

**(b) Strongest existing baseline.** The implemented generation-equality rule, which is strictly
stronger than `C*` whenever a later generation still retains the named source.

**(c) Nearest prior art.** Pang and Mouratidis (citation above), which authenticate a returned
result against a signed index snapshot, and RFC 9162 §§2.1.2–2.1.4, which authenticate a leaf
against a signed head by inclusion, with consistency between heads. **Where it does not apply:**
both bind a claim to a commitment that the publisher *currently* signs. Neither answers whether a
claim about a committed historical object remains sound after the publisher moves on, because in
both systems the verifier asks about the current head.

**(d) Mechanism.** The receipt names a *content* digest, and the store verifies that digest over
the exact bytes. Byte identity is therefore determined by the retained object, not by the position
of the reader's manifest. Generation equality is an access-control and bookkeeping rule, not the
source of the soundness.

**(e) Path.** A three-line soundness proof: if `d` is retained and the frames covering `[a,b)`
reconstruct a byte string whose SHA-256 is `d`, then the returned bytes equal the committed bytes
because the commit bound that same digest to that revision. The only work left is a monotonicity
lemma: `C*` is weaker than equality, and is the weakest condition expressible over the retained
state.

**(f) Falsification.** A state where `d` is retained, every covering frame verifies, and the span
still slices bytes that differ from the committed bytes. This requires a digest collision or an
accounting error, so it is a bug hunt, not a hypothesis.

**(g) One-week plan.** Not justified. The theorem is an implication over one lookup and one digest
check; the interesting content is a *contract decision* about what the store promises, and
ENG-001 §6 forbids merging or porting the two receipt forms without a separately approved scope.
Pursuing it would produce an engineering change dressed as research.

### C4 — Composite evidence bundle across the two receipt granularities

**(a) Problem.** Claim 1 is a span claim at generation `g`; claim 2 is a rank claim at cutoff
`c ≤ g'`. A bundle receipt would commit both and be checked as one object. Define bundle soundness
(both claims hold in the state) and bundle non-transferability (a claim cannot be moved to another
generation, source, query or cutoff). Problem: what commitment makes a bundle sound and
non-transferable, with the two claims keeping their *different* tolerances to archive advance?

**(b) Strongest existing baseline.** Two independent receipts, checked separately. It is already
sound and already non-transferable, because each form binds its own fields.

**(c) Nearest prior art.** Pang and Mouratidis §3.3.2 build an embedded Merkle tree over the
entries of each block of an inverted list and then a hash chain over blocks, signing only the first
block's digest: nesting one commitment inside another is their construction. RFC 9162 §2.1.4
supplies aggregation and consistency between commitments. **Where it does not apply:** their
nested commitment authenticates one kind of object (list entries) against one signed root. A second
root with a different advance rule is not covered, but it also needs nothing new: the two roots are
combined by a hash over both.

**(d) Mechanism.** The two forms have incompatible tolerances: the span form demands generation
equality, the rank form tolerates a newer archive. A bundle would have to state which tolerance
applies to which half.

**(e) Path.** The only visible theorem is a conjunction: soundness of the bundle is soundness of
each half plus injective binding of the pair, which a hash over the two canonical bodies gives.

**(f) Falsification.** A bundle that verifies while one half is false. That would be a binding bug
in a two-field hash, not a research finding.

**(g) One-week plan.** Not justified. It adds no obligation, and a combined object would invite
exactly the reading that
[`engineering-capabilities.md`](../../docs/consolidation/engineering-capabilities.md) forbids —
that the two receipt forms are one capability.

### C5 — Cross-generation evidence identity class

**(a) Problem.** Two receipts with the same source digest `d` and range `[a,b)` but different
generations name the same bytes. Define the equivalence class `[d, a, b]` and ask for one canonical
receipt that is valid for a set of generations, with soundness against a shared commitment and
non-transferability to a different range or digest.

**(b) Strongest existing baseline.** A persistent authenticated dictionary over content-addressed
leaves, with a signed per-snapshot manifest of the active set, plus Merkle multiproof aggregation.

**(c) Nearest prior art.** CDG-RQ-002 Stage 0 already reduced this construction, block by block,
to persistent authenticated dictionaries (Anagnostopoulos, Goodrich and Tamassia, ISC 2001),
Crosby–Wallach history trees, Pang–Mouratidis threshold completeness, and multiproof aggregation,
and closed the line. The public record is `research/assignments/CDG-RQ-002/decision.json` on branch
`research/cdg-rq-002-stage0` (commit `1c21bf7`), and that file is the authority for the reduction
list above.
**Where it does not apply:** nowhere. The reduction is exact, including the two-level commitment
that the reuse of a fact leaf across snapshots requires.

**(d) Mechanism.** CDG's content addressing does make evidence identity content-based rather than
generation-based — that is precisely the mechanism the closed campaign already exploited.

**(e) Path.** None that the closed record does not already contain.

**(f) Falsification.** A verification obligation that needs a primitive the reduction does not
supply, for example cross-snapshot aggregate completeness without per-snapshot ordered postings.
The closed record states this as the reopening condition and reports it not found.

**(g) One-week plan.** Not permitted. This is a closed campaign and the question is not materially
new.

### C6 — Exact historical answers over a range of generations

**(a) Problem.** For a fixed query `P`, let `count(g, c)` be the exact overlapping-occurrence count
over the committed prefix with `seq ≤ c`, with deletions removing revisions. Deletions make
`count` non-monotone in `c`. Problem: what per-generation state lets an exact answer be returned
for any cutoff in `O(log n)`, and what is the minimum state that does so? A second form: the
smallest cutoff at which `count(g, ·) ≥ k`, which is a first-crossing query on a non-monotone
function.

**(b) Strongest existing baseline.** Recompute the prefix count from the retained per-revision
counts: linear in the number of revisions in the prefix, which is what the record's all-history
scope does today.

**(c) Nearest prior art.** Pang and Mouratidis (citation above) authenticate a top-k against one
index snapshot and prove completeness at a cutoff; that covers a fixed cutoff, not a family of
cutoffs under deletions. The CDG records that come closest are CDG-RQ-006 (rank transitions) and
CDG-RQ-003 (phrase-count differences). **Where it does not apply:** neither the external paper nor
the closed campaigns treats the cutoff as the query variable with deletes in the prefix.

**(d) Mechanism.** The count over a prefix is a sum of per-revision constants, and a deletion is a
point update; the paper's completeness proof is about postings order, not about prefix aggregation.

**(e) Path.** A prefix-sum structure with point updates answers `count` in `O(log n)`; the
first-crossing query needs the maximum of the prefix sums in each segment, which a segment tree
stores, also `O(log n)`. The path therefore ends in a standard range aggregate, not a new
algorithm.

**(f) Falsification.** A lower bound showing that no `O(log n)` structure exists for the
first-crossing form. That would contradict the segment-tree construction, so it is not open.

**(g) One-week plan.** Not justified. The construction is a standard range tree, and the
mechanism-level comparison to the closed count-difference line would reopen CDG-RQ-003 by
substituting a data structure for a representation — a change of object, not a new question.

---

## 4. Step 4 — the kill list

Every candidate is killed by the owner's own criteria, not by taste.

| Candidate | Killed because | Rule applied |
| --- | --- | --- |
| C1 receipt-log completeness | Truncation detection requires a commitment for the unpublished suffix; the only lever is publication cadence, and the guarantee is already stated by audited-log work. No theorem survives that is not the indistinguishability argument. | Collapses to a known result; the remedy is engineering (ENG-004). |
| C2 retention under live receipts | Needs a receipt-use trace that does not exist (no real read or edit history; synthetic-only claims are refused), and the objective is a retention metric rather than a new structure. | Needs a new dataset; advantage is only a metric choice. |
| C3 span-receipt portability | The soundness condition is one lookup plus one digest check; the creative content is a contract decision, and ENG-001 forbids porting one form's rule onto the other. | Collapses to a known result; it is a repair, not research. |
| C4 composite evidence bundle | A hash over two canonical bodies; nesting is Chain-MHT applied twice, and the bundle adds no obligation while implying the two forms compose. | Collapses to a known result; contradicts a documented boundary. |
| C5 cross-generation identity class | Identical to CDG-RQ-002, which closed by exact reduction. No materially new question. | Reopens a closed campaign. |
| C6 exact historical answers | Prefix aggregates with point updates, plus a segment tree for first crossing. The comparison to the closed count-difference line changes the object, not the question. | Collapses to a known result; reopens closed territory. |

Two further points about the kill list. First, no candidate was killed for being "merely
engineering" without naming the engineering record that owns it; C1 is ENG-004, C3 is the receipt
contract decided in ENG-001 §6, and C4 is the same boundary. Second, no candidate was killed for
being hard. The kills are reductions, missing data, or closed-line violations, each stated.

---

## 5. Step 5 — design note

**None.** No candidate survived, so a design note is not written. Writing one for a killed
candidate would give it a status the evidence does not support.

**Decision.** The programme stays closed for algorithm discovery. Maintenance and reproducibility
continue. The correct next actions are the ones already recorded: the ENG-003 revision commitments,
ENG-004 receipt-tail recovery semantics, and the reproducibility items — each under its own
approval, none of them a research question.

---

## 6. What would change this verdict

Two triggers, and only two, would justify a new Stage 0:

1. **A counterexample to C3's soundness implication.** A state in which the named source is
   retained, every covering frame verifies, and `source_span` still returns bytes that differ from
   the bytes committed at the named generation. That would be a demonstrated limitation of the
   exact-reconstruction guarantee, and it would need a precise mechanism before any question is
   written.
2. **A real receipt-use trace from a deployed store.** A trace of issued receipts with arrival
   times, generations and ranges — not a synthetic generator — would give C2 content. It would
   still need a new frozen protocol, and it would still be a measurement campaign, so the owner
   would have to authorise it explicitly. Under the current rules it is not admissible.

Neither trigger exists. Nothing in this document asserts that either is likely.

---

## 7. Literature actually opened

Only sources opened during this pass are cited as prior art. For each, the part read is stated, so
a reader can check the claim against the same text.

| Citation | Read | Used for |
| --- | --- | --- |
| Crosby, Wallach. *Efficient Data Structures for Tamper-Evident Logging.* USENIX Security 2009. <https://www.usenix.org/legacy/event/sec09/tech/full_papers/crosby.pdf> | §§1–3, the space/time trade-off section, §7, §8 | C1 |
| RFC 9162, *Certificate Transparency Version 2.0.* <https://www.rfc-editor.org/rfc/rfc9162.html> | §§1.3, 2.1.2–2.1.4, 4.1, 4.5, 4.10, 5.1–5.6 | C1, C3, C4 |
| Pang, Mouratidis. *Authenticating the Query Results of Text Search Engines.* PVLDB 1(1), 2008. <http://www.vldb.org/pvldb/vol1/1453875.pdf> | Abstract, §3.2, §3.3.1–3.3.2, §5, and the performance paragraph on authentication overhead | C2, C3, C4, C6 |
| Zhang, Dong, Wang. *Integrity Authentication for SQL Query Evaluation on Outsourced Databases: A Survey.* arXiv:1808.08313. <https://arxiv.org/abs/1808.08313> | Abstract only | C2 (the freshness goal), named as a pointer only |

**Not opened, therefore not relied on:** any paper on erasure coding or repair (the line is outside
CDG's declared scope and no repair capability exists), any paper on persistence or range
aggregation (C6 is killed by the standard construction, not by a claim about the literature), and
any 2026 venue paper cited inside the closed RQ-002 record. The closed records' own citations are
restated as the closed records state them; this pass did not re-verify them.

**Search limitation.** This was a bounded reading pass, not a systematic review. It can miss
unindexed work. The kills for C1, C3, C4 and C6 do not depend on the search: they are reductions to
a construction or an implication that can be checked on its own. The kills for C2 and C5 depend on
the record and on the data limitation, both stated.

---

## 8. What the owner must decide

1. **Accept the negative.** No new algorithmic question was found under the stated test, and the
   programme stays closed for discovery.
2. **Confirm the disposition of the engineering items.** C1 and C3 are owned by ENG-004 and by the
   receipt contract in ENG-001 §6. They are not research and were not started here.
3. **Authorise nothing from this document.** There is no Stage 1, no protocol, no dataset, no
   schema change, and no revision root. Any future Stage 0 needs one of the two triggers in §6.
