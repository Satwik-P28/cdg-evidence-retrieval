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

No candidate met all four. Section 6 records the two currently identified potential triggers that would change this verdict.

---

## 1. Step 1 — the closed campaigns, so that nothing is repeated

Seven research lines are closed as negative or rejected. The table states what each asked, what it
established, and why it closed. Numbers are restated from the committed records; none is
recomputed here.

| # | Campaign | What it asked | What it established | Why it closed | Record |
| --- | --- | --- | --- | --- | --- |
| 1 | **Co-access compression** (Phase 0.1 joint-evidence oracle, R156, with the compact/shared storage line) | Does optimising the *joint* choice of evidence layout and evidence selection — where evidence that is read together is stored together — beat a strong acquisition-blind layout under a declared cost `J = λ_s·S + Σ_q C + λ_u·U`? | Modelled headroom exists, but it belongs to frame granularity and read amplification, not to co-access structure. Matched-format arm B (budget factor 2): mean headroom **10.042701%**, of which the co-access increment is **0.003203 pp**, non-zero on **2/1,000** instances. The stronger native-format arm C reports **3.0114%** and **exactly zero** incremental co-access. HotpotQA is **0.0062%** in the corrected experiment and **0.030%** after the matched-format ablation. The falsification gate is not passed. The compact/shared storage line does reduce durable bytes (**31.5%** on bips) but at **2.05×** p50 query cost, and the learned selector did not beat constant "compact everything". | The named mechanism shows no advantage meeting the frozen acceptance criteria on the tested workloads, and layout grouping is prior art. The recorded increments are non-zero, and still do not meet those criteria; the conclusion is bounded to those workloads and criteria. The remainder is a storage/latency trade-off, which is a policy choice, not an algorithmic result. | [`docs/consolidation/research-index.md`](../../docs/consolidation/research-index.md) §2.2, §3; [`research/rounds/round-156/report.md`](../rounds/round-156/report.md); [`research/campaigns/freebuff-cdg-003/results.md`](../campaigns/freebuff-cdg-003/results.md) |
| 2 | **Cheap co-access optimization bounds** (CDG-R001) | Is there a *valid*, *nontrivial* and *cheap* upper bound on the co-access headroom `I`, rather than the exact 15-layout evaluation? | Three frozen bounds were derived and tested: the headroom envelope `B0`, a storage/update floor `B1`, and the LP-relaxation floor `B2`, with the admitted certificate `B* = min(B0, B2)`. Validity passed (0 violations in 2,000 instance-rows, 0 in 18,000 query-layout checks). But `B2` equals `I` to all recorded digits on the held-out split (`B*/I = 1.00`), `B* < B0` on only **75.2%** of held-out rows, and the bound costs **1.30×** the exact evaluation (**≈1.44×** once the exact `J_conv` term it also needs is charged). | The bound is mathematically valid. It fails the second and third parts of the three-part test, usefulness and cost, and its mechanism is prior art: the relaxation is the textbook LP relaxation of weighted set cover, applied as a max-plus substitution over three alternatives, and the exact quantity is already computed in seconds. An exact bound that costs more than the exact evaluation it bounds has no use, but it remains a valid bound. | `research/assignments/CDG-R001/decision.md` — branch `research/cdg-r001-coaccess-bound`, commit `a029ca2`, not on `main` |
| 3 | **Cross-version verifiable retrieval** (CDG-RQ-002) | Does content-equivalence-level proof reuse — one verified fact shared across snapshots, with per-snapshot activation and ranking state proved — offer anything beyond established persistent authenticated indexes? | No. Every block of the proposed verification object is an instance of an established mechanism: content-addressed leaves in a persistent authenticated dictionary (ISC 2001; Crosby–Wallach 2009/2011), a signed per-snapshot manifest carrying the active set and `df`/`IDF` (Pang–Mouratidis, PVLDB 2008; RFC 6962/9162 signed heads), the Pang–Mouratidis threshold completeness proof at the cutoff, and Merkle multiproof aggregation for the two-level commitment. No residual proof obligation, assumption or bound was left over, and the shareable part is not the dominant verification cost. | Stage 0's criterion was reducibility, not a count of publications. The composition adds no new obligation, so the programme closed immediately and no implementation was written. | `research/assignments/CDG-RQ-002/decision.json`, `mechanism.md`, `prior-art.md` — branch `research/cdg-rq-002-stage0`, commit `1c21bf7`, not on `main` |
| 4 | **Signed boundary cancellation** (CDG-RQ-003) | Given two revisions and a verified alignment, can a compact *signed* context representation answer **exact phrase-count differences** for every phrase length `1..L` more efficiently than recomputing the affected windows, with cancellation before query evaluation? | Exactness held (1,950,750 distinct tests, 5,852,250 API calls, 0 mismatches, author-reported), and a size bound survived repair (`S ≤ 3A + 4(L−1)`, a representation bound, not a time bound). But the representation is **+16.8% larger** than the corrected selected control (the path-compressed radix trie), and the corrected amortised cost at 128 queries is **0.511× pooled** and **0.389× median** against that control, and **0.177×** against direct recomputation, which stores nothing. On four committed report pairs it is 51.0% smaller and 1.074× faster, still below the 1.25× gate and still slower than direct counting. | G4 and G6 failed and the second committed-text family could not be collected (G8 incomplete). The mechanism does not pay for itself at 128 queries on documents of at most 16,384 tokens, and the failure ordering is monotone in `L` and edit density, so there is no unexplained regime to chase. | [`research/cdg-rq-003/decision.md`](../cdg-rq-003/decision.md), `corrected-analysis.json` |
| 5 | **Minimum sufficient evidence** (CDG-RQ-004) | What is the minimum evidence that is sufficient for an exact query contract, what is its lower bound, when is it computable exactly, and does greedy fail? | A certificate characterisation (every occurrence fully revealed, every non-occurrence blocked by one revealed mismatch), counting and structural lower bounds, an exact `O(n·2^L)` windowed DP for one phrase, and the greedy counterexample `T = aabaaaa, P = bbb` (greedy 3, optimum 2). All machine-checked on binary instances of length at most 8. | Every item landed on a known result: certificate complexity, standard counting/adversary bounds, the standard bounded-reach covering DP, and the classic set-cover greedy gap. General obligations reduce to set cover. The only non-reducible object — joint two-revision evidence, where a revealed position in one revision certifies a position in the other — is the closed SBC line, and the assignment forbids reopening it. No tight lower bound was obtained. | `research/cdg-rq-004/stage0-decision.md` — branch `research/cdg-rq-004-minimum-sufficient-evidence`, commit `a761e9f`, not on `main` |
| 6 | **String-attractor repair** (CDG-RQ-005) | Fix `T`, a minimum attractor `Γ`, and one substitution giving `T'`. Is the least number `r(T,T',Γ)` of added positions `Θ(√n)`? | The upper bound is a corollary of Lemma 2 of Fujie, Shibata, Nakashima and Inenaga, arXiv:2506.22778 (2025): the construction starts from an arbitrary `Γ` and returns `Γ ∪ A ∪ {i}`, so it *preserves* `Γ` and gives `r ≤ ⌊√n⌋ + ⌈√n⌉ + 2`. The **upper bound** is established, as a corollary of that lemma. The **lower bound** holds only in the growing-alphabet regime of the 2023 construction, so binary `Θ(√n)` is not established. This pass did not find the unrestricted `Θ(√n)` target statement stated or proved as a published theorem, and makes no such claim; the kill does not depend on the lower bound either way. | The retention-constrained problem is a minimum hitting-set formulation with preselected elements. The established upper bound follows from a published construction. This campaign identified no sufficiently distinct algorithmic contribution to justify continuation. The unrestricted lower-bound question is not resolved by this closure decision. | [`research/cdg-rq-005/decision.md`](../cdg-rq-005/decision.md), `proofs.md` |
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

The six properties are the whole input. C6 is the only candidate that also touches P3 and P6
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
passing. Read `k` as the number of removed receipts. Then `k = 0` is the vacuous case, because no operation can remove the last zero receipts, so the interesting case is `k ≥ 1`. Problem: for which `(V, k)`, `k ≥ 1`, is removal detected, when heads are published only at generation commits and receipts are issued asynchronously between them?

**(b) Strongest existing baseline.** Publish a head per receipt, or per fixed batch, at the cost of one published commitment per batching unit. Two limits apply to this baseline. A commitment per batch detects no removal inside a batch that has not been published yet, so receipts issued after the newest published commitment stay exposed. And even a commitment per receipt works only for a verifier that holds, or can independently recover, the expected commitment; a commitment that can only be read from the log itself proves nothing about the log. The present implementation publishes nothing between commits.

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

**(e) Path.** The path is a publication-cadence argument, and it separates three classes. For a receipt covered by an independently retained commitment, the expected value is available and removal is detected by a comparison. For a receipt issued after the latest such commitment, the two execution histories that differ only in that suffix are indistinguishable to `V`, so removal is not detected. For the verifier's ability to obtain the expected commitment, nothing in the log helps: the commitment must arrive by a path outside the log. The first and second classes are decided by an indistinguishability argument over two histories; the third is a retrieval-policy question. None of it is a data-structure result.

**(f) Falsification.** Exhibit a verifier state that detects deletion of the last receipt issued
after the newest published head, without any additional published commitment. Any such state would
have to record something outside the log, which is a head by another name.

**(g) One-week plan.** None is justified. The problem is decided by the indistinguishability argument in a day, and the remaining part is a decision about publication cadence and about how a verifier obtains the expected commitment. That is a contract decision, not research. This document assigns no obligation to ENG-004 or to any other engineering record.

### C2 — Retention of frames under a live receipt population

**(a) Problem.** Frames `F` are content-addressed. A generation `g` maps each revision to the set
of frames that cover its bytes. Receipts `Q = {(g, rev, [a,b))}` arrive over time. A retained set
`K ⊆ F` of total size `B` keeps a receipt live iff every frame covering its range is in `K` and
verifies. The requirement is conjunctive: a receipt counts only when **every** frame that covers it is retained, so a single retained frame is not enough. This is therefore not ordinary budgeted maximum coverage, where any one chosen element satisfies a demand. Problem: choose `K` to maximise the number of live receipts. For receipts `q ∈ Q` with covering frame sets `F_q`, the offline problem is the integer programme

```
maximise    Σ_{q ∈ Q} y_q
subject to  Σ_{f ∈ F_q} x_f ≥ |F_q| · y_q      for every q ∈ Q
            Σ_{f ∈ F} size(f) · x_f ≤ B
            x_f ∈ {0,1}    for every f ∈ F
            y_q ∈ {0,1}    for every q ∈ Q
```

so `y_q = 1` forces every frame of `q` to be retained. Online: a competitive ratio against that offline optimum, with the receipt sequence unknown. No equivalence to a named coverage problem and no complexity result is claimed here.

**(b) Strongest existing baseline.** Retain everything (the present behaviour: a missing frame is unrecoverable, and lease-aware collection is absent). At small `B` the honest baseline is "retain the newest generation only". It does not necessarily invalidate every older receipt, because frames shared with the retained generation may still cover some of them. The invalidated proportion is unknown without a receipt population.

**(c) Nearest prior art.** Pang and Mouratidis, *Authenticating the Query Results of Text Search
Engines*, PVLDB 1(1), 2008, §3.2–3.3 and §5 — free at
<http://www.vldb.org/pvldb/vol1/1453875.pdf>. They authenticate a result against a *signed snapshot
of the index* and prove completeness down to a score cutoff using a chain of Merkle trees over
prefixes of the inverted lists. **Where it does not apply:** Pang and Mouratidis authenticate results against signed index snapshots and support archived integrity proofs. Their work does not formulate the budgeted retention of superseded frames under a changing receipt population as the optimization objective.

**(d) Mechanism.** CDG's frames are shared across generations, so the cost of keeping one receipt
alive is not a page but the union of frames it touches, and that union can serve receipts from
several generations. The accounting is a union, not a sum.

**(e) Path.** The offline problem is the integer programme above. Because a receipt counts only when every frame it needs is retained, the guarantees established for ordinary maximum coverage do not automatically transfer to this formulation. The plausible contribution would be a competitive online rule for the special case where ranges nest within a generation. This pass establishes neither a hardness result nor an approximation guarantee, so no novel algorithmic contribution is demonstrated.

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
The implemented rule is `g = generation(manifest(S_t))`. Three different properties must be kept apart, because the earlier draft of this file ran them together:

- **content identity** — the retained bytes are the bytes that hash to `d`;
- **range integrity** — the bytes served for `[a,b)` are the committed bytes for that range;
- **historical generation membership** — generation `g` committed digest `d` for that source at that range.

The earlier draft proposed `C* = (d retained) ∧ (every covering frame verifies against d) ∧ (0 ≤ a < b ≤ len(source(d)))` as a candidate weakest condition, and claimed it was sufficient. **That claim is withdrawn.** `C*` does not establish historical generation membership: a state can satisfy `C*` while the named generation never committed `d` for that source, and no digest collision is needed for that, because `d` can come from a later generation or from a different source. `C*` also does not establish range integrity for the complete source, because hashing the frames of the requested range yields the digest of that range only, not the digest of the whole source; the whole-source digest needs complete reconstruction or an authenticated range mechanism. Problem: which conditions are necessary and sufficient for each of the three properties, given the state `S_t`?

**(b) Strongest existing baseline.** The implemented generation-equality rule. Generation equality alone does not establish content identity, range integrity or historical generation membership; each of the three needs its own verification check. The rule is the strongest existing baseline only together with those checks.

**(c) Nearest prior art.** Pang and Mouratidis (citation above), which authenticate a returned
result against a signed index snapshot, and RFC 9162 §§2.1.2–2.1.4, which authenticate a leaf
against a signed head by inclusion, with consistency between heads. **Where it does not apply:** with this correction, the gap is not the one the earlier draft named. RFC 9162 §2.1.4 defines consistency proofs between two tree heads, an older advertised head and a newer one, and §5.3 and §8.1.5 use them exactly for a client that already holds an older head; a verifier is not restricted to the current head. Pang and Mouratidis likewise name archived integrity proofs for later audit trails. Soundness of a claim about a committed historical object after the publisher moves on is therefore covered prior art, not an open problem. What neither supplies is a rule for a store that keeps superseded bytes but no superseded manifest. CDG needs that to be a contract over retained state, and the general form of it is the persistent authenticated dictionary reduction that CDG-RQ-002 already performed.

**(d) Mechanism.** The receipt names a *content* digest, and the store verifies that digest over the exact bytes. Byte identity therefore depends on verifying the retained object against `d`, not on the position of the reader's manifest. Range integrity depends on the range check over the served bytes, and historical membership depends on the manifest. Generation equality is an access-control and bookkeeping rule; by itself it establishes none of the three.

**(e) Path.** The earlier draft called this a three-line proof, on the ground that the commit bound the same digest to the revision. That step silently assumed the historical manifest, which is precisely what the contract must supply, so the proof does not hold. With it removed, each property needs its own mechanism: an authenticated historical manifest binds `(generation, source, digest)` for membership, and an authenticated range digest, or complete reconstruction, is needed for range integrity of the whole source. Both mechanisms are instances of the persistent authenticated dictionary reduction recorded in C5 and closed in CDG-RQ-002. No new theorem remains. The open part is a contract decision about which of the three properties the store promises, and over what retained state.

**(f) Falsification.** A state in which a receipt is accepted and the bytes returned for its range differ from the bytes the named generation committed for that source. With `C*` withdrawn, this does not need a digest collision: a state that satisfies `C*` but not historical generation membership already shows why the contract must authenticate the historical binding. Such a state would be a contract or accounting defect, not a hypothesis about a new algorithm.

**(g) One-week plan.** Not justified. The remaining content is a *contract decision* about what the store promises, and ENG-001 §6 forbids merging or porting the two receipt forms without a separately approved scope. Pursuing it would produce an engineering change dressed as research.

### C4 — Composite evidence bundle across the two receipt granularities

**(a) Problem.** Claim 1 is a span claim at generation `g`; claim 2 is a rank claim at cutoff
`c ≤ g'`. A bundle receipt would commit both and be checked as one object. Define bundle soundness
(both claims hold in the state) and bundle non-transferability (a claim cannot be moved to another
generation, source, query or cutoff). Problem: what commitment makes a bundle sound and
non-transferable, with the two claims keeping their *different* tolerances to archive advance?

**(b) Strongest existing baseline.** Two independent receipts, checked separately under their respective verification contracts. Their established guarantees remain limited to the existing engineering classifications.

**(c) Nearest prior art.** Pang and Mouratidis §3.3.2 build an embedded Merkle tree over the
entries of each block of an inverted list and then a hash chain over blocks, signing only the first
block's digest: nesting one commitment inside another is their construction. RFC 9162 §2.1.4
supplies aggregation and consistency between commitments. **Where it does not apply:** their nested commitment authenticates one kind of object (list entries) against one signed root. A second root with a different advance rule is not covered. RFC 9162 §2.1.4 does express a second root's advance as a consistency check between an older head and a newer one, but that link does not make a combined object sound: combining two commitments cannot establish the soundness of either component.

**(d) Mechanism.** The two forms have incompatible tolerances: the span form demands generation
equality, the rank form tolerates a newer archive. A bundle would have to state which tolerance
applies to which half.

**(e) Path.** The visible statement is a conditional conjunction, not a theorem about hashing. If both component receipts are independently valid under their own verification contracts, and if both halves are verified explicitly, then bundle soundness follows from a hash that binds the pair. Three conditions are assumptions here, not results: a domain-separated and unambiguous encoding of the two canonical bodies, so that no two distinct claim pairs encode to the same input; collision resistance of the hash; and separate verification of both halves, because one hash over two bodies cannot make a false half true. A hash over two canonical bodies is not injective, so any binding claim is conditional on the first two conditions.

**(f) Falsification.** A bundle that verifies while one half is false. That could come from a component-verification defect, not only from a pair-binding or encoding defect. Either way it is a defect in a component or in the binding, not a research finding.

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

**(d) Mechanism.** The count over a prefix is a sum of per-revision contributions, and a deletion is a point update on the deleted revision's contribution. This holds while earlier revisions are deleted, not edited in place. A mutation of an earlier position would change a contribution that the prefix already summed, and it would need a different treatment that this pass did not develop. The paper's completeness proof is about postings order, not about prefix aggregation.

**(e) Path.** For a fixed query, with per-event count contributions available, a segment tree over the revision order answers this. Each segment stores its total contribution and its maximum prefix sum, merged as `total = total_L + total_R` and `maxpre = max(maxpre_L, total_L + maxpre_R)`. A prefix sum is then a standard descent, and the first crossing of a threshold is found by a logarithmic search guided by `maxpre`. This is an upper bound: it bounds time and state from above. Three limits apply. Per-query occurrence counting, which produces the contributions, is outside the logarithmic bound and dominates the cost. Persistence adds storage that is not accounted for here. And nothing in the construction is a minimum-state characterisation, so the minimum-state part of the question stays open.

**(f) Falsification.** A lower bound on the state needed to answer the first-crossing form exactly, showing that the segment tree over-retains. The construction bounds time and state from above, so a lower bound would not contradict it. No such bound was sought here, and it is standard lower-bound work of the kind CDG-RQ-004 already covers.

**(g) One-week plan.** Not justified. The construction is a standard range tree that bounds time and state from above, and the mechanism-level comparison to the closed count-difference line would reopen CDG-RQ-003 by substituting a data structure for a representation — a change of object, not a new question.

---

## 4. Step 4 — the kill list

Every candidate is killed by the owner's own criteria, not by taste.

| Candidate | Killed because | Rule applied |
| --- | --- | --- |
| C1 receipt-log completeness | Removal inside an unpublished batch, or for a verifier that cannot obtain the expected commitment, is not reachable by any property of the log. The only levers are publication cadence and a retrieval path for the expected commitment, and the audited-log work already states the requirement. No theorem survives that is not the indistinguishability argument. | Collapses to a known result; the open part is a contract and retrieval-policy decision. |
| C2 retention under live receipts | The necessary empirical evidence is unavailable: no receipt-use trace exists (no real read or edit history; synthetic-only claims are refused). The objective is budgeted selection with conjunctive requirements, and this pass establishes no novel algorithmic contribution for it. The integer programme is an exact optimization formulation; no approximation or online guarantee is established here. | Needs a new dataset; no novel algorithmic contribution established. The prior art is not claimed to be a complete reduction. |
| C3 span-receipt portability | The candidate condition `C*` is insufficient. Sound verification requires an authenticated historical membership binding and adequate verification of the requested bytes, through complete reconstruction or an authenticated range mechanism. The identified mechanisms fall within the previously recorded authenticated-data-structure reduction. No new algorithmic contribution has been established. | Collapses to a known result; it is a repair, not research. |
| C4 composite evidence bundle | A hash over two canonical bodies, whose binding is conditional on an unambiguous encoding and on collision resistance; nesting is Chain-MHT applied twice; bundle soundness needs two independently valid receipts and adds no obligation, while the bundle implies that the two forms compose. | Collapses to a known result; contradicts a documented boundary. |
| C5 cross-generation identity class | Identical to CDG-RQ-002, which closed by exact reduction. No materially new question. | Reopens a closed campaign. |
| C6 exact historical answers | A segment tree with point updates for first crossing: an upper-bound construction for a fixed query over an append-only deletion history, which leaves per-query occurrence counting outside the logarithmic bound and leaves the minimum-state question open. The comparison to the closed count-difference line changes the object, not the question. | Collapses to a known result; reopens closed territory. |

Two further points about the kill list. First, each candidate that reduces to engineering names the existing record whose boundary it approaches: C1 is adjacent to the receipt-tail work that ENG-004 covers, and C3 and C4 are the receipt contract decided in ENG-001 §6. This document adds no obligation to those records, changes no engineering sequence, and does not claim that any of them is already sufficient for receipt-tail completeness. Second, no candidate was killed for
being hard. The kills are reductions, missing data, or closed-line violations, each stated.

---

## 5. Step 5 — design note

**None.** No candidate survived, so a design note is not written. Writing one for a killed
candidate would give it a status the evidence does not support.

**Decision.** The programme stays closed for algorithm discovery. Maintenance and reproducibility continue. This document adds no obligation to any engineering record and changes no established engineering sequence. Each record already in place, and its owner, decides its own scope under its own approval.

---

## 6. What would change this verdict

There are two currently identified potential triggers. They are not a closed list of all possible evidence, and neither one is a promise that a new Stage 0 would follow.

1. **A reproducible violation of the declared exact-reconstruction contract.** A state in which a receipt is accepted and the bytes returned for its range differ from the bytes the named generation committed for that source, with historical generation membership established independently and the applicable failure model stated. The earlier draft phrased this trigger as a counterexample to C3's soundness implication, which leaned on the withdrawn `C*` condition, so it is restated here against the contract CDG actually declares. A violation would justify engineering triage under the existing records. It would not by itself justify algorithmic research.
2. **A real receipt-use trace from a deployed store.** A trace of issued receipts with arrival times, generations and ranges — not a synthetic generator — would give C2 content. It is a prerequisite for reconsidering C2, not evidence of novelty: acquiring a trace would not establish that C2's objective has a novel algorithmic contribution, and the four-part reopening test would still have to be satisfied. Under the current rules such a trace is not admissible without owner authorisation.

Neither trigger exists. Neither trigger authorises acquisition of data, implementation, experimentation or the reopening of any campaign. Any future Stage 0 needs independent review against the four-part reopening test and explicit authorisation from the owner. Nothing in this document asserts that either trigger is likely.

---

## 7. Literature actually opened

Only sources opened during this pass are cited as prior art. For each, the part read is stated, so
a reader can check the claim against the same text.

| Citation | Read | Used for |
| --- | --- | --- |
| Crosby, Wallach. *Efficient Data Structures for Tamper-Evident Logging.* USENIX Security 2009. <https://www.usenix.org/legacy/event/sec09/tech/full_papers/crosby.pdf> | §§1–3, the space/time trade-off section, §7, §8 | C1 |
| RFC 9162, *Certificate Transparency Version 2.0.* <https://www.rfc-editor.org/rfc/rfc9162.html> | §§1.3, 2.1.2–2.1.4, 4.1, 4.5, 4.10, 5.1–5.6, 8.1.5 | C1, C3, C4 |
| Pang, Mouratidis. *Authenticating the Query Results of Text Search Engines.* PVLDB 1(1), 2008. <http://www.vldb.org/pvldb/vol1/1453875.pdf> | Abstract, §3.2, §3.3.1–3.3.2, §5, and the performance paragraph on authentication overhead | C2, C3, C4, C6 |

The survey by Zhang, Dong and Wang, arXiv:1808.08313, was cited in the earlier draft for a freshness goal. Its full text was never opened, and a reviewer could not retrieve it. The citation is therefore removed, and no claim in this file depends on it.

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
2. **Note the boundary of this document.** C1 is adjacent to the receipt-tail work that ENG-004 covers, and C3 touches the receipt contract in ENG-001 §6. This document starts no work on either, assigns no new obligation to either record, and does not claim that either is already sufficient for receipt-tail completeness.
3. **Authorise nothing from this document.** There is no Stage 1, no protocol, no dataset, no schema change, and no revision root. Any future Stage 0 requires qualifying new evidence, independent review against the four-part reopening test, and explicit owner authorisation. The two potential triggers identified in Section 6 are illustrative, not exhaustive.
