# CDG-ENG-001 — Stage 0 decision

**Disposition: Stage 0 PASS as an engineering audit, with two partial entries and
one recorded engineering boundary (OD-1). No algorithmic contribution is proposed,
and none exists in this stage.**

Tested code: `main` at commit `90edf144b9af7b9520c526653d242e2874b9ec7e`,
tree `22a09875a6af8d1736862274156822ca5978b9f0`.
This branch adds only `engineering/cdg-eng-001/`. No production file is modified.

## 1. What the audit establishes

| Guarantee | Classification |
| --- | --- |
| E1 committed generation immutability | VERIFIED |
| E2 byte-exact source reconstruction | VERIFIED |
| E3 bounded decoding of independently compressed frames | VERIFIED |
| E4 oracle-equivalent lexical counts and byte spans | VERIFIED |
| E5 historical receipt replay after subsequent commits | VERIFIED |
| E6 atomic publication under the declared interruption model | PARTIAL — the five-stage injection cited in the capability document belongs to the round-119/129/130 implementations |
| E7 detection of relevant source, index and manifest corruption | PARTIAL — OD-1 |
| E8 clean-checkout reproduction | VERIFIED — 9/9 required checks, 19 figures reproduced, one permitted omission |

Evidence: `evidence/test-run.txt`, `evidence/integrated-suite-native.txt`,
`evidence/integrated-suite-no-native.txt`, `evidence/reproduce-run.log`,
`evidence/reproduce-report.json`, `evidence/environment.json`.

## 2. The selected invariant

CV-1 (receipt-bound evidence after a later-generation replacement, a deletion and
a read-only reopen) is newly tested, three cases, all passing:

1. the receipt still verifies at its pinned generation, the evidence bytes equal
   the original literals, every certified span slices those bytes to the phrase
   under the independent oracle, and the counts equal the oracle counts;
2. a one-byte corruption of the original payload is rejected after the reopen;
3. a manifest rebinding of the revision's source digest is caught by the receipt
   and **not** by an ordinary query (characterisation of OD-1).

## 3. Stop criteria

- K2 hit: a minimal, deterministic reproduction identifies a real gap. It is a
  documented boundary (no manifest signing), not a violation of a claimed
  guarantee; it is recorded, not repaired.
- K3 and K6 hit: every remedy found is a known mechanism applied incompletely
  (OD-1, OD-3) or a missing test harness (OD-2). No category D question exists.
- K1, K4 and K5 not hit.

## 4. Why there is no algorithmic contribution

The engineering contribution is the joint statement of the four properties and
the evidence that they hold together across the actual implementation. Every
limitation reduces to a known mechanism:

- OD-1: a hash root over the manifest's revision records — the same
  construction the manifest already uses for generations and the stores use for
  frames.
- OD-2: a subprocess crash suite at each writer stage.
- OD-3: a head pointer in the authenticated state.

Presenting any of these as novel would be false. Ordinary snapshot isolation,
hashing, compression, transaction recovery and dependency validation are not
claimed as contributions, and no new algorithm name is introduced.

## 5. What is not claimed

- No authenticity, signature, ACL or multi-tenant security claim.
- No semantic truth: byte identity is not entailment.
- No performance, latency or storage claim; no timing was measured.
- No claim about the research record (`research/`, `experiments/`), which was
  read only for dependency checking.

## 6. Proposed next action (needs separate approval)

1. Approve or reject a repair scope for **OD-1** as written in
   `algorithmic-gap-audit.md` §2: `revisions_root` in the generation record,
   `SCHEMA` bump to 2, refusal of older stores, and inversion of the
   characterisation test.
2. Approve or reject **OD-2** and **OD-3** scopes as separate, smaller items.
3. If the owner prohibits engineering work as well, the correct response is to
   suspend CDG rather than to open another research question.

Nothing beyond Stage 0 is started: no repair, no Stage 1, no benchmark, no new
question, and no CDG-RQ-007.
