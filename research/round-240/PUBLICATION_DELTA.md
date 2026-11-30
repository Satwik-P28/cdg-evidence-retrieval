# Publication delta — R240 against `acmse-2027` @ `54e9ac14`

Base: `research/paper/manuscript-v0.34.md`. No manuscript file was edited on this
branch, the publication branch is untouched, and no conference formatting or anonymity
compliance is claimed: the official template was not compiled or inspected here.

Evidence: commit `3afbb28` (raw + drivers), protocol `4af4e4a`. Every number below is in
`research/round-240/raw/` and is reproduced in `research/round-240/tables/`.

## 1. What changes, and how much of it is bad news

| area | direction | strength |
|---|---|---|
| budget frontier (§4.7) | confirmed and extended to 24 cells × 3 corpora, plus an exhaustive small-history optimum | strengthens the claim |
| prospective generalization (new) | three unused histories, 31.5–34.9% complete-archive reduction | strengthens the claim |
| TimIR (§4.16) | compile matrix, recount of 576 comparisons, Lucene-side bytes, capability reading | refines, no change to the claim |
| Git packs (§4.10) | the real pack arm is much stronger than R134's; Git is smaller by more than reported | **weakens** the comparison narrative |
| WikECD (§4.11) | Wikipedia-native tested; 42/42 configurations literal-only; corrected planner changes nothing | **weakens** the interpretation, strengthens the scope |
| content-defined chunking (new) | dominates CDG on two of three corpora at decoded ratio 1.0 | **materially weakens** the source-coding claim |
| repair hypothesis (new) | an adjacent-diff composition is smaller than CDG everywhere at 15–104× decode | reframes the contribution as a budget, not a codec |
| verifier (§4.4) | `NaN` scores are accepted by the frozen comparator | **correction required** |
| receipt (`prefix_sha256`, §3.4) | not reproducible by an independent implementation | **correction required** |
| cross-environment (§4.8-adjacent) | deterministic outputs identical in a fresh directory | supports the claim |
| human reproduction | not performed | **must stay PENDING** |

The honest summary for the authors: R240 makes the *mechanism* claim stronger and the
*positioning* claim weaker. The paper's own abstract already says the contribution is
"the measured joint source/index/replay contract, not a new general compression
algorithm"; R240 is the evidence that this sentence is not modesty but accuracy.

## 2. Suggested LaTeX — §4.7 (budget frontier)

```latex
\subsection{Reconstruction-budget frontier (R240)}
We sweep the two admission bounds on three corpora: decoded-source budget
$\alpha \in \{1.0, 1.5, 2.0, 2.5, 3.0, 4.0\}$ and compressed-activation budget
$\beta \in \{1.0, 1.25, 1.5, 2.0\}$, 24 cells per corpus. The frozen configuration
$(\alpha,\beta)=(2.5,1.5)$ is a regression control: it reproduces the committed writer
byte for byte on all three corpora ($5{,}210{,}112$; $4{,}780{,}032$; $3{,}776{,}512$
bytes of complete archive and $745{,}283$; $568{,}414$; $837{,}500$ bytes of payload).
Tightening the activation bound to $1.25$ leaves CPython and BIPs unchanged and lowers
the Flask archive from $3{,}776{,}512$ to $3{,}600{,}384$ bytes.
Because a local choice changes which anchors remain available, increasing $\alpha$ can
change a later document's decision in the opposite direction; we observe this on four
Flask documents between $\alpha=2.0$ and $\alpha=3.0$.
For documents of at most six revisions we enumerate every legal assignment and compare
the greedy policy with the exact optimum: they coincide on all 65 such CPython documents
for every cell, and differ on one BIP document by at most $0.05\%$ and one Flask
document by $2.59\%$. We report this as a small-instance observation, not as an
approximation guarantee.
```

## 3. Suggested LaTeX — replacement for the Git-package comparison (§4.10)

```latex
\subsection{Offline packfile comparison (R134, rebuilt in R240)}
R240 rebuilds the packfile arm at object level with explicit
\path{--depth/--window/--no-reuse-delta}, so that real delta chains form, and sweeps
depth $\{1,2,4,8,16,50\}$, window $\{10,50,250\}$ and compression level $\{1,6,9\}$ on
three corpora. The resulting packs are smaller than our archive on every corpus:
$602{,}797$ bytes against $745{,}283$ on CPython, $476{,}888$ against $568{,}414$ on
BIPs, and $240{,}207$ against $837{,}500$ on Flask documentation ($641{,}979$ for the best
budget cell), at worst-case single-request decoded ratios of $11.93\times$,
$2.43\times$ and $4.28\times$.
Pack selection is offline: it sees revisions that an online archive has not yet
received. On the (storage, decode) plane the two systems do not dominate each other,
and we do not claim a storage advantage over packfiles. The magnitudes here supersede
R134's, whose arm produced substantially larger packs for the same histories; the two
sets of numbers must not be quoted together.
```

## 4. Suggested LaTeX — replacement for the WikECD paragraph (§4.11)

```latex
\subsection{Published WikECD, including native Wikipedia histories (R135, R240)}
We run the published \texttt{wikecd==0.1.1} unmodified over 42 configurations
(24 upstream settings and 18 compositions in which only the partitioner is corrected),
on three corpora including nine native Wikipedia articles of 100 revisions each.
Every configuration produces a literal-only store: dependency depth zero, all articles
literal. Correcting the partitioner alone changes nothing, because the upstream
compressor's value model $2|\Delta| - \text{size}_{\text{prev}}$ rejects every delta
candidate before partitioning matters. We therefore compare per partition, and report
that our archive is smaller by a factor of $1.84$ to $11.93$ against a baseline that
performs no delta coding; this is not evidence about WikECD's algorithm, only about its
published implementation. When we repair the value model with a disclosed experimental
composition (adjacent unified diffs behind a literal anchor), the composition is
smaller than our archive on every corpus and partition, by $1.00$ to $2.53\times$,
while requiring $15$ to $104$ times the worst-case decoded bytes. The composition is
not upstream WikECD and we do not attribute it to that system.
```

## 5. New subsection — cross-file redundancy, the strongest adverse baseline

```latex
\subsection{Content-defined chunking (R240)}
On corpora with heavy cross-file redundancy, chunk-level deduplication is a better
primitive than document-level delta coding. A gear-hash chunker with deduplication keeps
$192{,}593$ bytes for the Flask documentation history and $543{,}694$ bytes for the BIP
history, at a worst-case decoded ratio of exactly $1.0$, against $641{,}979$ and
$568{,}414$ bytes at $2.15\times$ and $2.07\times$ for our bounded-anchor archive.
On CPython the ordering reverses ($832{,}999$ against $745{,}283$ bytes). We report
this as a boundary condition of the source policy: it bounds reconstruction work that
deduplication does not need, and it cannot exploit duplication across documents, which
is what dominates those two histories. Any claim of general source-coding efficiency is
therefore withdrawn; the contribution is the joint contract and its two admission
bounds, not a compression result.
```

## 6. Corrections that must be made even if nothing else changes

1. **§4.4 (verifier soundness).** Replace any statement that corrupted results are
   rejected with: the replay comparator rejects missing, extra, reordered, perturbed,
   sign-flipped and infinite scores, but accepts `NaN`, because its difference test
   `abs(a-b) > 1e-11` is false when either side is `NaN`. No recorded score is
   non-finite, so no committed number is affected. Suggested sentence:

```latex
The recorded-evidence comparator is not sound for non-finite values: a \texttt{NaN}
score passes the difference test. No committed result contains a non-finite score, and a
hardened predicate that rejects non-finite values before comparison has been added to
the validation suite; the frozen comparator itself is left unchanged.
```

2. **§3.4 (`prefix_sha256`).** The field cannot be recomputed by an independent
   implementation from the published specification; our Node reference matches every
   other receipt field on all 44 comparisons and differs on this one in all 44. Either
   specify the chain construction or stop describing the field as independently
   checkable.

```latex
Receipts carry a prefix commitment whose chain construction is specified in
Appendix~\ref{app:receipt}. [If the construction is not specified, delete the claim that
an independent implementation can recompute it.]
```

## 7. New subsection — prospective generalization

```latex
\subsection{Prospective generalization (R240)}
Three histories unused in any earlier round were pinned, and the acceptance rule fixed,
before any measurement: Rust Book ($421$ revisions, $52$ documents), NumPy
documentation ($180$, $80$) and PostgreSQL documentation ($151$, $77$). With the frozen
policy and no tuning, complete-archive reduction is $34.93\%$, $31.53\%$ and $31.81\%$
respectively, at worst-case decoded ratios of $2.47\times$, $2.27\times$ and
$2.10\times$; every revision is reconstructed byte-exactly, $320$ ranking comparisons per
corpus show zero absolute score error, and every receipt replays. The corpora were
selected by us under a frozen rule, not by an independent person, and three
documentation trees are not a sample of document histories.
```

## 8. Abstract changes

* Delete any implication that CDG's source coding is generally competitive. Suggested
  clause: "the advantage of bounded source coding is confined to histories without
  heavy cross-file duplication; content-defined chunking is smaller on two of the three
  corpora tested here, at the cost of unbounded decoded work".
* Keep "a pinned TimIR scoring-component reproduction"; it is accurate and R240 does not
  change its scope.
* Add nothing about generalization percentages to the abstract until a human-selected
  corpus exists; the numbers are in the new subsection.

## 9. What is deliberately not written

* No claim that the TimIR service ran, that MonetDB storage was measured, that a Docker
  image was built, that ARM64 was tested, or that any CI workflow in this round ran.
* No claim of ACM artifact certification, plagiarism-freeness, or template compliance.
* No reviewer identity, and no statement of human reproduction.
