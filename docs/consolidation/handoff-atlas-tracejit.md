# Research handoff: reusable components and lessons

For a reader taking CDG's results into **Atlas** or **TraceJIT**.

**What this document is not.** It does not claim that any CDG algorithm will improve either project.
CDG did not establish a superior compressor, a superior index, or an answer-quality gain, and its one
integrated claim was narrowed to a combined source-plus-index effect that is 99.35% attributable to
index deduplication on a high-redundancy corpus. What transfers is
mostly *engineering structure and evaluation discipline*; where a CDG component might fit, the
transfer is stated as a hypothesis that the receiving project must test on its own data.

---

## 1. Components worth evaluating (with the condition that makes each useful)

| Component | What it is | Transfers if… | Do not assume |
| --- | --- | --- | --- |
| **Evidence receipts (two separate forms, two replay contracts)** | *Byte-span* receipts bind generation, source digest and original byte range (R32) and are validated only by a reader whose manifest generation **equals** the receipt's. *Whole-revision rank* receipts bind revision id, source digest, score, query, cutoff and ledger prefix (R119/R151) and may be **replayed at an older cutoff against a newer archive** when the retained state and the commitments validate. | …you must trace a returned item to a retained revision and can impose immutable generations. Byte-span provenance suits per-span checks; historical rank provenance suits as-of queries over a store that has since advanced. | That one receipt type carries both properties, that both share one refusal rule, or that a receipt proves truth, authorization or upstream freshness. **Do not port the byte-span generation-equality rule onto historical rank receipts** — it would reject replay the implementation supports. |
| **Exact source addressability** | Every retained byte reconstructs exactly from independently compressed frames plus descriptors; spans map to offsets in the original. | …consumers need byte-exact provenance rather than best-effort text. | That it inherently requires a second copy of the source. Duplicating indexed plaintext was a property of CDG's own schemas, not of exact reconstruction; R30 removed it with contentless FTS5. The lesson is to avoid unnecessary duplication, not to budget for it. |
| **Content-addressed frame reuse** | Identical content stored once, referenced by digest, with descriptors preserving per-source identity. | …the workload has genuine exact-content repetition. Measured: 44.49% of revisions on AP, but only **1.29% (CPython)** and **0.16% (BIPs)** of bytes on the authentic histories. | That deduplication pays off generally. On CLARK it made the index **1.50% larger**. |
| **Bounded decode by construction** | Anchor-bounded deltas with depth ≤ 1 and a reported maximum decode ratio (2.04–2.49 at depth 1). | …the system must bound worst-case work per read, not just mean cost. | That a logical byte bound is a latency bound; it is not. |
| **Atomic generation publication** | After an injected fault at any of five writer stages the store is fully at generation *n* or *n+1*, with no partial visibility. | …failures occur between writing payload and publishing metadata. | That this is crash-safe against power loss or external kills: the tested fault is an injected subprocess exit (`os._exit(77)`). |
| **Complete-artifact accounting** | Report database + side pack + auxiliaries after compaction, with payload/overhead split and an exact identity. | …you need a number that cannot be moved by changing what is counted. | That index-only percentages can be added to archive percentages; CDG has 26,189,856 B of unallocated cross-build difference. |

## 2. Reusable evaluation practices

These are the practices from CDG most worth copying. They cost nothing to adopt; none has yet been
adopted elsewhere, so they are presented as reusable rather than as transferred.

1. **Name the strongest applicable control, not the most convenient one.** CDG's worst published
   error came from comparing an archive against a *bare Git pack* when the Git arm actually retained
   the full retrieval database. The same-round comparison inverted the conclusion (0.14% smaller, not
   larger).
2. **Attribute by factor before claiming a mechanism.** The 2×2 factorial showed the 28.63%
   combined A→D change was 99.35% attributable to the index factor, with **exactly zero**
   interaction; a single-arm comparison would have credited compression. The combined figure is not
   an index-only result and must not be quoted as one.
3. **Fix the accounting identity and check it exactly.** `79,261,696 + 26,189,856 + 51,804,679 =
   157,256,231` is checkable, and anything that does not close is named "unallocated" rather than
   assigned a story.
4. **Keep the denominator with the number.** AP's 44.49% is duplicate **revisions**; CPython's 1.29%
   is repeated **bytes**. Presented as one series they are misleading; the CPython pair differs in
   both directions.
5. **Report where the effect reverses.** CLARK's +1.50% and `prev8`'s 1.11%/1.48% advantage are the
   most informative rows in the record.
6. **Separate measurement from host metadata.** Timing is single-runner and warm; it is labelled that
   way everywhere, and a reader is never invited to treat it as a device measurement.
7. **Keep the negative results.** R112 (custom positional codec 59–69% larger than native FTS5),
   R156 (co-access mechanism worth 0.0042 pp), R68 (no answer-quality gain) are why the surviving
   claims are narrow.

## 3. What not to carry over

| Thing | Why not |
| --- | --- |
| The external positional posting codec | 59.36% / 68.73% larger than native FTS5 at matched schema (R112). |
| Co-access-aware joint layout | 0.0042 pp mean contribution; falsification gate not passed (R156). |
| A universal source-layout policy | Reversed between cohorts: whole-Zlib won on Flask, adaptive framing won on Ruff/Transformers (R62/R64). |
| The learned selector line | Development gains did not survive matched baselines (R100–R109). |
| "Fewer compressed bytes read" as a latency proxy | R29 found the opposite under warm timing. |
| Lexical or generic-NLI hallucination detection | R69–R79 negative results; best F1 0.509 lexical, 0.365 NLI. |

## 4. Transfer hypotheses, explicitly untested

If Atlas or TraceJIT needs versioned, byte-exact provenance for retrieved evidence, the plausible
transfer is **structure**, not algorithm:

- **H1 (Atlas, temporal/atlas-like indexing).** *First evidence gate: identify an actual
generation-consistency or partial-publication gap in Atlas's current indexing.* If such a gap
exists, generation-bound receipts plus atomic publication may reduce reconciliation work, because
the failure mode is structural rather than workload-specific. If no gap exists, there is nothing to
transfer. *Untested; needs its own before/after measurement.*
- **H2 (TraceJIT, trace or execution-record storage).** *First evidence gate: measure exact-content
repetition across TraceJIT's stored traces and the current cost of that storage.* **Do not assume
traces are repetitive.** Only if measured repetition is high does exact-content deduplication have a
plausible prior — CDG's own authentic corpora were 0.16–1.29% repeated bytes, and the mechanism lost
1.50% where repetition was absent.
- **H3 (both).** *First evidence gate: establish that a real per-read work bound or tail-latency
requirement exists.* If it does, bounding decode amplification by construction may matter more than
mean compression: CDG's depth-1 arms bound max decode at 2.04–2.49 while a depth-8 chain reached
9.43, at 1.1–1.5% more storage. *The trade-off is transferable; the constants are not.*

None of H1–H3 is evidence that CDG would improve either project, and this document records no
transfer observed in either system — including for the evaluation practices in §2, which were
useful *within* CDG and have not been tried elsewhere. Each hypothesis is a testable claim about
where to look first, gated on evidence the receiving project must supply.

## 5. If someone picks this up

Start with [research-index.md](research-index.md) for what is established, then
[engineering-capabilities.md](engineering-capabilities.md) for what the code guarantees. Read the
[claim ledger](../../research/validation/integrated-archive/claim-ledger.md) before quoting any
storage number, and note that the prospective confirmation protocol is retired: a serious follow-up
needs a new approved protocol, not a re-run of that one.
