# NOVELTY_REASSESSMENT.md — R242

Scope: re-state what the manuscript may claim after the corrected measurements, and name
the nearest prior system for each claim. This is a re-scoping exercise, not a systematic
literature review; no external search was run in R242 (L12 stays partial).

## 1. Claims and their nearest prior art

| # | claim the manuscript can make | nearest prior art | what R242 adds | disposition |
|---|---|---|---|---|
| N1 | A bounded-anchor source policy keeps a revision-history source region at 5.0–12.4% of raw on three documentation corpora and 3.3% on a new Wikipedia family, at ≤2.33× worst single-request decode | content-defined chunking and dedup (LBFS-style CDC, restic/borg), delta storage (VCDIFF/xdelta), Git packfiles | an end-to-end accounting of source, index and replay under one schema, with every revision reconstructed from the serialized artifact | **supported, narrowed**: "bounded-anchor" not "content-defined chunking wins"; the whole-store control is smaller on one corpus |
| N2 | Native Git packfiles are smaller than the source policy but cost 10.4–23.3× worst decode at depths 9–18 | Git packfiles with delta chains | corrected instruction-level accounting and a depth-resolved decode measurement; R240's 4.3–11.9× is superseded | **supported** |
| N3 | The prefix commitment is independently recomputable from a written rule | Merkle/hash-chain transparency logs | exact construction and a from-scratch Node implementation with 0 failures | **supported** |
| N4 | Corrupted ranks and frames are rejected by a fail-closed verifier | standard input validation | a versioned strict verifier that rejects non-finite scores, applied to every R242 file | **supported as an engineering property**, not as a novel mechanism |
| N5 | A hybrid of shared chunks and one-hop deltas does not beat the source policy | hybrid dedup+delta stores | a measured negative result with all nine cells rejected | **supported as a negative result** |
| N6 | WikECD 0.1.1's published planner does not select deltas for steady-size histories, because of a length-based value and a budget in the wrong unit | WikECD 0.1.1 | mechanism, not just observation; two independent code causes | **supported as a statement about that implementation only** |
| N7 | A TimIR component reproduction is possible without its service | TimIR | 288/288 exact rankings on two corpora against the pinned SQL/Lucene path | **supported only at component level** |
| N8 | The system is a joint source/index/replay contract with measured components | Lucene/BM25, Git, transparency logs | the joint accounting and the artifact-level reconstruction guarantee | **engineering contribution, not a new algorithm** |
| N9 | Content-defined chunking dominates the source policy | — | no longer true under corrected accounting: it is 1.9–5.9× larger when made addressable, and the whole-store variant is inadmissible | **withdrawn** |
| N10 | TimIR was reproduced as a service | — | not executed | **withdrawn** |
| N11 | The source payload, not the index, is the binding constraint | — | index/source split not recomputed for every corpus | **withdrawn/qualified** (L20) |

## 2. What is genuinely additive

The additive object is not a codec. It is the **contract**: a source representation, a
positional index, a replayable ranking and a commitment chain, each charged in the same
accounting, with the property that any revision can be reconstructed from the artifact
alone. R242 strengthens that object by making the accounting correct, by proving the
prefix rule independently, and by showing where the representation loses (hybrid, one
Wikipedia article, whole-store decode).

## 3. What cannot be claimed as novel

* Content-defined chunking, deduplication, delta encoding, BM25, prefix hash chains and
  packfiles are all prior art. The manuscript must not imply otherwise.
* The bounded-anchor policy is a composition of existing primitives with a fixed budget;
  its novelty is the measured contract, not the primitive.
* "Independent verification" means an independent implementation by the same author, not
  an independent human or a third party.
* The WikECD finding is a statement about version 0.1.1's code, not about its authors'
  intent or about encyclopedia compression in general.

## 4. Residual gap

No systematic external literature search was performed in R242, and no closest-prior
citation set was rebuilt. The table above names systems from the project's own prior
rounds and general knowledge. A submission claim of novelty should not rest on it until
a real search is done; L12 remains partial.
