# R208 — Does the compressed source expose reusable index information?

## The question

If the source layer already stores the document's bytes, a lexical index could in principle
reuse them instead of storing a token tape. The tempting version of that claim — "a
compressed fragment is a token fragment" — is false, and this round measures how false.

Two separate questions, because they have different answers:

1. **Boundary condition.** When a byte-level copy is cut, does the fragment still tokenize
   to the tokens it had in the document?
2. **Price of alignment.** If fragments must be cut on token boundaries to be reusable,
   how many more literal bytes does the source layer pay?

## Prior art consulted

The mechanisms considered were relative Lempel-Ziv (Kuruppu, Puglisi, Zobel), grammar-based
and relative self-indexes (Claude & Navarro; Navarro), compressed pattern matching, the
run-length BWT for highly repetitive collections (Sirén et al.), repetitive-document-collection
indexing (Kärkkäinen, Kempa and co-authors), dynamic compressed full-text indexes, and
delta-based positional indexing. They share one structural fact that matters here: all of
them index a *token or symbol* sequence, and every one of them defines the symbol sequence
before compression, not after. None of them claims that a byte fragment of a compressed
stream is a symbol fragment. R208's measurement is a concrete instance of why that is.

## Method

`experiments/round-207/boundary.py` over both R207 corpora. For every non-checkpoint
revision with an admissible anchor, it computes:

* the byte-optimal copy/literal script and, for each copy, whether its start and end fall
  on token boundaries (`cut_head`, `cut_tail`);
* the number of token-equal blocks whose bytes differ and must be demoted to literals;
* the literal bytes under a token-aligned segmentation versus the byte-optimal script.

Tokenization is fixed: `[A-Za-z0-9_]+`, ASCII-lowercased, with byte offsets.

## Results

| measure | AP NewsEdits | Flask docs |
|---|---:|---:|
| revisions measured | 438 | 191 |
| byte copies | 4,611 | 1,931 |
| copy boundaries inside a token | 7,418 | 2,814 |
| **cut rate** | **80.44%** | **72.86%** |
| revisions with at least one cut | 438 / 438 | 189 / 191 |
| bytes of context needed to repair fragments | 31,788 | 18,015 |
| token-equal blocks demoted (bytes differ) | 1,414 | 815 |
| demotions per revision | 3.23 | 4.27 |
| byte-optimal script bytes | 258,843 | 47,095 |
| token-aligned joint bytes | 399,660 | 269,751 |
| **literal inflation** | **+54.40%** | **+472.78%** |
| token tape that derivation eliminates | 714,352 | 250,032 |
| **net** | **+573,535 B** | **+27,376 B** |
| exact token derivations | 438 / 438 | 191 / 191 |

## Findings

**1. A compressed byte fragment is not a token fragment, at 73–80% of boundaries.** Eight
in ten copies of a byte-optimal script start or end inside a token on AP, seven in ten on
Flask. Re-tokenizing such a fragment in isolation does not reproduce the document's tokens.
Every revision in the sample contains at least one — this is not an edge case.

**2. Equal tokens are routinely not equal bytes.** 1,414 and 815 token-equal blocks had
different separators and had to be demoted. A representation that trusted token identity
would emit a copy and silently corrupt the reconstruction; the demotion path is tested
(`test_equal_tokens_with_different_separators_are_demoted`).

**3. Alignment has a price, and it is corpus-dependent.** Cutting on token boundaries grows
the literal stream by 54% on news and by 473% on documentation. The difference is the edit
shape: news revisions rewrite sentences, documentation revisions rewrite punctuation, and
punctuation is exactly what the byte layer exploits and the token layer throws away.

**4. The reuse is real but small, and only on one corpus.** Deriving the tape does work —
100% of derivations are exact — and it is worth 574 KB on AP against inflation of 141 KB.
On Flask it is worth 27 KB against inflation of 223 KB: positive, but 4.9% of that corpus'
archive and well below the noise of any implementation choice.

## The structural answer

The source compiler and the index compiler optimise different objectives because they are
compressing **different alphabets**. The source layer's alphabet is bytes, including
separators; the index layer's alphabet is tokens. A fragment that is optimal in one alphabet
is almost never a fragment in the other. Sharing is possible only by constraining the source
layer to token boundaries, which costs more the more the edits are punctuation-shaped.

This is why R207's joint representation improves news archives and not documentation
histories, and it is a negative result for the general form of the idea: there is no
corpus-independent way to make the source representation serve the index for free.

## What must not be claimed

* That compressed source fragments can be reused as token fragments. They cannot at 73–80%
  of copy boundaries, and the failure is silent without a token-count check.
* That token-aligned compression is a good trade in general. It pays on news, not on docs.
* That the tape is free to derive. Re-tokenizing literals costs 651 KB (AP) and 614 KB
  (Flask) of decode work per archive pass; storage falls, work rises.
* That these rates transfer to another tokenizer. Every number above is conditional on
  `[A-Za-z0-9_]+`.

## Next

R209 asks whether the representation choice needs to be learned, given that the objective
turns out to decompose per revision.
