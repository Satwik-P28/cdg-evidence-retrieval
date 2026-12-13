# RV172 — Independent review of PR #172 (CDG-REP-001, manifest rebinding)

- **Object:** draft PR #172, head `ae079181a3648639245d7125fa3857da8feacb5a`
  ("Reject manifests that rebind a revision source hash (CDG-REP-001)") against
  `main` at `000b276847fecc9d7f82fe0c10f170e776eee028` (the head's parent).
- **Head diff read:** `git show ae079181 --format=` — 4 files, +173/−44:
  `cdg/engine.py`, `engineering/cdg-eng-001/integrity-contract.md`,
  `test_cross_component_evidence_binding.py`, and the new
  `test_revision_source_binding.py`.
- **Method:** both commits extracted with `git archive` into `.review-trees/parent`
  and `.review-trees/headtree`; every check below runs code from those trees, not
  from a later state. No merge, no rebase, no force-push. To rebuild the two
  trees (temporary, untracked):

      mkdir -p .review-trees/parent .review-trees/headtree
      git archive 000b276 | tar -x -C .review-trees/parent
      git archive ae079181 | tar -x -C .review-trees/headtree

- **Environment:** Linux, Python 3.12.3, `zstandard==0.25.0` installed from the
  pin in `requirements-repro.lock` (compressed-source modes need it). Local
  only, zero spend.
- **Repository state at this head:** the repository tracks no engine store.
  `git ls-tree -r --name-only ae079181 | grep -E '(^|/)(manifest\.json|sources\.pack)$'`
  prints nothing; there are 0 `*.cdg` files; `fixtures/` holds only
  `demo.jsonl`, and the eight `source-archives/*.zip` files contain no engine
  `manifest.json`. So item 3 of the brief is answered against stores built by
  the code itself, not against a field archive.

---

## 0. Disposition

**ACCEPT WITH CHANGES.**

The documented counterexample (a rebinding that changes the token layout) is
rejected at open, the new regression test fails on the parent and passes on the
head, and no legitimate archive I could build fails. But the PR's own claim is
too broad, the same class of rebinding still gets past the check when the two
sources share a token layout, the document set now contradicts itself in six
places, and the check makes open cost proportional to the whole corpus.

**Blockers, in order**

1. **B1 — The stated claim is false, and wrong evidence is still served.**
   A committed revision rebound to another committed source that has the *same*
   token count and the *same* byte spans opens without error, and
   `find_matches("red")` then returns span `(0, 3)` whose slice is `b"xxx"`.
   The guard checks the token *layout*, not the token *identity*.
2. **B2 — The document set contradicts the fix.** `E4` still cites the removed
   counterexample and names the inverted test as its witness; §3 `CV-1` still
   says the work "does not make E5 VERIFIED"; `guarantee-matrix.json` still says
   "E5 is VIOLATED"; `fault-model.md` F10, `E7` item 1, `decision.md`,
   `algorithmic-gap-audit.md` and `independent-audit-findings.md` still say the
   rebinding is accepted at open and rejected only by the receipt path.
3. **B3 — Open cost is now O(total source bytes), with no bound.** Measured
   median open 0.0030 s → 0.4592 s at 0.76 MB of source (153×) and 0.0108 s →
   1.7528 s at 3.03 MB (162×). Linear, about 0.58 s/MB of source.

**Non-blocking**

- N1 — The inverted test keeps the name
  `test_rebinding_a_revision_source_is_caught_by_the_receipt_only`, which is now
  false, and the module docstring still describes it as a characterisation test
  that "must then be inverted". `StaleEvidenceError` is now imported but unused
  in that file.
- N2 — Compact (frame-less) revisions are only count-checked; a rebound compact
  revision opens and fails on first query instead of at open. See §2, case 9.

---

## 1. Reproduce the defect on the parent and the fix on the head

Script `independent-reviews/rv172/repro.py`: build generation 1 (`alpha/a1` =
`b"red green blue green"`, `beta/b1` = `b"green green"`), commit generation 2
(`alpha/a2` = `b"blue red"`), edit `a1`'s `source_sha256` to the digest of
`b"blue red"`, rewrite the manifest, reopen read-only, query `green` at
generation 1.

```
$ PYTHONPATH=.review-trees/parent python3 independent-reviews/rv172/repro.py
commit 1 -> 1
commit 2 -> 2
rebound records: 1
OPEN OK (no integrity error)
alpha match: [('a1', ((4, 9), (15, 20)))]
source equals rebound A2: True
slices: [b' red', b'']

$ PYTHONPATH=.review-trees/headtree python3 independent-reviews/rv172/repro.py
commit 1 -> 1
commit 2 -> 2
rebound records: 1
OPEN FAILED: cdg.errors.CorruptionError | revision alpha/a1 records 4 tokens but source a13f21e2... has 2
```

**Judgement.** The defect reproduces on `000b276`: open succeeds, `source_bytes`
returns the rebound bytes, and the recorded spans `(4, 9)`, `(15, 20)` no longer
slice the phrase. On `ae079181` the same edit raises `CorruptionError` at open.
Both halves reproduced.

## 2. Attack the new check

Script `independent-reviews/rv172/attack.py` (plus `independent-reviews/rv172/compact.py` for case 9).
`PYTHONPATH=.review-trees/headtree python3 independent-reviews/rv172/attack.py`:

| # | Attack | Result | Why |
|---|---|---|---|
| 1 | Another source, **different** token count | `CorruptionError: revision alpha/a1 records 4 tokens but source … has 2` | The `n_tokens` comparison runs before anything else. **Holds.** |
| 2 | Another source, **same** count, **different** spans (`b"green green green green"`) | `CorruptionError: revision alpha/a1 spans do not slice the bytes of source …` | Frame spans are compared with the retokenised source. **Holds.** |
| 3 | Another source, **same count and same spans**, different bytes (`b"xxx green yyyy green"`) | `OPEN OK` — `find_matches("red")` → `[('a1', ((0, 3),), [b'xxx'])]` | The check compares spans only; the token at `(0, 3)` is now `xxx`, not `red`. **Does not hold. Blocker B1.** |
| 4 | Rebind a 4-token revision to a whitespace-only source | `CorruptionError: … has 0` | Count mismatch. **Holds.** Rebinding a 0-token revision to another 0-token source does pass, but there are no tokens and no spans to get wrong. |
| 5 | Two committed revisions legitimately share one source | `OPEN OK` | The per-digest memo returns one span tuple for both; equal records pass. **Holds (no false reject).** A shared source with a *different* recorded `n_tokens` is rejected, which is correct. |
| 6 | Source digest references a blob that is missing from the store | `CorruptionError: committed source … is missing from the store` | Raised by `_check_source_references` before the new check; `_sources.get` would also raise. **Holds.** |
| 7 | Manifest `tokenizer` changed to another identity | `SchemaError: tokenizer fingerprint mismatch …` | `_load` checks the manifest fingerprint before the new code runs, so the source is never tokenised under the wrong tokenizer. **Holds** (rejection, but `SchemaError`, not `CorruptionError`). |
| 8 | Deleted revision given a source digest | `CorruptionError: tombstone carries source or frame bytes` | `_load` rejects tombstones that carry digests, so the `deleted` skip cannot hide a rebound record. **Holds.** Non-live *superseded* revisions are still live records and are checked. |
| 9 | Compact (frame-less) revision rebound to a different-layout source of equal count | `OPEN OK: compact revision rebound to a different-layout source`; first query then raises `CorruptionError: local token identity disagrees with the vocabulary` | `record["frame_sha256"] is None` returns early, so only `n_tokens` is checked. Evidence is not served wrong, but the failure moves from open to query. **Does not hold as stated. Non-blocking N2.** |
| 10 | Frame file deleted, manifest unchanged | `OPEN OK` | Deliberate: the `except (CorruptionError, SchemaError): continue` skip. Same behaviour as the parent; the comment says read-time rejects it. Not a regression. |

**Judgement.** The check holds for count and layout edits, missing sources,
tombstones, shared sources and a changed tokenizer. It does not hold for a
rebinding between two committed sources with the same token layout (B1), and it
does not cover frame-less revisions (N2). The docstring is accurate about what
it checks ("the recorded token layout must be the layout the declared tokenizer
produces"); the commit message and PR title are not.

Note that this check is a consistency test, not a binding. The manifest is
unsigned and `_generation_digest` is recomputed from the same manifest fields, so
an editor who also rewrites the frame blob can pass it. That is a scope limit to
state, not something this PR can fix.

## 3. No legitimate archive should now fail

- **Committed archives:** none exist. No tracked `manifest.json`,
  `sources.pack`, or `*.cdg`; the zips in `source-archives/` contain no engine
  manifest. I could not open a real archive because there is none in the
  repository. This part of the brief cannot be satisfied from committed data.
- **Parent-built archives opened by the head engine:** `independent-reviews/rv172/compat.py`
  builds a two-generation store (replacement, deletion, long shared source) with
  the parent code and opens it with the head code.

```
$ PYTHONPATH=.review-trees/headtree python3 independent-reviews/rv172/compat.py
raw: OK (1 matches)
mode=cdc: OK (1 matches)
mode=fixed: OK (1 matches)
mode=whole: OK (1 matches)
shared: OK (1 matches)
compact: OK (1 matches)
compact+threshold: OK (1 matches)
blocked: OK (1 matches)
cache: OK (1 matches)
failures: 0
```

- **Test suites at head:** `python3 -m unittest discover -s
  engineering/cdg-eng-001 -p 'test_*.py'` → `Ran 6 tests … OK`;
  `python3 -m unittest discover -s tests -p 'test_*.py'` → `Ran 90 tests … OK`.

**Judgement.** No legitimate archive failed. Nine store configurations built by
the parent open and answer at the head. I could not test legacy pre-digest
manifests (no fixture) and I did not run the 175 test files scattered across
`research/` and `experiments/`.

## 4. The test change

The hunk in `test_cross_component_evidence_binding.py` replaces the
characterisation body (open succeeds, receipt raises `StaleEvidenceError`,
`find_matches` returns `(4, 9)`, `(15, 20)`, `source_bytes` returns `b"blue red"`,
oracle disagrees) with:

```python
with self.assertRaises(CorruptionError):
    rejected = Engine(self.root, write=False)
    self.addCleanup(rejected.close)
```

- **Strengthening or weakening?** A strengthening of the exit condition, and no
  reachable coverage is lost: with the fix in place the old assertions cannot
  run, because open raises first. The cost is that any `CorruptionError` would
  satisfy the new assertion, so it no longer proves *which* check fired; the new
  file's control case partly compensates. **Not a blocker.**
- **Does the name mislead?** Yes. The name still says the rebinding is caught
  "by the receipt only", which the head now contradicts. The module docstring
  still says "The third test is a *characterisation* test … it fails as soon as
  the gap is repaired and must then be inverted" — it has been inverted and the
  docstring was not updated. `StaleEvidenceError` is imported and no longer used
  in that file. **Fix the name and the docstring** (N1).
- **Is the receipt-path evidence still tested?** No. The old case was the only
  test that exercised `verify_receipt`'s `StaleEvidenceError("source digest
  changed")` for this rebinding; that path is now unreachable from this test.
  Acceptable, because open fails first, but it should be said in the E4 text.
- **Any other test altered or skipped?** No. The diff has two test-file hunks
  only; `git diff 000b276 ae079181 | grep -nE '^\+.*(skip|xfail|expectedFailure)'`
  prints nothing.
- **Is the new test real?** Yes. Dropping `test_revision_source_binding.py` into
  the parent tree fails as expected:

```
$ cd .review-trees/parent && python3 engineering/cdg-eng-001/test_revision_source_binding.py
FAIL: test_rebinding_to_a_source_with_another_token_count_is_rejected …
AssertionError: CorruptionError not raised
FAIL: test_rebinding_to_a_source_with_the_same_token_count_is_rejected …
AssertionError: CorruptionError not raised
Ran 3 tests in 5.383s
FAILED (failures=2)
```

and passes at the head (`Ran 3 tests … OK`).

**Judgement.** Not weakened, but the kept name is now false (N1). No blocker from
the test change itself.

## 5. Open-time cost

`independent-reviews/rv172/cost.py` builds N distinct revisions, then times five read-only
opens. Median of five:

| corpus | parent open | head open | ratio | tokenize-all (added work) |
|---|---|---|---|---|
| 300 revisions / 758,590 B | 0.0030 s | 0.4592 s | 153× | 0.211 s |
| 1,200 revisions / 3,034,890 B | 0.0108 s | 1.7528 s | 162× | 0.927 s |

Per-open added cost ≈ 0.58 s per MB of source (0.61 s/MB and 0.58 s/MB). The
scaling is linear in total source bytes: every referenced source is read and
re-hashed by `_sources.get(digest)` and tokenised in Python in
`_check_revision_source_binding`, and `spans_by_source` holds a span tuple for
every distinct source until open returns.

- **Measured:** yes, as above.
- **Bound (arithmetic from the measured linear rate):** about 9.5 minutes of
  open time per GB of source, and transient memory for one `(start, end)` tuple
  per token in the corpus.
- **Not measured:** peak memory. No archive in the repository is large enough to
  exercise the bound.

**Judgement.** This is a real operational regression, not a rounding error
(162× at 3 MB). It is blocker B3 because the contract claims bounded, cheap
reopening elsewhere and because nothing caps or defers the work.

## 6. Two sentences that now contradict the fix

Yes — both must change. The whole document set has to change, not only those
two sentences.

1. `integrity-contract.md` E4, "Why PARTIAL" (lines 128–134): "after a C1
   rebinding, `find_matches` returns the old spans while `source_bytes` returns
   `b\"blue red\"`, and the oracle agrees with the wrong bytes (V2,
   `test_rebinding_a_revision_source_is_caught_by_the_receipt_only`)". That
   counterexample now raises at open, and the cited test now asserts rejection.
   The paragraph is false as written. E4 stays PARTIAL, but the counterexample
   must be replaced by the one that survives (case 3 in §2 above).
2. `integrity-contract.md` §3, "Scope of CV-1" (line 244): "It therefore does
   **not** cover V1, and it does not make E5 VERIFIED." §E5 (line 138) now says
   VERIFIED. The clause must be reworded so the two do not disagree.

Other places that still say the opposite of the head — the document set is not
internally consistent until these change too:

- `integrity-contract.md` line 199 (E7 item 1): "Only `verify_receipt` rejects
  it." Now the open path rejects the layout case.
- `guarantee-matrix.json` line 9: "E5 is VIOLATED by the pinned-vocabulary
  receipt defect"; line 137: the E4 counterexample that no longer reproduces;
  lines 44/227: the inverted test used as the evidence for the old behaviour.
- `fault-model.md` line 47 (F10): "The source-digest rebinding is demonstrated
  … A receipt issued earlier rejects the source-digest case."
- `decision.md` line 40: "it does not make E5 VERIFIED."
- `algorithmic-gap-audit.md` lines 55, 64, 422 ("E5 is VIOLATED by OD-5").
- `independent-audit-findings.md` line 149: "E5 is VIOLATED."

**On the E5 label itself.** The correction to VERIFIED is supported by
execution at this base, not only by source inspection. Issuing a receipt for
generation 1 *after* a new token is committed, then reopening (`independent-reviews/rv172/e5b.py`):

```
$ PYTHONPATH=.review-trees/headtree python3 independent-reviews/rv172/e5b.py
new token introduced, commit -> 2
issued for generation 1 receipt 60715af739b8
verify_receipt: {… 'generation': 1, 'results': 1, 'occurrences': 2, 'verified': True}
verify_all_receipts: 1
```

The same probe passes on `000b276`, which already contains the ENG-002 repair
(PR #168). So "E5 is VERIFIED at `000b276`" is accurate for this mechanism; the
stale label was the doc, and the fix is right to correct it. I did not re-derive
the full log guarantee, and I did not reopen CDG-FB-003.

## 7. Blockers and the smallest change that clears each

**B1 — same-layout rebinding passes and serves wrong evidence.**
Smallest change: extend `_check_revision_source_binding` to compare token
identity as well as spans. The source tokens are already computed; recover the
per-position token ids from the frame positions (`frame` maps id → positions) and
require `tuple(self._vocab_list[token_id] for token_id in position_ids) ==
tuple(token.text for token in tokenizer.tokenize(source))`, raising
`CorruptionError` on mismatch. Add the `b"xxx green yyyy green"` case to
`test_revision_source_binding.py` (open must raise). For compact records, run the
same identity comparison through `_compact_match_starts` or reject the rebinding
(N2). Then reword the claim: the check rejects rebindings whose *layout or token
identity* disagrees; it is not a cryptographic binding, because the manifest and
the frame are both writable.

**B2 — contradictions.** Smallest change: one commit that (a) replaces the E4
counterexample with the surviving one and drops the reference to the inverted
test, (b) rewrites the CV-1 scope sentence to "it does not cover V1 or OD-1",
(c) updates the E7 item 1, matrix revision_note and counterexample, F10,
`decision.md`, `algorithmic-gap-audit.md` §5 and the sentence in
`independent-audit-findings.md` to match the head. Until then the bounded-
guarantee document contradicts itself, which is worse than the stale label it
fixes.

**B3 — open cost.** Smallest change that keeps the guarantee: keep the check
but state and enforce a bound — either a size/limit gate in `Limits`, or run the
tokenisation on first use per revision and cache the verdict so an open with a
few queries pays for the queried revisions only, with the failure moving from
open to first read. If the check stays at open, the contract must record the
O(corpus) open cost and the memory it holds; the current wording implies cheap
reopening.

## 8. What I could not check

- No committed engine archive exists, so nothing was opened from the repository
  itself; only stores built by the parent and head code.
- Legacy pre-digest manifests were not exercised (no fixture).
- Peak memory of the new check was not measured.
- The 175 `test_*.py` files outside `tests/` and `engineering/cdg-eng-001` were
  not run; the two suites I ran pass.
- The receipt path after a same-layout rebinding was not exhaustively traced; I
  only observed that an ordinary query serves the wrong token at the span.
