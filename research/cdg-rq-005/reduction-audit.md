# Reduction audit — CDG-RQ-005

This is the central artifact. It records exactly which existing results were applied, what
they imply for the constrained repair quantity `R(n)`, and which mathematical statement
remains unresolved.

## 1. Purpose and method

The assignment asks whether the worst-case minimum repair `R(n)` under one character
substitution is `Θ(√n)`, and says to kill Stage 0 if the known sensitivity proofs already imply
the bound. The audit therefore does one thing: it checks whether the published upper-bound
construction preserves the given attractor `Γ`, and whether the published lower bound applies
to the repair count.

Method: read the 2025 additive-sensitivity preprint (arXiv:2506.22778) in full, including the
proof of its Lemma 1, Lemma 2 and Theorem 3.2; take the 2023 lower bound from its Theorem 3.1
statement; then write the two implications out as proofs (`proofs.md`). No new mathematics was
attempted before this check, because the check decides whether new mathematics is needed.

## 2. Audit table

| # | Result applied | Exact statement | What it implies for `R(n)` | Settles the target? |
|---|---|---|---|---|
| A1 | Kempa–Prezza, STOC 2018 | definition of attractor and `γ` | fixes the object | definition only |
| A2 | Akagi–Funakoshi–Inenaga, Inf. Comput. 291 (2023), as stated in Theorem 3.1 of arXiv:2506.22778 | `AS_edit(γ, n) = Ω(√n)` for `edit ∈ {sub, ins, del}`, over the alphabet regime of its construction (one distinct separator character per term, so the alphabet grows with the parameter) | with the counting bound (E1): `R_A(n) >= Ω(√n)` over that alphabet; **no binary lower bound** | lower half only outside the binary regime |
| A3 | Fujie–Shibata–Nakashima–Inenaga, arXiv:2506.22778, Lemma 1 | there is `A` with `|A| = O(√n)` covering every substring of `T'` that has an occurrence in `T` through the edit position | supplies the augmentation set | yes, ingredient |
| A4 | same, Lemma 2 | for **any** attractor `Γ` of `T`, `Γ' = Γ ∪ A ∪ {i}` is an attractor of `T'` | `r(T, T', Γ) <= |A| + 1 = O(√n)` **for every `Γ`** | yes, upper half |
| A5 | same, Theorem 3.2 | `AS_edit(γ, n) = O(√n)` | weaker than A4 for this problem; A4 is the constrained form | superseded by A4 |
| A6 | Kociumaka–Navarro–Prezza, LATIN 2020 | `γ(T) = O(n / log n)`, tight | shows `Θ(√n)` is not a restatement of "`γ` is small" | context |

## 3. The decisive check: does the known construction preserve `Γ`?

Yes. This is the whole audit in one line.

Lemma 2 of arXiv:2506.22778 is stated as "For any strings `T` of length `n`, there exists a
string attractor of `T'` of size `γ(T) + O(√n)`", and its proof begins: "Let `Γ` be a string
attractor of `T`. We show that there exists a string attractor `Γ'` of `T'` whose size is
`|Γ| + O(√n)`." It concludes: "there exists a string attractor `Γ' = Γ ∪ A ∪ {i}` of size
`|Γ| + O(√n)`."

So the construction is an **augmentation**, not a replacement. It works for an arbitrary
attractor `Γ`, minimum or not. The repair constraint — keep `Γ`, add positions — is exactly
what the proof does. There is no gap between "there is a small attractor of `T'`" and "the
given `Γ` can be repaired cheaply": the published proof gives the second directly.

Had the proof built a fresh `Γ'` with `Γ ⊄ Γ'`, the repair bound would only have been
`|Γ| + O(√n) = γ(T) + O(√n)`, which is not `O(√n)` when `γ(T)` is large, and the question
would have been open. That is not what the proof does.

## 4. What the audit establishes

Two implications, both written out in `proofs.md`:

**Upper bound (Theorem A).** For every `T`, every substitution, and every attractor `Γ` of `T`,

```
r(T, T', Γ) <= ⌊√n⌋ + ⌈√n⌉ + 2.
```

Derivation: apply Lemma 1 to get `A`; `A` covers `S_1`, `{i}` covers `S_2`, and `Γ` covers
`S_3` because a substring outside `S_1 ∪ S_2` has no occurrence through `i` in either string,
so the `Γ`-stabbing occurrence of `T` survives in `T'`. This is Lemma 2 with the constant made
explicit.

**Lower bound (Theorem B), in the 2023 alphabet regime only.** For a constant `c > 0` and infinitely many `n`,

```
R_A(n) >= c √n,
```

where `R_A(n)` is the same maximum over strings whose alphabet is the alphabet of the 2023 construction. Derivation: take the 2023 `Ω(√n)` additive-sensitivity family; for any minimum `Γ` of its `T`, the counting bound gives `r >= γ(T') - γ(T) = Ω(√n)`. The construction uses a distinct separator character per term, so its alphabet is not binary and it does not give a binary lower bound. The bound is also for infinitely many lengths, not uniformly for all sufficiently large `n`.

**Conclusion.** The repair upper bound `r <= ⌊√n⌋ + ⌈√n⌉ + 2` follows from A4 for binary strings: the upper-bound construction already satisfies the retention constraint. The lower half does not transfer: A2 is not a binary statement. So the binary target `R(n) = Θ(√n)` is **not** fully settled by the cited literature. The kill does not depend on this. Kill condition 1 is about the upper bound and the retention of `Γ`, and both hold.

## 5. What remains unresolved

The audit must name the statements that are still open. One concerns the target itself; four more were examined, and none is a substantive new lemma.

**(U0) The binary lower bound.** A2 holds over the alphabet regime of the 2023 construction, which uses a growing collection of separator characters. It does not give `R(n) = Ω(√n)` for binary strings, and no binary lower-bound family was constructed in this pass. So the binary lower half of the target is not established. This is a limit of the citation, not a new line of work: the assignment forbids constructing a new family here.

**(U1) The exact constant and the lower-order term.** Theorem A gives about `2√n`; Theorem B
gives an unspecified `c`. Closing the constant is a different question. It is not a meaningful
target guarantee: a constant factor in a `Θ(√n)` bound is not a new theorem, and the assignment
forbids treating a numerical refinement as the contribution.

**(U2) The parameterized version.** The published bound is in `n` only. A bound of the form
`r <= f(γ(T), n)` with `f` better than `O(√n)` for small `γ` is not stated in the cited
results. Two immediate bounds bracket it: `r <= γ(T) + O(√n)` from (E2) plus A5, and
`r <= 2√n + 3` from A4. Whether a strictly better parameterized bound holds was **not**
attempted to proof in this pass, and no evidence for one was found. This is the only candidate
with any mathematical content, and it is not the assignment's target.

**(U3) The separation question (T3).** Is there an infinite family with
`r(T, T', Γ) = ω(γ(T') - γ(T))`? The bounds give `γ' - γ <= r <= γ'`, so a separation needs
`γ' - γ = o(γ')`, i.e. an edit that barely changes `γ` while the fixed `Γ` is badly aligned
with `T'`. No such family was constructed in this pass. The trivial family `T = a^n` gives
`r = 1` and `γ' - γ = 0`, a ratio of `1/0`, not an asymptotic separation; the 2023 lower-bound
family does not give a separation either, as far as this pass determined. This question is
**not** the target, and the assignment says a separation matters only if the target bound were
false. The binary upper bound is published, so it is not false.

**(U4) The algorithmic question (T4).** The repair problem is exactly minimum hitting set with
preselected elements: the universe is `Substr(T')`, the sets are `W(P) = ∪{[l, r] : T'[l..r] = P}`,
and `Γ ∪ A` is an attractor iff `A` hits every `W(P)` that `Γ` does not already hit. The
minimum-attractor problem is the same hitting set without preselection. So there is no new
algorithm: it is the same NP-hard problem with a constraint, and the only structural content is
the `O(√n)` bound, which is A4. This is kill condition 3.

## 6. Verification limits

- The 2025 preprint was read directly, including the proofs of Lemma 1, Lemma 2 and Theorem 3.2.
- The 2023 lower bound was taken from Theorem 3.1 of that preprint, which attributes it to
  Akagi, Funakoshi and Inenaga, Inf. Comput. 291 (2023). The 2023 lower-bound construction was
  **not** read in full in this pass. The lower bound is used only through its statement
  `AS_sub(γ, n) = Ω(√n)`, and the counting bound is elementary, so a misreading of the
  construction would not change the conclusion unless the statement itself is wrong.
- No independent re-derivation of Lemma 1 was done. Lemma 1 is used as published. A wrong
  Lemma 1 would change Theorem A's constant, not its order.
- The conclusion would be overturned only if Lemma 2's construction did **not** contain `Γ`.
  The proof text says it does, in three places (statement of the proof, the displayed
  `Γ' = Γ ∪ A ∪ {i}`, and the size `|Γ| + O(√n)`).
- **Alphabet regime.** The 2023 lower bound is a statement over an alphabet that grows with
  the parameter, because the construction uses one distinct separator character per term. The
  RQ-005 protocol freezes `R(n)` over binary strings. The lower bound is therefore carried
  only in the alphabet regime of its construction, and the binary lower bound is not claimed.
- **Uniformity.** The 2023 lower bound is stated for infinitely many lengths. A bound that
  holds uniformly for all sufficiently large `n` is a different statement, and is not claimed
  here.

## 7. Kill-gate mapping

| kill condition | status |
|---|---|
| the existing sensitivity proof already preserves the original witness set and gives the bound | **met** — Lemma 2 constructs `Γ ∪ A ∪ {i}` |
| the tight bound follows from known lower bounds plus an existing constructive upper bound | **met** — A2 + A4 |
| the only algorithm is ordinary hitting set with preselected elements | **met** — U4 |
| the only surviving result is a finite counterexample to greedy witness selection | not applicable; no solver was run |
| the distinction depends on restrictions introduced after seeing results | not applicable; no restriction was introduced |
| no substantive mathematical gap remains | **met** — U1–U4 are not the target and none is a new lemma |

## 8. What was not done, and why

- **No tiny oracle.** The assignment allows `tiny-oracle/` only if the literature gate
  survives. It does not survive, so no solver, no enumeration and no `results.json` were
  produced. Running the enumeration would only re-confirm bounds that are already proved for
  all `n`.
- **No benchmark, no corpus, no production change.** Out of scope by the assignment.
- **No reopening of CDG-RQ-003 or CDG-RQ-004.** Neither was read for this audit beyond what the
  assignment states about them.
