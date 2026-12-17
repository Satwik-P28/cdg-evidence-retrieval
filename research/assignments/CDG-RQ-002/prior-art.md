# CDG-RQ-002 Stage 0: prior-art differentiation

**Question.** Does content-equivalence-level proof reuse offer anything beyond
established persistent authenticated indexes?

**Stage 0 scope.** Prior-art differentiation only. No implementation, no
benchmark, no dataset. Two researcher passes were used (the authorised budget).

**Verdict (argued here, decided in `decision.json`): the hypothesis is subsumed
by the composition of established mechanisms. Close the programme.**

## 1. What the question needs to beat

The proposed mechanism, as stated by the reviewer, is a three-part proof
obligation:

1. **Immutable facts** — content identity, term occurrences, token positions,
   source-byte ranges — shared across snapshots at exact-content equivalence
   level.
2. **Snapshot-dependent facts** — active revisions, multiplicity, corpus
   statistics, ranking thresholds — proven per snapshot.
3. **Completeness facts** — evidence that no omitted candidate could outrank the
   returned results.

The bar is not "has anyone published this exact combination". The bar is
reducibility: if each part, and the way they compose, is an instance of an
established mechanism, the mechanism is an integration and the programme closes.

## 2. The listed prior art, and what each already does

| Work | What it establishes | Bearing on the hypothesis |
| --- | --- | --- |
| **Pang & Mouratidis, "Authenticating the query results of text search engines", PVLDB 1(1), 2008** | Formally defines a correct ranked result: entries ordered by non-increasing score, **and for every non-returned document `S(d|Q) <= S(R.d_r)`**. Proof (verification object) carries returned-document term frequencies, candidate frequencies, per-list cut-off/threshold entries, and a **per-term signature that embeds the document frequency `f_t`**, over block-chained Merkle trees of inverted lists. Verifier holds only the owner's public key. Freshness is explicitly out of scope. | This *is* part 3, for a single index version. The threshold argument does not need a content-class notion. Note that `f_t` sits inside the signature: statistics and postings are already combined per version, which is the opposite of the proposed separation but proves the obligation is satisfiable without it. |
| **Goodrich et al., PVLDB 5(10), 2012** | Set completeness for conjunctive keyword search with accumulators and subset/completeness witnesses; proof size independent of corpus size. States explicitly that it verifies correctness and completeness but **not ranking**. | Shows the set-completeness half is standard, and that ranking verification was already identified as separate work. |
| **Anagnostopoulos, Goodrich, Tamassia, "Persistent authenticated dictionaries", ISC 2001** | Authenticated existence and non-existence proofs for a dictionary **at any past version**; `O(log n)` update, `O(log m)` historical query. | Part 1's cross-version reuse is exactly a persistent authenticated dictionary over content-addressed keys. |
| **Crosby & Wallach, USENIX Security 2009 (history tree)** | Versioned Merkle tree with membership and **incremental/consistency proofs**; partial proof sizes shrink once an auditor has cached a frontier. | Cross-version proof sharing is structural and already amortised through verifier state. |
| **Crosby & Wallach, ACM TISSEC 2011 (PAD costs)** | Tree PADs share unchanged subtrees between versions; tuple PADs give `O(1)` proofs with no structural sharing. | Confirms the sharing mechanism the hypothesis proposes *is* the tree-PAD mechanism. |
| **Tamassia & Triandopoulos, "On the cost of authenticated data structures", 2005** | `Omega(log n)` lower bound on authenticated dictionary lookup cost; hashing-based authentication equivalent to comparison search. | Sets the proof-size baseline any "cheaper verification" claim must beat. |
| **Liang, Li & Shin, "Dynamic authenticated keyword search in hybrid-storage blockchain", FGCS 155, 2024** | Soundness, completeness **and freshness** for keyword match sets; constant-size membership proofs; one on-chain digest. | The freshness/anchoring half is established; ranking is not in scope there. |
| **Navarro, Puglisi & Sirén, "Document retrieval on repetitive string collections", ACM TOIS 2017** | Exploits exact and near-exact repetition for space and query time (interleaved LCPs, precomputed document lists). | Proves the *sharing unit* is natural for retrieval, and that it has no cryptographic role there. |
| **Temporal range queries over versioned text (2011)** | Retrieval over versioned text collections by time range. | Retrieval-side treatment of versions; no authentication obligation. |
| **Instance-optimized data layouts (2021); Pando (2023)** | Layout and correlation-aware physical design for read cost. | Storage/layout lineage, not verification. |
| **SQLite FTS5 contentless indexes** | Removes duplicated indexed plaintext from an FTS index. | Established implementation fact; no proof content. |

## 3. Additional prior art found that is closer than the listed set

These were found in the two researcher passes and matter for the reduction.

- **Merkle multiproofs (compact multiproofs 2020; Polytope 2023; Reckle Trees,
  ePrint 2024/493; PICKLE 2026).** Batching and *updatable* batch proofs that
  keep previously computed recursive proofs across leaf changes. Sharing is by
  tree position and shared ancestry, and Reckle shares across an evolving tree.
- **Content-defined Merkle trees (2021).** Node boundaries defined by content so
  hashes stay stable across versions. Purpose: sync and delta transfer, not
  query-result verification.
- **Smaran, "Serving authenticated time-travel queries", SOSP 2026.** Merkleized
  segment tree plus KZG vector commitments, constant-size proofs for a
  historical range, and **versioned vector commitments introduced explicitly to
  avoid redundancy**, with a client that reuses past monitoring results and
  cached nodes. Key-value record versions, no terms, no df, no ranking, and the
  redundancy removed is *temporal* (inactive epochs), not content identity.
- **V3DB, PVLDB 19, 2026.** Per-snapshot ZK proof that a top-k vector-search
  answer equals a fixed pipeline's output on a committed snapshot; states that
  the proof does not authorise the snapshot.
- **VeriTS (2026).** Client caches verified nodes and the server ships a delta
  proof for overlapping windows: amortisation keyed by *time window*, not by
  content.
- **Aardvark, USENIX Security 2022.** Versioned dictionary where stale proofs
  validate against prior snapshots through a modification cache.
- **Versioned IR reuse without cryptography.** CIKM 2016 keeps a
  fragment-to-version reuse table so identical fragments are indexed once; SIRI
  (2020) deduplicates index pages across versions; arXiv:2411.04051 recomputes
  df per timestamp and stores a result-set hash for reproducibility.
- **Proofs of ownership / deduplicated storage auditing (CCS 2011 and later).**
  Prove possession or intactness of a stored copy, not a retrieval result.

## 4. Is the combination already covered?

**No single work covers the exact combination.** The two researcher passes agree
on this, and both flag that two of the closest items (Smaran, V3DB) are recent
and were read from abstracts or preprints.

**But every claim the combination needs is covered, separately and in the exact
form the composition uses:**

| Proposed obligation | Established mechanism that discharges it |
| --- | --- |
| Immutable fact shared across snapshots | Content-addressed leaf in a persistent authenticated dictionary (ISC 2001; history tree 2009; tree-PAD sharing 2011) |
| Snapshot-dependent facts | Signed per-snapshot head committing the active set, multiplicity, statistics and ranking parameters (RFC 9162/6962 style heads; P&M 2008 already signs `f_t`) |
| Completeness of ranked results | P&M 2008 threshold/cut-off proof; set completeness from Goodrich et al. 2012 where needed |
| Proof reuse within a verification | Merkle multiproofs (2020–2026) |
| Proof reuse across versions | PAD node sharing, consistency proofs, cached frontier; Reckle updatable batch proofs; Smaran's versioned commitments |
| Binding a reused fact to a snapshot | Two-level commitment: fact leaf hash plus snapshot root over the active class map. Standard. |

There is no proof obligation left that needs a new primitive, a new hardness
assumption, or a new lower bound. The proposed tri-partition is a *description*
of a two-level commitment plus a threshold-completeness proof. That is exactly
the "application of established mechanisms" case that Stage 0 is written to
kill.

Two secondary findings support the same conclusion rather than rescuing it:

- The per-snapshot completeness structure — ordered postings per term at that
  snapshot, with df-dependent score bounds — changes whenever the active set or
  a statistic changes. The shareable immutable part is therefore not the
  dominant cost of a proof, which weakens the "cheaper than a conventional
  authenticated index" motivation before any measurement.
- Where cross-version sharing has been built, it is by *structure* (persistent
  nodes, append-only consistency, temporal epochs), not by content identity.
  That is a design choice, not an open problem: a content-addressed leaf is
  still a leaf in the same persistent tree.

## 5. What was not found, and what that does and does not mean

- Not found: any paper that reuses **text-index proof material** by exact content
  class across snapshots, or that states the immutable/snapshot-dependent/
  completeness split for an adversarial verifier.
- Not found: a cost model or measurement for such reuse over a versioned text
  corpus.
- These are absence-of-evidence findings from two searched passes, not proofs of
  absence. They do not change the Stage 0 decision, because the decision turns on
  reducibility, and the reduction is a construction argument, not a literature
  count.
- Unverified details: the 2024 dynamic-SSE paper's completeness data structure
  (paywalled); the 2026 systems above (abstract/preprint only).

## 6. Differentiation verdict

**Not differentiated.** The strongest known equivalent incumbent — a persistent
authenticated dictionary over content-addressed fact leaves, a signed
per-snapshot manifest carrying the active set and statistics, and a
Pang–Mouratidis threshold proof for ranked completeness, batched with Merkle
multiproofs — provides the same interface and the same guarantees with
established mechanisms only.

The construction is written out in `mechanism.md` together with the explicit
reduction, and the decision is recorded in `decision.json`.
