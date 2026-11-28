# Formal correctness

What the implementation actually guarantees, why, and what it does not. Every proposition below
is tied to code in `experiments/round-151/joint_archive.py` (writer, ranking, receipts),
`experiments/round-137/transactional_pack.py` (frames, recovery) or
`experiments/round-120/active_rank.py` (active index), and to an executed test in
`experiments/round-206/tests/test_formal.py`.

Status legend: **proved** — follows from the code and the stated codec assumption;
**verified** — checked exhaustively on the evaluated corpora, not derived; **not claimed** —
outside what the implementation or evaluation supports.

## Definitions

**D1 Revision identity.** A revision is a triple `(a, i, g)`: document identifier `a`,
within-document ordinal `i ≥ 0` (contiguous from 0), and append-only generation `g ≥ 1` that is
unique and increasing over the whole archive. The bytes are `x_{a,i} ∈ Σ*` (UTF-8), with
`n = |x|`, digest `H(x)` = SHA-256, and an optional dependency parent `(a,j)` with `j < i`.

**D2 Validity interval.** For each revision, `[start_g, end_g)` with `start_g = g` and
`end_g = min{g' > g : (a, i+1) at g'}` or NULL if no newer ordinal of the same document exists.
`end_g` is set by an AFTER INSERT trigger on the rank ledger, so it is written in the same
transaction that makes the superseding revision visible.

**D3 Active population at cutoff c.** `A(c) = {(a,i) : start_g ≤ c < end_g}` (NULL end = ∞). Because
ordinals are contiguous and each insert closes exactly the previous interval, `A(c)` contains
exactly one revision per document that has any revision with generation ≤ c.

**D4 Content equivalence class.** For cutoff c, `cid(x)` is the catalog identifier of the byte
string `x` (deduplicated by SHA-256 of the content). Two revisions with identical bytes share a
`cid`; the map `content_map(g) = cid` is total on retained revisions.

**D5 Historical statistics.** With `df_c(t)` the number of *active revisions* whose content
contains term `t`, `N_c = |{a : ∃(a,i) ∈ A(c)}|`, `T_c = Σ_{(a,i)∈A(c)} dl(a,i)`, and
`dl` the tokenizer length, the historical BM25 for query terms `t_1..t_k` is

```
score(d, c) = Σ_j idf(t_j, c) · tf(t_j, d) · (k1+1) / (tf(t_j,d) + k1·(1 − b + b·dl(d)/avgdl(c)))
idf(t,c)    = log((N_c − df_c(t) + 0.5) / (df_c(t) + 0.5))          clamped at 1e-6
avgdl(c)    = T_c / N_c,   k1 = 1.2,  b = 0.75
```

Ranking is ascending by score, ties broken by increasing generation. The contract is distinct
unweighted quoted phrases with AND/OR composition, top 10 — not arbitrary FTS5 grammar.

**D6 Bounded source dependency.** A stored revision is either a literal frame `F(x)` (depth 0) or
a dictionary frame `D(x | b)` where `b` is the raw source of an earlier revision of the same
document (depth 1). The writer admits `b` only when all three hold:

```
(1) |b| + |x|            ≤ 2.5 · |x|
(2) |D(x|b)|             ≤ 0.8 · |F(x)|
(3) |F(b)| + |D(x|b)|    ≤ 1.5 · |F(x)|
```

**D7 Evidence commitment.** A receipt binds `(cutoff, normalized query, scorer contract, prefix
commitment, N_c, T_c, df per phrase, and for each hit: generation, ordinal, source digest,
hexadecimal score)`. Its digest is `H(canonical(receipt))`. Replay reissues the query and
reconstructs every hit source, comparing both the receipt body and the reconstructed digest.

**D8 Score convention and ranking order.** `positive_score(tf, dl, avg, idf)` returns the
non-negative BM25 magnitude for one term; a document's score is the weighted sum of those
magnitudes, and candidates are ordered by `(-score, docid)` ascending — best first, ties broken by
document identifier. SQLite FTS5's `bm25()` returns the *negated* magnitude, so its own ascending
order is also best-first. The conventions agree up to sign, and rank parity is asserted on the
emitted order, never on the sign of a float (`rank_replay.py`, `tools.expression`).

## Trust assumptions

Two cryptographic assumptions and one environmental assumption carry the integrity claims. None is
discharged by measurement, and all three are stated in the paper.

1. **Source identity is SHA-256.** Reconstruction equality, content deduplication, quotient
   identities and receipt bodies all compare SHA-256 digests. The evaluation additionally compares
   the reconstructed bytes to the original bytes, so a collision would have to survive both.
2. **Receipts are commitments, not signatures.** A receipt proves that the writing node committed
   to a digest chain, and tampering with the stored body is detected against that chain (P6). It
   does not prove *who* wrote it. Authentication requires the head digest to be retained outside
   the archive (R144's external digest); v1 receipts without external retention prove internal
   consistency only.
3. **Cooperating writers, ordered by generation.** The append path assumes writers that do not
   write concurrently to the same revision, and a filesystem that does not reorder acknowledged
   writes. Process death is tested; power loss is not, and D2's ordering is by explicit generation
   rather than wall-clock time, so no clock agreement between writers is assumed.

## Propositions

### P1 — Exact reconstruction (proved, given a lossless codec)

*Claim.* For every retained `(a,i)`, `recover(db, fd, a, i)` returns `x_{a,i}` exactly, or raises.

*Proof.* By induction on `g`. A depth-0 revision stores `F(x)`; decoding yields `x` because the
codec is lossless (assumption). A depth-1 revision stores `D(x|b)` and its parent ordinal `j < i`;
by the induction hypothesis `b = x_{a,j}` is recovered exactly, and dictionary decoding yields
`x`. Before returning, `recover` checks `len(raw) == n` and `SHA-256(raw) == digest`; on any
mismatch it raises rather than returning. ∎

*Assumption.* Zstandard frames are deterministic and lossless, and SHA-256 is collision-resistant.
Both are external assumptions; the test `test_corrupted_source_frame_is_rejected_not_silently_decoded`
shows that a single flipped byte inside a frame produces a rejection, not a wrong answer.

*Scope.* This is a correctness property, not an availability one: a corrupted archive is detected,
not repaired.

### P2 — Logical decoded-byte bound (proved; an admission inequality, not a theorem about storage)

*Claim.* For every admitted revision, the decoder reads at most `2.5·|x|` source bytes and at
most `1.5·|F(x)|` compressed-frame bytes.

*Proof.* A depth-0 revision decodes `|x|` bytes. A depth-1 revision decodes `|b| + |x|`, and
condition (1) bounds this by `2.5·|x|`. Frame activation is `|F(b)| + |D(x|b)|`, bounded by
condition (3). The constants are the writer's admission thresholds, so the bound is true by
construction; it is not a theorem about any optimal codec. ∎

*Scope.* Logical payload bytes only. It says nothing about SQLite page reads, memory allocation,
CPU time, or device IO. `test_small_child_with_large_parent_keeps_admission_bounds` exercises the
boundary: a 60-byte child against a 60 KiB parent violates (1), is refused, and is stored as a
literal.

### P3 — Compressed-frame activation bound (proved)

Same argument as P2, condition (3). Reported per request as
`activated_source_bytes`; the maximum observed value on the evaluated corpora is 1.26×
(R206 Django) and 1.47× (R206 Flask), within the 1.5× admission limit.

### P4 — Ranking equivalence under the query contract (proved for the statistics; verified for the scores)

*Claim (statistics).* At every cutoff c, `df_c`, `N_c` and `T_c` computed from validity intervals
equal those of a native index rebuilt over exactly the active revisions.

*Proof.* By D3 the active set is exactly one revision per document, so
`df_c(t) = Σ_{(a,i)∈A(c)} [t ∈ x_{a,i}]` and `T_c = Σ_{(a,i)∈A(c)} dl(a,i)`. The ledger stores
`(n, tokens)` per generation, updated by the same trigger that closes the previous interval, so
the cumulative values at `g = c` are exactly those sums (induction on g; the trigger body is the
only writer of `active_stats`). ∎

*Claim (scores).* For the implemented BF25 formulation, the score vector equals FTS5's
`bm25()` on the same active index. This is **verified, not proved**: the arithmetic is
re-implemented in Python with a different floating-point association than FTS5's C loop, so
bit-equality is an empirical result. It holds with zero observed error on every evaluated
`(cutoff, query)` pair — 6 arms × 2 corpora in R181, 4 arms × 2 corpora in R206 (320 comparisons
each), 192 + 144 independent-oracle comparisons in the R206 drift study.

*Scope.* The contract is quoted phrases with AND/OR and top-10, not arbitrary FTS5 grammar.
Ties are resolved by generation, which matches FTS5's rowid tie-break only because generation is
the FTS5 rowid in this schema; `test_overlapping_phrases_and_ranking_ties` checks this.

### P5 — Active multiplicity in quotient indexing (proved)

*Claim.* For a content class `C` with `m_C(c) = |{g : content_map(g) = C, g active at c}|`, the
quotient index computes `df_c(t) = Σ_C m_C(c)·[t ∈ content(C)]`, and `N_c`, `T_c` unchanged.

*Proof.* All revisions in `C` have identical bytes, hence identical term sets and identical `dl`.
Therefore `Σ_{(a,i)∈A(c)} [t ∈ x] = Σ_C m_C(c)·[t ∈ C]`. The implementation joins `content_map`
to `validity` and counts each active generation (not each class), which is this sum; the score for
a class is computed once and the class contributes `m_C(c)` documents to `N_c`. ∎

*Scope.* This is where naive quotient indexing fails: counting distinct contents instead of active
revisions would understate `df` and change the ranking. `test_quotient_index_counts_active_revision_multiplicity`
checks two active revisions sharing content plus one distinct document. The empirical check is
R150/R152's exact per-query `df` equality.

### P6 — Receipt integrity under replay (proved for tamper detection; not for authenticity)

*Claim.* A modified receipt body is rejected by `batch()`.

*Proof.* `batch` recomputes `H(canonical(body))` and compares it to the stored digest before
replaying; `test_tampered_receipt_body_is_rejected` mutates a score and observes rejection. ∎

*Not claimed.* A receipt is not a signature. Replacing the receipt *and* its digest is
undetectable without an externally trusted commitment. Origin metadata (commit/timestamp) is
audited against the manifest but is not bound by the v1 receipt — a known limitation confirmed by
R143's two negative controls.

### P7 — Atomic visibility (proved for the tested failure model)

*Claim.* If the writer dies at any injected stage, the archive is left in a state where either
the whole revision is visible or none of it is, and a retry succeeds.

*Proof.* Frame bytes are appended and `fsync`ed before the catalog row, version row, revision row,
ledger row and head update, all inside one `BEGIN IMMEDIATE` transaction; a crash before commit
leaves the catalog/version rows uncommitted, and `reconcile` truncates the sidecar to the last
committed payload end. ∎

*Scope.* Process death at instrumented stages with cooperating writers. **Not** power loss, VFS
faults, torn writes below the fsync boundary, or compaction.

## What is explicitly not claimed

* No theorem about compression optimality, no submodularity, no `(1−1/e)` guarantee. R183 measures a
  greedy gap of 0.329–1.000 over a 12-term reduced problem and nothing more.
* No bound on physical IO, page faults, memory, or latency — P2/P3 are logical byte counts.
* No claim that the ranking is exact under a query contract wider than D5.
* No claim that receipts authenticate a publisher.
* No claim that the writer is safe against a malicious actor with write access to both the
  database and the sidecar.

## Test ↔ proposition map

| proposition | test |
|---|---|
| P1 | `test_repeated_identical_contents_are_stored_once_and_recover_exactly`, `test_corrupted_source_frame_is_rejected_not_silently_decoded` |
| P2, P3 | `test_small_child_with_large_parent_keeps_admission_bounds` |
| P4 (statistics) | `test_active_and_inactive_revisions_are_separated_by_validity` |
| P4 (scores) | `test_unicode_tokenization_matches_native`, `test_overlapping_phrases_and_ranking_ties` |
| P5 | `test_quotient_index_counts_active_revision_multiplicity` |
| P6 | `test_tampered_receipt_body_is_rejected` |
| P7 | `test_interrupted_append_leaves_the_previous_state_visible` |
| determinism | `test_archive_bytes_are_deterministic_across_builds` |

Run:

```bash
CDG_FTS_EXTENSION="$PWD/experiments/round-152/cdgfts.so" \
PYTHONPATH=experiments/round-206:experiments/round-159:experiments/round-153:experiments/round-151:experiments/round-147:experiments/round-137:experiments/round-132:experiments/round-131:experiments/round-120:experiments/round-119:experiments/round-117 \
python -m pytest -q experiments/round-206/tests      # 13 passed
```
