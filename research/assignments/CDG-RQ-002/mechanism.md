# CDG-RQ-002 Stage 0: candidate mechanism and reduction

**Scope.** Design and analysis only. Nothing here is implemented, and no
production code was written. This document specifies the candidate construction
so that the Stage 0 test — *can it be reduced to established mechanisms?* — can
be checked against something concrete rather than a slogan.

**Result.** It can be. The reduction is in §9.

## 1. Data model

- **Content class.** A document's exact bytes define a class
  `c = H(bytes)`. Two revisions with identical bytes are the same class.
  Content classes are the sharing unit.
- **Fact record** `F(c)` for a class: the postings of the tokenised text
  (term → positions), the token count, the byte length, and the source-byte
  ranges of each addressable span with a hash of each span.
- **Revision.** `(doc_id, version, c)` — a logical document version bound to a
  content class.
- **Snapshot** `s`: the set of active revisions `A_s`, each revision's
  multiplicity (the same class may appear under several doc ids), the corpus
  statistics `df_s(t)`, `N_s`, `avgdl_s`, and the ranking parameters.
- **Anchor.** A trusted commitment to facts: an append-only **fact log** of
  `(c, H(F(c)))` and a signed **snapshot head** `H_s`.

## 2. Algorithms

**`CommitClass(bytes) -> (c, F(c), digest)`**
1. `c <- H(bytes)`; build `F(c)` from the declared tokeniser and span map.
2. Publish `(c, H(F(c)))` by appending to the fact log. The log is the only
   place where a fact becomes usable.

**`CommitSnapshot(s) -> H_s`**
1. Build `ActiveMap(s)`: sorted `(c, mult)` pairs over `A_s`, with one leaf per
   `(doc_id, version, c)` binding revision to class.
2. Build `StatsMap(s)`: `N_s`, each `df_s(t)` over the union of terms in `A_s`,
   `avgdl_s`.
3. Set `H_s <- Sign_pub( s, Root(ActiveMap(s)), Root(StatsMap(s)),
   FactLogCheckpoint, params )`.
4. Publish `H_s`. Any client may replay the log and check the checkpoint.

**`Prove(s, q, k) -> (results, VO)`**
1. Filter to active revisions; score each candidate with the declared ranking
   function using `StatsMap(s)`.
2. Take the top `k` by (score desc, `doc_id` asc).
3. Assemble the verification object (§3): per returned revision the class fact
   proof, the score inputs, the span hashes; per query term the frontier
   (cut-off) entries and the active-set structure that orders them; the
   statistics proofs; the head proof.
4. Return `results` and `VO`.

**`Verify(H_s, q, k, results, VO) -> accept | reject`**
1. Check `H_s` under the trusted key (and the log checkpoint, if the verifier
   holds one).
2. Check the active-set and statistics inclusion proofs against `H_s`.
3. Recompute each returned document's score from the returned frequencies and
   the proven statistics; check order and the tie-break.
4. Check each returned revision is active once, and that the class fact proof
   matches the committed `H(F(c))` and the returned span bytes.
5. Check the frontier: for every query term, the proven cut-off bound plus the
   proven statistics imply `S(d|Q) <= S_k` for every non-returned active
   document `d`. Reject otherwise.

## 3. Proof contents (the verification object)

| Block | Contents | Bound to |
| --- | --- | --- |
| Results | returned revisions `(doc_id, version, c)`, per-term frequencies, span byte ranges, span hashes | snapshot head |
| Fact proofs | Merkle path from `H(F(c))` to the fact-log checkpoint, plus the fact record portions used | fact log |
| Activation | inclusion proof for each returned revision in `ActiveMap(s)`; non-inclusion proof for revisions of the same `doc_id` that are not active | snapshot head |
| Statistics | `df_s(t)` for each query term, `N_s`, `avgdl_s`, parameters | snapshot head |
| Frontier | per term, the ordered posting cut-off entries that dominate every unreturned candidate, with their class bindings | snapshot head |
| Head | signature over `H_s`; consistency proof from the verifier's previous head | trusted key / log |

## 4. Trust assumptions

- The **server is untrusted**: it may omit, reorder, replay, forge or splice
  results and proofs.
- The **publisher key is trusted**, and the fact log may be made append-only
  and publicly auditable (transparency-log style).
- Primitives: collision-resistant hash, EUF-CMA signature. No trusted hardware,
  no secret state on the server, no zero-knowledge requirement.
- **Freshness** exists only relative to the head the verifier trusts. A verifier
  that holds no head must obtain one out of band. This is a stated limit, not a
  solved problem.

## 5. Verifier state

- The trusted publisher key and the declared ranking function.
- The current signed head (or a log checkpoint).
- Optional caches: verified class digests, verified statistics, the parsed
  frontier for repeated queries.
- No index material, no per-snapshot delta, no corpus.

## 6. Exact query semantics

- **Matching.** Exact term matching under the declared tokeniser and case
  folding. No stemming, no synonyms, no fuzzy match. Past boolean or ranked
  retrieval outside that declaration is out of scope.
- **Scoring.** Declared BM25 with snapshot `df_s`, `N_s`, `avgdl_s` and fixed
  parameters; the formula and parameters are part of the protocol version.
- **Result.** The `k` active revisions with the highest score; ties broken by
  `doc_id` ascending, then version ascending. A version that is not active in
  `s` is never returned.
- **Completeness statement proved.** For every active revision `r` not returned,
  `score(r) <= score(k-th returned)`. This is the Pang–Mouratidis correctness
  notion for ranked results, restricted to one snapshot.
- **Explicitly not proved.** That the ranking is semantically good; that the
  snapshot is the newest one; that the publisher honestly chose the ranking
  parameters (only that the returned answer is the exact top-k of the
  committed snapshot under them).

## 7. Strongest known equivalent incumbent

`INC`: a persistent authenticated dictionary over content-addressed fact leaves,
plus a signed per-snapshot manifest, plus a threshold completeness proof.

| Layer | Construction | Source |
| --- | --- | --- |
| Immutable facts, versioned | persistent authenticated dictionary (vnode tree or history tree) over `H(F(c))` | Anagnostopoulos–Goodrich–Tamassia, ISC 2001; Crosby–Wallach, USENIX Security 2009, TISSEC 2011 |
| Snapshot binding | signed per-snapshot head over active map, statistics and parameters | RFC 6962/9162 heads; P&M 2008 signs `f_t` per term |
| Ranked completeness | frontier/cut-off proof with score bounds | Pang & Mouratidis, PVLDB 2008 |
| Set completeness (if required) | accumulator subset/completeness witnesses | Goodrich et al., PVLDB 2012 |
| Batch verification | Merkle multiproofs, updatable batch proofs | compact multiproofs 2020; Reckle, ePrint 2024/493 |
| Freshness | consistency proofs between heads; one on-chain/anchored digest | RFC 9162; Liang–Li–Shin, FGCS 2024 |

`INC` answers the same queries, under the same trust model, with the same
guarantees, and its verifier holds the same state (a key and a head).

## 8. What the candidate adds, in one sentence

It names the sharing unit "exact content class" instead of "leaf", and splits the
commitment into a fact layer and a snapshot layer.

## 9. Reduction

| Candidate element | Reduces to | Why the reduction is faithful |
| --- | --- | --- |
| Content class `c = H(bytes)` | content-addressed leaf / ordinary content deduplication | Identical bytes already collapse to one leaf in any content-addressed store; dedup is the standard reason (and the standard method) for sharing |
| `F(c)` committed once, reused by every snapshot containing `c` | a dictionary entry in a **persistent authenticated dictionary** | PADs already answer "is this entry present, and what is it, at version v" with `O(log n)` proofs and share unchanged structure between versions |
| `ActiveMap(s)`, `StatsMap(s)` proved per snapshot | **per-snapshot signed manifest**, the same object as P&M's per-term signature carrying `f_t`, plus a CT-style head | P&M already binds statistics to the answer's authenticity; the manifest only makes the binding explicit |
| Frontier/cut-off block | **P&M threshold proof** | The completeness argument is literally P&M's: returned scores, candidate bounds, cut-off, all under signed statistics |
| Fact proof + active proof per result | **Merkle multiproof** over two committed maps | Multiproofs already merge shared paths within one verification; two roots instead of one is a standard two-level commitment |
| Reuse across snapshots | PAD node sharing, consistency proofs, cached frontier, Reckle-style updatable batches | Every one of these is published; content addressing changes the leaf key, not the mechanism |
| Head consistency | RFC 9162 consistency proofs / history-tree incremental proofs | Established |

**No residual proof obligation.** The three-way split does not create a new
statement that must be proved, a new assumption, or a new bound. Every block of
the verification object is an instance of one of: persistent authenticated
indexing, content deduplication, multiproof aggregation, or a signed per-snapshot
manifest with a threshold proof. Memoization of verified facts is also covered:
`INC`'s verifier cache is the same object as the candidate's cache of verified
class digests.

**Additional reduction pressure.** The part that cannot be shared is the part
that carries the guarantee: whenever the active set or a statistic changes, the
ordered frontier and the score bounds are re-derived for that snapshot. So the
content-class layer saves proof bytes for the *facts*, not for the *completeness
argument*, and the "cheaper verification than a conventional authenticated index"
claim has to win on a term that the incumbent already optimises with PAD
structural sharing.

## 10. What would have counted as differentiation

Any one of these would have kept the question open. None was found or derived:

1. A proof obligation that cannot be discharged by the primitives above — for
   example, cross-snapshot aggregate completeness that stays sound without
   per-snapshot ordered postings.
2. A lower bound showing that content-class sharing beats PAD node sharing
   asymptotically under the same trust model.
3. A new binding problem created by reuse — for example, a soundness gap when a
   fact leaf is shared across snapshots — with a primitive that closes it.

## 11. Stage 0 conclusion

The construction is a competent integration of established mechanisms. The
programme closes, per the Stage 0 kill rule. An implementation would test
engineering, not differentiation, and the assignment authorises no
implementation.
