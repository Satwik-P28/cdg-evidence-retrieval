# CDG-REP-002 — independent review of PR #172 (CDG-REP-001 manifest rebinding)

**Verdict: ACCEPT WITH CHANGES.** The head is not ready to leave draft.

- Repository: `Satwik-P28/cdg-evidence-retrieval`
- PR: #172, draft, branch `fix/cdg-rep-001-manifest-rebinding`
- Head reviewed: `c7c8de329b5a76cb71773b7b444e82cb4594a554` (remote head of that branch and `refs/pull/172/head`)
- Base: `origin/main` at `000b276847fecc9d7f82fe0c10f170e776eee028`
- Review branch: `review/cdg-rep-002`, created from `origin/main`
- Reviewed at: 2026-12-13

## 0. Method, and what this review did not do

I read the branch at the stated head. I did not write to the PR branch, did not
merge, and did not touch `main`. I exported the head to a scratch directory
(`outputs/tmp/pr172`, gitignored) and ran tests and probes against it. The PR
branch itself is unchanged.

Commands that produced the evidence below:

```
git archive c7c8de3 | tar -x -C <scratch>          # read-only copy of the head
python -m unittest engineering/cdg-eng-001/test_revision_source_binding.py \
                   engineering/cdg-eng-001/test_cross_component_evidence_binding.py -v
python -m unittest engineering/cdg-eng-002/test_pinned_receipt_vocabulary.py
python <probe>.py                                   # probes described in §1 and §3
```

The probes build small archives, edit one manifest record, reopen, and call the
public API. They are read-only on the PR branch. The cost comparison uses a
second copy of the tree with the new open-time source read removed (`/tmp/noop`);
no test file is changed anywhere.

## 1. Blocker 1 — token identity

### Finding 1. The review counterexample is now refused before a span is served. CLOSED.

The case that broke the earlier version is a source with the same token count and
the same byte spans but different token text. The new test builds exactly this
(`b"xxx green yyyy green"` against the original `b"red green blue green"`;
`engineering/cdg-eng-001/test_revision_source_binding.py:39`, test at line 128).

The check is `Engine._verify_revision_binding`
(`cdg/engine.py:623-676`). It tokenizes the source that the record names
(`:617`), builds `expected_texts` and `expected_spans` from that tokenization
(`:649-650`), reconstructs the revision's own token ids and spans from the frame
(`:660-663`) or from the compact alignment (`:651-659`), and compares both
(`:671-675`). A mismatch raises `CorruptionError` at `:672-675`.

The call sites are `Engine._count_revision` (`cdg/engine.py:1518`) and
`Engine.find_matches` (`cdg/engine.py:1703`). Both run before any span is
computed or returned. `find_matches` calls the check before `_span_tuples` or
`_compact_spans` (`:1705-1712`).

Measured: a copy of a committed archive with `alpha/a1` rebound to the same-layout
source raises `CorruptionError: revision alpha/a1 token identity does not match
the bytes of source ...` on `find_matches("red", active(g))`. The control archive
with no edit returns spans `((4, 9), (15, 20))`.

The check is real, not decorative. In a scratch copy with only the text
comparison removed (`if spans != expected_spans:`), two tests fail:
`test_rebinding_to_a_source_with_the_same_layout_is_rejected` and
`test_rebound_compact_revision_is_rejected_before_a_span_is_served`
(`FAILED (failures=2)`, 9 tests, one library line changed). So the tests do fail
when identity is removed.

### Finding 2. Identity is checked against the record's own two halves, so a record that is pointed at another existing (source, frame, token count) triple passes and serves that other revision's span. STILL OPEN.

The check compares the record's frame against the record's source. It never
compares either against the revision's published content, because nothing commits
that content (V2). Three uncommitted fields move together, and the record stays
self-consistent:

Measured probe: archive holds `alpha/a1 = b"red green blue green"` and
`decoy/d1 = b"blue red"`. Edit only the manifest: `a1.source_sha256`,
`a1.frame_sha256` and `a1.n_tokens` take the values of `d1`. No digest is
recomputed and both blobs already exist.

Result: `Engine(...)` opens, and `find_matches("red", active(g))` returns
`alpha/a1 spans=((5, 8),)` with `source_bytes = b"blue red"`. `alpha/a1` now
serves the span of a different document. The record is internally consistent, so
`_verify_revision_binding` (`cdg/engine.py:623-676`) cannot separate it from a
valid record.

This is class **C1**, not C2: it changes bytes that no stored commitment covers
and recomputes nothing, which is the definition in `fault-model.md:129-135`
(and `:134`, "OD-1 is exactly this case"). The documents say otherwise:

- `integrity-contract.md:132-136` — "The binding check refuses the rebinding
  before any span is served ... an editor who also rewrites the frame passes it
  (C2, out of scope)". No rewrite of the frame is needed; pointing the record at
  an existing frame passes, and that is C1.
- `fault-model.md:47` (F10) — "A source-digest rebinding is refused before any
  span is served".
- `guarantee-matrix.json:86` (E1 result) — "The rebound revision is then refused
  on first read with CorruptionError, before any span is served".
- `guarantee-matrix.json:110` (E2 limitation) — "a rebound record is refused
  rather than reconstructed".
- `README.md:44` (E4 row) — "a rebound source is refused on read".

Each statement is true for a source-only edit and false for this edit. The
difference matters, because the statement is what a reader uses to decide whether
OD-1 is closed.

### Finding 3. Token identity is normalised text, so a rebind to a case-variant or separator-variant source passes and the span can slice different bytes. STILL OPEN.

`tokenizer.tokenize` stores `_normalize(run)` = `NFKC(...).casefold()`
(`cdg/tokenizer.py:81-82`, token built at `:115`). Two different sources can
therefore have equal token texts and equal byte spans while their bytes differ.
The check accepts them, and the served span comes from the rebound source.

Measured, three probes, archive opened once per probe:

| Original `alpha/a1` | Rebound source | Result |
| --- | --- | --- |
| `b"red green blue green"` | `b"RED green blue green"` | no error; `find_matches("red")` returns `((0, 3),)`, slice `b"RED"` |
| `b"red green blue green"` | `b"red\tgreen blue green"` | no error; `find_matches("red green")` returns `((0, 9),)`, slice `b"red\tgreen"` |
| `b"red green blue green"` | `b"red green blue green\n"` | no error; span `((0, 3),)`; `source_bytes` returns the new trailing byte |

The first two are rebindings that change the bytes a span covers. So the general
claim in Finding 2's document list is also false for these cases. The narrow,
true statement is: a rebind is refused when the named source tokenizes differently
from the revision's frame, and that is all.

The record's own E4 counterexample text is accurate for the `xxx` case
(`guarantee-matrix.json:137`). It does not cover these cases.

## 2. Blocker 2 — document consistency

I searched the Stage 0 set (`engineering/cdg-eng-001/*`, `engineering/cdg-eng-002/`)
for "violated", "VIOLATED", "E5", "open-time", "open cost" and the old figures.
The E5 corrections are good. Three present-tense statements still contradict the
code, and one exception type is now wrong.

### Finding 4. `README.md:63` still states the rebinding is served. STILL OPEN.

`engineering/cdg-eng-001/README.md:61-64` (in "Defects and limitations, recorded
and not repaired"):

> Under C1 an edit that points a revision at another committed source passes
> every open-time check, and an ordinary query returns spans that no longer
> slice the bytes `source_bytes` returns. A receipt issued before the edit
> rejects it.

At this head, an ordinary query raises `CorruptionError` before a span is served
(Finding 1, measured). The bullet is not annotated, unlike the V1 bullet above it
(`:52`). This is the exact sentence the review asked to be checked.

### Finding 5. `evidence-audit.md:152-165` still states the defect reproduces, cites the removed test name, and names the wrong exception. STILL OPEN.

`engineering/cdg-eng-001/evidence-audit.md`:

- `:155-160` — "an edit that points a revision at another committed source passes
  every open-time check; an ordinary query returns spans that no longer slice the
  bytes `source_bytes` returns ... the defect is that ordinary retrieval accepts
  it." Present tense, and false at this head.
- `:158` — "The receipt path rejects the edit (`StaleEvidenceError`)." Measured:
  `verify_receipt` now raises `CorruptionError` first, because it recomputes
  counts through `_count_revision` (`cdg/engine.py:1518`, called at `:1884`)
  before it compares the recorded source digest. Probe output:
  `CorruptionError: revision alpha/a1 records 4 tokens but source ... has 2`.
- `:163` — "Reproduced by `test_rebinding_a_revision_source_is_caught_by_the_receipt_only`."
  That test no longer exists; it is now
  `test_rebinding_a_revision_source_is_rejected_before_any_span_is_served`
  (`test_cross_component_evidence_binding.py:186`).
- `:165` — "not repaired in this stage."

The annotation at `:185-197` covers V1 only. It does not touch this bullet.

### Finding 6. `fault-model.md:138` still states V1 reproduces as a C0 case. STILL OPEN (minor).

`engineering/cdg-eng-001/fault-model.md:137-138`: "V1 is this case: a receipt is
issued successfully and then fails to verify." At this head the repair is merged
at `000b276`; `_issue_receipt` writes the generation's vocabulary digest
(`cdg/engine.py:1814`) and `verify_receipt` compares the same digest. The
ENG-002 case passes (7 tests, measured). The F11 row (`fault-model.md:48`) is
correctly annotated; this sentence in §4 is not, and it is in the section that
tells a future reviewer how to classify a counterexample.

### Finding 7. The E5 statements are now consistent with the code, and the annotations do not contradict the fields they annotate. CLOSED.

Checked against `_issue_receipt` writing `self._generations[generation]["vocab_sha256"]`
(`cdg/engine.py:1814`) and `verify_receipt` comparing it (`cdg/engine.py:1857`):

- `README.md:36,45,52-61`; `decision.md:5-6,26,41,51-53`;
  `algorithmic-gap-audit.md:16-17,30,348`; `guarantee-matrix.json:36` (V1
  effect "Repaired ... E5 is now VERIFIED"); `fault-model.md:48` (F11
  "repaired"); `evidence-audit.md:185-197`; `cdg-eng-002/README.md:150-153`.
- `protocol.json:82,92,95` still record `E5 VIOLATED` as round-2 text. The
  annotation at `:105-111` names those three fields, calls itself an annotation,
  and states the current status. It does not disagree with the field beside it,
  so it is acceptable under the review rule.

The one stale E5 pointer is the evidence file (`evidence/test-run.txt`), see
Finding 12.

## 3. Blocker 3 — open cost

### Finding 8. The cost record is a single figure with no log, it disagrees with its own commit message, and it prices the wrong thing. STILL OPEN.

What the record claims (`engineering/cdg-eng-001/integrity-contract.md:138-144`):

> The open-time half is linear in corpus bytes ... Measured at this head, an open
> cost 0.0085 s per MB on a quiet run and 0.012–0.030 s per MB on a repeat run
> under load over archives of 0.25–4.0 MB, so a 120 MB archive costs roughly
> 1–4 s.

What supports it:

- No log. The PR adds no evidence file; its diff touches no file under
  `engineering/cdg-eng-001/evidence/`. The only retained run,
  `evidence/test-run.txt`, is the pre-fix run of another suite and contains no
  timing.
- The author's own commit `7a5b050` says "0.0053 s and 0.0197 s" for 0.76 MB and
  3.03 MB, which is 0.0070 and 0.0065 s/MB, below the record's 0.0085 s/MB.
- The record mixes rates: 0.0085 is called the quiet rate, then 120 MB is priced
  with the under-load rate range 0.012–0.030. At 0.0085 s/MB the same archive is
  about 1.0 s, not "1–4 s". The 120 MB figure is an extrapolation from a 4 MB
  archive, and the record does not say so.

What the cost actually is. The new open-time loop
(`cdg/engine.py:586-607`) reads each named source through the store's `get`.
Both stores already read and hash all stored bytes when they build their index,
before any engine check: `cdg/source_store.py:64-113` hashes every raw payload
(raise at `:112`), and `cdg/compressed_store.py:141-186` hashes every compressed
frame. So the loop's marginal effect is a second read (plus a whole-source
decompress for compressed stores), not the first detection pass. Measured at
4.19 MB, 4 revisions, minimum of six opens per pair, in this VM:

| Mode | Open at head | Open with the loop removed | Marginal |
| --- | --- | --- | --- |
| raw | 0.0187 s | 0.0116 s | +0.0071 s (+0.0017 s/MB) |
| fixed, 4096 B frames | 0.0267 s | 0.0079 s | +0.0188 s (+0.0045 s/MB) |

At 0.52 MB the paired runs were inside the noise and I do not use them. The VM is
shared and noisy: a second build of the same 4.19 MB raw shape opened in 0.0035 s
in one run and 0.0187 s in another (5×). So single open figures from this
machine cannot be compared with the author's figures. The paired comparison in
one session is the usable signal, and it says the new loop is a fraction of the
open cost, while the store load is the rest.

What the record should say: the store mode (raw, fixed, cdc), the frame size, the
revision and source count, and the measured sizes; a range instead of 0.0085;
the marginal cost of the new loop, separately from the total open cost; that
120 MB is an extrapolation; and a retained log file cited by path.

### Finding 9. The cost record omits memory, and the memory cost is large for a large source. STILL OPEN.

`_source_tokens` (`cdg/engine.py:609-621`) keeps a tuple of
`(text, start, end)` for every token of the source, and caches up to 32 such
tuples (`:619-620`). `_verify_revision_binding` also builds full `  expected_texts`
  and `expected_spans` tuples (`:649-650`). Measured with `tracemalloc` on a
4.19 MB single-source revision (729,445 tokens): retained 261.1 MB, peak 320.4 MB
during one verification. That is about 62 MB retained per MB of source for this
shape. Extrapolated, a 120 MB single source would retain about 7.5 GB. That is an
extrapolation, not a measurement; sources of a few kilobytes add almost nothing.

`integrity-contract.md:138-144` discusses time only. A reader who plans a
120 MB archive is not told that the first read of a source can hold hundreds of
megabytes. This may also explain the author's "noisier figures up to a few
seconds at 120 MB".

### Finding 10. The open-time half is presented as part of the fix, but it cannot detect the rebinding it is paired with, and its docstring overstates what it does. STILL OPEN (code quality and document accuracy).

`_check_revision_source_digests` (`cdg/engine.py:586-607`) calls
`self._sources.get(digest)` and discards the result (`:606`). `get` looks the
digest up in the index and checks that the payload hashes to that same digest
(`cdg/source_store.py:170-181`, `cdg/compressed_store.py:397-406`). That is a
check of stored content against itself. For a raw store it adds no detection
beyond the store load.

Measured: flipping one byte of `sources.pack` makes `Engine(...)` raise
`CorruptionError: source store: payload digest mismatch`; the message comes from
`source_store.py:112` during the store load, not from the new loop.

The loop is not dead code: for a compressed store it reconstructs each source and
checks the whole-source digest, which the frame load does not check. But the
docstring (`:586-600`) and `fault-model.md:47` describe it as "the stored bytes of
every source a live revision names must hash to the digest that record records",
which reads as a binding check. It is not. An explicit
`sha256_hex(self._sources.get(digest)) == digest` would make the code say what the
document says, and would stop the correctness of the check from resting on another
module's implementation detail.

## 4. Blocker 4 — tests

### Finding 11. The binding suites pass; they do fail when the identity comparison is removed. CLOSED, with two coverage gaps.

At the head, with `zstandard 0.25.0` installed (the pin in
`requirements-repro.lock`):

- `test_revision_source_binding.py` + `test_cross_component_evidence_binding.py`:
  9 tests, `OK`, 10.159 s.
- `engineering/cdg-eng-002/test_pinned_receipt_vocabulary.py`: 7 tests, `OK`,
  7.784 s. This supports the E5 VERIFIED statements in Finding 7.
- Mutant (library only, test files untouched): removing
  `texts != expected_texts` from `cdg/engine.py:671` makes
  `test_rebinding_to_a_source_with_the_same_layout_is_rejected` and
  `test_rebound_compact_revision_is_rejected_before_a_span_is_served` fail. So
  the new tests guard the new comparison. The count and span tests still pass,
  which is the expected pattern.

Gaps:

- No test covers Finding 2 (source + frame + `n_tokens` swap) or Finding 3
  (case or separator variant). At the head, both pass. If the documents are to say
  the rebinding is refused, these cases need a test and a decision.
- The rewritten cross-component test dropped the old receipt-path assertion
  (`StaleEvidenceError`). Nothing now asserts what `verify_receipt` does after a
  source-only rebind. Measured: it raises `CorruptionError` (Finding 5). That is
  reasonable behaviour, but it is unpinned and undocumented.

### Finding 12. The cited evidence file is the pre-fix run, and the record contradicts itself about measurement. STILL OPEN (evidence hygiene).

- `guarantee-matrix.json:85` and `:108` cite `evidence/test-run.txt` for E1
  and E2. That file's header pins `main 90edf144`, tree `22a0987`, and its body
  shows `test_rebinding_a_revision_source_is_caught_by_the_receipt_only ... ok` —
  the inverted test, passing. Nothing in it was produced at this head. The PR
  keeps it and adds no replacement.
- `evidence-audit.md:148` says "No performance claim. No timing was measured or
  compared". `integrity-contract.md:139` says "Measured at this head". Both are in
  the Stage 0 set at this head. One of them must change.

## 5. Verdict and what still blocks acceptance

**ACCEPT WITH CHANGES.** The earlier counterexample is fixed and tested, and the
E5 corrections are mostly right. The head is not ready to leave draft, because:

1. The identity check is a self-consistency check. Pointing one record at another
   revision's existing source and frame, with no recomputation, still serves that
   revision's span (Finding 2). Case-normalised and separator-variant rebinds still
   serve different bytes (Finding 3). The documents say the opposite in five
   places. Either the code gains a commitment (out of scope for this PR) or the
   documents must state the narrower property, name the residual, and classify it
   as C1.
2. Three Stage 0 files still describe the old behaviour in the present tense
   (Findings 4, 5, 6); one of them also names a removed test and the wrong
   exception, and another pairs with a stale evidence file (Finding 12).
3. The open-cost record is unsupported by any log, disagrees with the author's own
   commit message, prices the whole open rather than the new loop, mixes quiet and
   loaded rates, and omits a measured memory cost of 261 MB retained for a
   4.19 MB source (Findings 8, 9).
4. Two coverage gaps and one dropped assertion (Finding 11).

What would make it acceptable: correct the five overbroad statements to name the
residual (source and frame both pointed at another revision's pair; normalisation-
equal sources), add a dated annotation to the three present-tense Stage 0
statements, replace the cost paragraph with mode, shape, measured range, marginal
cost, memory figure, and a cited log, and add two tests for the residual cases
(they will pass as "accepted", which is the point: they document the limit) plus
one for the receipt path's exception type.

## 6. What I could not check

- The PR description on GitHub (I reviewed the branch and files, not the web page).
- The author's raw timing logs. None is in the tree, so I could not verify
  0.0085 s/MB or the 0.012–0.030 s/MB range.
- Cost at 120 MB. I measured 0.52 MB and 4.19 MB only, as instructed. The 120 MB
  time and memory figures above are extrapolations and are marked as such.
- Cost on a quiet machine. This VM is shared and varied by 5× between two runs of
  the same shape, so absolute figures here are not comparable with the author's.
- Behaviour on a non-POSIX filesystem and under a real crash at each writer stage.
  Not part of this fix.
- Whether the frame-swap case (Finding 2) is reachable through any supported API
  without a manual manifest edit. My probe edits `manifest.json` directly, which
  is the C1 model in the fault model, not a C0 path.
