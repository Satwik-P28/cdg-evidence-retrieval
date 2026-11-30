# Future publication brief

## The one contribution worth pursuing next

**Query-time projection with shared geometry: one traversal of a document's edit map serving
all terms of a phrase, with an exactness-preserving exception overlay.**

Why this one, on the evidence: R235 localised the entire residual cost. After term slicing,
the projection costs 1.66× the compact control's median for a unigram but 6.18× for a
`long_phrase`, 2.63× for a `common_phrase` and 2.70× for a `rare_phrase`. The per-term
`O(a log I + a + e + o)` work is repeated per phrase term even though the map, its `starts`
array and the document are the same object. Batching the terms of one phrase through one
map traversal should collapse the multi-term cost toward the single-term cost, which is where
the remaining 1.8× lives.

Why it is a contribution rather than an optimisation: the *exceptions* break the naive
batching. A surviving anchor position is only valid for a term if the term's own exception
overlay does not change at that point, so the batched path must interleave term-specific
exceptions with a shared traversal, and prove that the interleaved result equals the
per-term result. That is a correctness problem with a real proof obligation, and it also
needs a bound: the batched path is `O(a_∪ log I + Σa_t + Σe_t + Σo_t)`, which is *only*
better when the terms' anchor sets overlap in the document.

Falsification: if phrase terms' anchor sets rarely overlap, the shared traversal saves only
the map decode (a cached constant) and the win disappears. The R235 workload can measure the
overlap directly before anything is built, which is why this is the cheapest high-value next
experiment in the programme.

## What to fix before any of it can be published

1. **A native codec.** Every byte and latency number here is delta-varint + zstd in Python.
   The honest comparison needs Elias-Fano/PFor (PISA) for the control's lists and the
   projection's anchor slices, and the same codec for both. Until then, no byte claim
   survives review.
2. **Four real domains, frozen configuration.** AP and Flask are two natural-language-ish
   technical corpora with ~1 anchor per document. The mechanism's storage advantage depends
   on edit locality and exception volume, both unmodelled; a corpus with 25–250 revisions per
   document would exercise multiple anchors per document for the first time.
3. **A prospective split.** Tier 4, salted deterministic selection, hashes published before
   results.
4. **Repeated runs and paired tests.** One pass per arm with 12% P95 variation is not enough
   for a venue claim; per-query paired differences and a bootstrap interval are.
5. **Bounded exceptions.** Either a theory relating exception volume to edit distance, or an
   admission rule that falls back to compact positions for documents whose exceptions exceed
   a threshold. The second is cheap and would make the archive's worst case explicit.

## Directions that looked promising and should not be pursued

| direction | why not |
|---|---|
| joint source+index certification as a "new capability" | not demonstrated after a dedicated round; closest prior art already exposes block-level decode cost |
| persisted phrase corrections (R213 style) | falsified twice; the volume, not the layout, is the problem |
| exact-content dedup of anchors | 0 duplicates in 120 + 40 anchors; only helps encyclopedic corpora |
| learned representation selection | R197–R205 already showed no gain over an inferior search space |
| grammar/RLE self-indexes | answer pattern matching, not BM25 at a cutoff; no implementation available |

## A publishable framing that is honest today

If the work is written up before those five items are done, the only defensible framing is a
**systems measurement paper**: "the access shape, not the compression, decides whether a
projected positional archive is usable; here is the equal-budget frontier, the exactness
evidence and the per-term activation contract that follows". That needs no new primitive and
is supported by what is committed in this sprint and R224.
