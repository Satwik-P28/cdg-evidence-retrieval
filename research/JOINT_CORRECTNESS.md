# Joint representation: correctness arguments

Five claims carry the R207/R208 results. Each is stated, proved or bounded, and tied to the
test or assertion that exercises it. Tests: `experiments/round-207/tests/test_joint.py`,
**10 passed**. Assertions inside the harness run on every revision, not on a sample.

---

## P1 — Exact source reconstruction

**Claim.** For every revision the joint record reconstructs the exact source bytes from its
anchor.

**Argument.** The record partitions the document into consecutive byte regions: an opcode
stream gives, for each region, either a base offset and length (copy) or a literal length,
and the literal bytes follow in one compressed block in the same order. Decoding walks the
opcodes and emits the concatenation of the regions; because the regions are consecutive and
cover `[0, len(raw))` by construction, the output is exactly `raw`. A copy region is only
emitted after `base[off:off+n] == raw[region]` has been checked byte for byte, so no copy
can differ from the source it replaces.

**Exercised.** `joint_encode(..., verify=True)` decodes every record it writes and raises on
any difference; `test_script_reconstructs_every_pair`, `test_full_frame_roundtrip`,
`test_joint_record_reconstructs_and_derives_ids`. In the runs, every revision of every arm
is reconstructed: 685/685 (AP) and 273/273 (Flask).

## P2 — Exact phrase frequencies

**Claim.** For every $m \in 1\ldots 8$, the signed correction windows reproduce the exact
change in $m$-gram counts between anchor and revision.

**Argument.** Write the token edit opcodes as a partition of both token sequences into
`equal` and non-`equal` blocks. Any $m$-gram that is not wholly inside an `equal` block
either crosses a block boundary or lies in a changed block, so its start position lies in a
changed block expanded by $m-1$ on both sides. Counting $m$-grams in the anchor over the
expanded base spans (with sign $-$) and in the revision over the expanded raw spans (with
sign $+$) therefore yields exactly the multiset difference. Overlapping expansions are
unioned first, otherwise a gram inside two halos would be counted twice.

**Exercised.** `verify_delta` compares the windowed delta against a brute-force multiset
difference for every $m$ on every revision; `test_window_delta_matches_brute_force`,
`test_phrase_crossing_edit_boundary_is_counted`. This is an exhaustive check: 685 × 8 and
273 × 8 comparisons, not a sample.

**A bug this argument caught.** The first implementation used `Counter - Counter`, which
silently discards non-positive results, so every deletion vanished from the delta and the
verifier agreed with it. Both sides were wrong in the same direction. The check now computes
the difference by hand and the test asserts the delta contains at least one negative entry.

## P3 — Token derivation from literal bytes

**Claim.** A literal region cut on token boundaries re-tokenizes to exactly the tokens it
had in the document.

**Argument.** Regions are cut at token starts: region $i$ runs from the start of its first
token to the start of the token after its last. Tokenization is a left-to-right scan of
`[A-Za-z0-9_]+`, so a region that begins and ends at token starts contains exactly the
tokens between those boundaries; the separators it carries cannot create or merge tokens.
The record also stores the token count per op, and derivation checks it, so a region that
does not re-tokenize as expected fails loudly instead of shifting every later id.

**Exercised.** `joint_token_bytes` is compared with the document's own tokens on every
record written (`joint_encode(..., verify=True)`), and `joint_ids` checks per-op token
counts. `test_joint_record_reconstructs_and_derives_ids` uses real vocabulary ids, not
identity lists.

**What this does *not* say.** It does not say that a byte-level fragment is a token
fragment. It says the opposite: R208 measures that **80.4% (AP)** and **72.9% (Flask)** of
byte-copy boundaries fall inside a token, so a byte-optimal script cannot be re-tokenized
in isolation. The joint record is exact precisely because it gives up byte-optimal cuts and
cuts on token boundaries instead — and pays the inflation measured in §3 of the cost model.

## P4 — Equal tokens are not equal bytes

**Claim.** A token-equal block whose bytes differ is never copied; it becomes a literal.

**Argument.** For each `equal` op the implementation compares the base region and the raw
region byte for byte, where both regions include the separators up to the next token. Only
on equality does it emit a copy. Otherwise it emits the raw region as a literal.

**Exercised.** `test_equal_tokens_with_different_separators_are_demoted` builds
`alpha,beta gamma` against `alpha;beta  gamma` — identical tokens, different separators —
and asserts the block is demoted and reconstructs exactly. Demotions are counted per arm
(1,414 on AP; 815 on Flask).

## P5 — Bounded decode

**Claim.** No reconstruction decodes more than 2.5× the requested bytes.

**Argument.** Anchors are restricted to $\lvert a \rvert \le 1.5\lvert r \rvert$, so
$(\lvert a \rvert + \lvert r \rvert)/\lvert r \rvert \le 2.5$. The harness recomputes the
ratio for the chosen anchor and raises if it exceeds 2.5.

**Exercised.** Measured maxima 2.46× (AP) and 2.41× (Flask); `run_arm` raises on violation.

## What is assumed, not proved

* **The tokenizer is fixed.** `[A-Za-z0-9_]+` lowercased, ASCII only. A different tokenizer
  changes every token-boundary claim, including the R208 cut rates.
* **The codec is lossless.** zstd-6, charged at its actual output size.
* **Anchors are checkpoints.** The depth-one guarantee is a property of the schedule, not of
  the representation; an implementation that allows anchor-to-anchor deltas would need the
  chain-length argument from R151, which is not re-proved here.
* **Digest collisions are ignored.** Gram identity is an 8-byte BLAKE2b digest. A collision
  would merge two distinct grams in the correction stream; at 8 bytes and $10^3$–$10^4$
  grams per revision the probability is negligible but not zero, and it is an assumption,
  not a proof.
* **No query workload is measured.** Query cost is modelled from stored structures (§5 of
  the cost model); no retrieval latency was measured in R207–R209.
