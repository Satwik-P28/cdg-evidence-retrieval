# CDG-ENG-001 — Stage 0 decision

**Disposition: Stage 0 submitted after review round 1 corrections. Acceptance is
withheld pending the next independent review. OD-1 is a legitimate engineering
defect (class B) and is recorded as a violation of the broader revision-binding
invariant under fault class C1. No algorithmic contribution is proposed, and
none exists in this stage.**

Tested code: `main` at commit `90edf144b9af7b9520c526653d242e2874b9ec7e`,
tree `22a09875a6af8d1736862274156822ca5978b9f0`.
This branch adds only `engineering/cdg-eng-001/`. No production file is modified.

## 1. What the audit establishes

Bounded evidence classifications, not universal mathematical proofs. C0 is normal
operation through the supported APIs; C1 is inconsistent metadata without
recomputed commitments; C2 is a coordinated malicious rewrite and is out of
scope (`fault-model.md` §1).

| Guarantee | Classification |
| --- | --- |
| E1 committed generation immutability | VERIFIED for C0, limited to uncorrupted manifest bindings (the generation summary is bound; the revision records inside it are not) |
| E2 byte-exact source reconstruction | VERIFIED within tested digest-bound reconstruction cases |
| E3 bounded decoding of independently compressed frames | VERIFIED for the stated frame-coverage contract |
| E4 oracle-equivalent lexical counts and byte spans | VERIFIED for valid bindings, limited to uncorrupted manifest bindings; the OD-1 counterexample is recorded in the matrix |
| E5 historical receipt replay after subsequent commits | VERIFIED within tested cases; the log-truncation limit is narrowed (edited body, broken link, reordering and intermediate removal are detected; complete-suffix deletion is not) |
| E6 atomic publication under the interruption model | PARTIAL — the five-stage injection cited in the capability document belongs to the round-119/129/130 implementations |
| E7 detection of relevant source, index and manifest corruption | PARTIAL, with the violated revision-binding sub-invariant recorded (OD-1) |
| E8 clean-checkout reproduction | PARTIAL — the retained run is a worktree run whose log records a dirty checkout; no clean-checkout evidence is retained |

Evidence: `evidence/test-run.txt`, `evidence/integrated-suite-native.txt`,
`evidence/integrated-suite-no-native.txt`, `evidence/reproduce-run.log`,
`evidence/reproduce-report.json`, `evidence/environment.json`. Which of these is
complete raw output and which is a compact summary is stated in
`evidence-audit.md` §4; the 26-test and 61-test runs have no retained raw output.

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
  C1 defect, a violation of the broader revision-binding invariant; it is
  recorded, not repaired.
- K3 and K6 hit: every remedy found is a known mechanism applied incompletely
  (OD-1, OD-3) or a missing test harness (OD-2). No category D question exists.
- K1, K4 and K5 not hit.

## 4. Why there is no algorithmic contribution

The engineering contribution is the joint statement of the four properties and
the evidence that they hold together across the actual implementation. Every
limitation reduces to a known mechanism:

- OD-1: a hash over a canonical revision-record list in the generation record —
  the same construction the manifest already uses for generations and the stores
  use for frames. A flat hash is sufficient; no Merkle tree is needed.
- OD-2: a subprocess crash suite at each writer stage.
- OD-3: a committed receipt-log head, which is necessary but not sufficient
  without a publication contract for receipts issued between commits.

Presenting any of these as novel would be false. Ordinary snapshot isolation,
hashing, compression, transaction recovery and dependency validation are not
claimed as contributions, and no new algorithm name is introduced.

## 5. What is not claimed

- No authenticity, signature, ACL or multi-tenant security claim.
- No semantic truth: byte identity is not entailment.
- No performance, latency or storage claim; no timing was measured.
- No claim about the research record (`research/`, `experiments/`), which was
  read only for dependency checking.
- No retroactive integrity claim for existing schema-1 archives, and no claim
  that a root computed later proves historical correctness.

## 6. Proposed next action (needs separate approval)

1. **OD-1 repair:** the scope is *not* approved as previously written. The
   corrected specification is `algorithmic-gap-audit.md` §2.1 (a)–(h). A future
   authorisation must satisfy these compatibility conditions:
   - existing schema-1 archives stay accessible through an explicitly supported
     legacy read path;
   - existing receipt identifiers stay unchanged;
   - existing generation commitments stay verifiable under their original schema;
   - new schema-2 generations bind the newly defined revision commitments;
   - migration is explicit, non-destructive and independently tested;
   - historical integrity claims are never retroactively upgraded merely by
     hashing existing records;
   - a failed migration leaves the original archive readable.

   A schema bump is acceptable **only** in that form. An unconditional breaking
   bump is not.
2. **OD-2 and OD-3** remain separate, smaller items. OD-3's head binding needs
   its own publication contract before it can be called a fix.
3. If the owner prohibits engineering work as well, the correct response is to
   suspend CDG rather than to open another research question.

Nothing beyond Stage 0 is started: no repair, no Stage 1, no benchmark, no new
question, and no CDG-RQ-007.
