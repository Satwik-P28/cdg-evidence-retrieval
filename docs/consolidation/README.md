# CDG consolidation and engineering handoff

This directory is the repository's final research and engineering record after the programme
decision to end speculative algorithm discovery.

**Decision recorded here:** the integrated archive claim is `CLAIM NARROWED` and no further
experiment is justified under the current programme. Discovery stops; engineering maintenance and
reproducibility continue. Data acquisition remains unauthorized.

| Document | What it answers |
| --- | --- |
| [research-index.md](research-index.md) | What did CDG establish, what did it refute, under exactly which contracts, and what are the limits? |
| [engineering-capabilities.md](engineering-capabilities.md) | What does the code actually provide, and what does it explicitly not provide? |
| [maintenance-plan.md](maintenance-plan.md) | What engineering work remains — issues, pull requests, workflows, reproducibility — and in what order? |
| [claims-audit.md](claims-audit.md) | Which documentation claims were changed or removed, and why? |
| [handoff-atlas-tracejit.md](handoff-atlas-tracejit.md) | Which components and evaluation practices are reusable elsewhere, and what must not be assumed? |

## What this consolidation did

1. **Indexed the evidence.** The strongest positive findings, the negative findings that constrain
   them, the exact experimental contract behind each, and the known limitations now sit in one place
   ([research-index.md](research-index.md)).
2. **Reconciled the public documentation with the ledger.** The README gained a consolidated-status
   section; the legacy-baseline update-speedup claim was removed from the README, the FOCUS brief and
   the technical dossier, keeping the storage result and its weak-control qualifier
   ([claims-audit.md](claims-audit.md)).
3. **Inventoried the open work.** 4 open issues, 18 open pull requests and 135 workflow files
   (12 scheduled) are triaged with a recommendation for each, in
   [maintenance-plan.md](maintenance-plan.md).
4. **Prioritised reproducibility.** Issue #151 is decomposed into four checkable items and extended
   into a ten-item reproducibility inventory (R1–R10), with the Phase 0.1 constraint named.
5. **Documented the real capabilities.** Reconstruction, retrieval contracts, evidence binding,
   bounded decoding and transactional recovery are stated together with their exact limits
   ([engineering-capabilities.md](engineering-capabilities.md)).
6. **Wrote the handoff.** Transfer hypotheses for Atlas and TraceJIT are labelled as untested, and
   the components that lost their own experiments are listed as things not to carry over
   ([handoff-atlas-tracejit.md](handoff-atlas-tracejit.md)).

## What this consolidation deliberately did not do

- No new compression or retrieval hypothesis, and no new benchmark campaign.
- No dataset acquisition, and no paid resource.
- No change to any experimental artifact, round report, or previously submitted paper.
- No reopening of Phase 0.1 or Phase 0.2A.
- No claim of independent reproduction.
- No issue closed, no pull request closed or merged, no workflow disabled. Those are recommendations
  for the owner, not actions taken here.

## Provenance

| | |
| --- | --- |
| Baseline | `main` at `acd303074a930f00356230e634030ac7f596d56b` (merge of PR #153), tree `aee1773dc618dbd2672c42c1a75a01fd30373f3e` |
| Preceding approval | PR #153 approved for archival merge at head `98700b6`, disposition `CLAIM NARROWED` |
| Authoritative claim record | [`research/validation/integrated-archive/claim-ledger.md`](../../research/validation/integrated-archive/claim-ledger.md) |
| Retired protocol | [`confirmation-protocol.json`](../../research/validation/integrated-archive/confirmation-protocol.json) — `RETIRED_UNEXECUTED`; a future run needs a new approved protocol |
| Nature of this change | Documentation and maintenance planning only |

## Programme status

| Direction | Decision |
| --- | --- |
| Phase 0.1 (joint-evidence oracle) | Closed — matched-format arm B (budget factor 2) puts co-access at 0.003203 pp on 2/1,000 instances; native-format arm C at 0. Gate not passed |
| Phase 0.2A (signed edit-impact) | Rejected and archived |
| Integrated archive research | Claim narrowed |
| Authentic confirmation campaign | Cancelled before execution |
| Data acquisition | Not authorized |
| Further algorithm discovery | Stop |
| Engineering maintenance and reproducibility | Continue |
