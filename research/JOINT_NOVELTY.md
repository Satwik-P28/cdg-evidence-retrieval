# Joint source/index representation: novelty assessment

The question is narrow: is there anything here that merits a separate paper, or is it an
engineering adaptation of known mechanisms? The answer, stated first: **it is an
adaptation, and the strongest result is a negative one.** That negative — compressed byte
fragments are not token fragments, measured at 73–80% of copy boundaries — is the part
worth writing up, not the mechanism.

---

## Closest prior art

| area | representative work | relation to R207–R209 |
|---|---|---|
| Relative Lempel-Ziv | Kuruppu, Puglisi, Zobel (2010); Hoobin et al. (2011) | RLZ compresses a collection against a *reference* sequence and gives random access to the compressed document. It already crosses the boundary this round studies: the reference is a symbol sequence, and access is defined in symbols. R208's finding is the reason RLZ does not offer a byte-fragment shortcut. |
| Relative / grammar self-indexes | Claude & Navarro (2012); Navarro (2016 survey) | Index the *compressed representation* directly, so queries run without full decompression. This is the strongest form of "the compressed source serves the index" — and it works because the grammar's symbols are the indexed alphabet, defined before compression. |
| RLBWT and repetitive collections | Sirén et al. (2008–2014); Kärkkäinen, Kempa et al. | Exploit runs and repetition across versions; document collections are indexed as a whole. Directly related to versioned retrieval but indexes symbols, not bytes. |
| Delta / versioned positional indexes | Berberich et al. (SIGIR 2007); He & Suel (SIGIR 2012) | Store per-version positional deltas. R207's windows are the same idea at phrase-count granularity; no novelty claimed against them. |
| Content-quotient indexing | project-internal R151/R160/R206 | Different mechanism (dedup by content identity). R206 measured that it costs bytes on documentation histories; R207 does not revisit it. |
| Signed correction windows | project-internal R165 (not in this branch's evidence package) | The token-side correction structure this round reuses conceptually. R207 shows forcing its anchor to agree with the source layer is worth −0.27% / 0.00%. |

## What is genuinely new here

**1. The boundary measurement (R208).** A quantified answer to "can the compressed source
supply index tokens": 80.4% (news) and 72.9% (docs) of byte-copy boundaries fall inside a
token; every sampled revision contains at least one; repairing fragments costs context
bytes. I am not aware of this being measured as a rate before, and it is the kind of number
that saves implementers from a plausible-sounding mistake. This is the publishable
observation — as a negative result in an empirical systems venue, not as a mechanism.

**2. The decomposition argument (R209).** Under a fixed checkpoint schedule, joint
representation selection is an exact per-revision argmin, so a learned selector is
unnecessary. This is a small theorem with a brute-force check, and its value is that it
stops a tempting research direction.

**3. Anchor disagreement as a diagnostic.** Source and index anchors agree 55.1% on news
and 8.0% on documentation. That ratio characterises how differently the two layers see the
same history, and it predicts where sharing pays (it should be where agreement is high —
and it is, on AP).

## What is not new

* Deriving an index structure from a compressed representation is the premise of
  self-indexes and has a large literature.
* Per-revision cost-based representation choice is textbook query/cost optimisation.
* Anchoring to a recent version with a bounded window is standard delta storage.
* The 2.5× admission bound is the project's own earlier contract, reused unchanged.

## Assessment for a separate paper

**Not warranted as a positive mechanism paper.** R207 gets 20.3% on one corpus and 2.2% on
the other against independent anchor selection; two of eight promotion gates fail. A
positive paper would need the documentation case fixed first (the two repairs in
`rounds/round-210/decision.md`).

**Warranted, possibly, as a short negative/experience paper:** "Why compressed source
fragments are not index tokens: a boundary study, with a joint-representation attempt that
fails on documentation histories." It would need: the two corpora here, the boundary rate on
two or three more text types, the demotion rate, and the net saving decomposition from §3 of
the cost model. That is a bounded piece of work with a real finding and no inflated claim.

**Not warranted at all:** anything claiming complete-archive superiority over Git, TimIR or
WikECD. Those baselines were not run in this round and the paper's own scope guard applies.

## Scope guard

Nothing in R207–R209 may enter `PAPER_FINAL_EVIDENCE.md`, `POSTER_FINAL_EVIDENCE.md` or the
frozen ACMSE submissions. Those packages are unchanged by this branch, and the paper's
complete-archive measurements are a different object from these component costs.
