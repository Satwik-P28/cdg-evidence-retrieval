# Stage 0 decision — CDG-RQ-005

## Decision

**KILL.**

The upper-bound construction of the 2025 additive-sensitivity paper is witness-preserving: it
starts from an arbitrary attractor `Γ` of `T` and returns `Γ ∪ A ∪ {i}` with `|A| = O(√n)`.
So the constrained repair bound `r <= ⌊√n⌋ + ⌈√n⌉ + 2` is a corollary, not an open question.
That statement is over binary strings, because it uses only `T` and `n`.

The lower bound is the 2023 `Ω(√n)` additive-sensitivity family plus the elementary counting
bound. That family uses an alphabet that grows with the parameter, so it gives
`R_A(n) = Ω(√n)` in that alphabet and **not** a binary lower bound. The binary statement
`R(n) = Θ(√n)` is therefore not fully settled by the cited literature. The kill does not
depend on this: kill condition 1 is about the upper bound and the retention of `Γ`.

## Why

The assignment's first kill condition is met exactly:

> the existing sensitivity proof already preserves the original witness set and gives the bound

Lemma 2 of arXiv:2506.22778 is stated for an arbitrary attractor `Γ` and concludes
`Γ' = Γ ∪ A ∪ {i}`. The retention constraint costs nothing. The second kill condition is met
in the alphabet regime of the 2023 construction: there the tight bound follows from a known
lower bound (2023) plus the existing constructive upper bound (2025). It is **not** claimed for
binary strings, because the 2023 construction is not binary. The third is met as well: the
repair problem is minimum hitting set with preselected elements, the same problem as
computing `γ`.

## What was checked

1. Read arXiv:2506.22778 in full: Lemma 1, Lemma 2, Theorem 3.2, and the `S_1 / S_2 / S_3`
   partition.
2. Confirmed that Lemma 2's proof starts from `Γ` and adds, rather than building a fresh
   attractor. This is the decisive check.
3. Wrote the two implications out as proofs (`proofs.md`, Theorems A and B) with explicit
   constants: `r <= ⌊√n⌋ + ⌈√n⌉ + 2` over binary strings, and `R_A(n) >= c√n` in the 2023
   alphabet.
4. Checked the four deliverables (`theorem-attempts.md`): T1 and T2 are corollaries, T3 was
   attempted and not constructed (and is moot), T4 is the definition of the problem.

## What remains unresolved

One item concerns the target itself, and four more were examined; none of the four is a
substantive new lemma:

- **U0.** The binary lower bound. Not established: the 2023 construction uses a growing
  alphabet. Not pursued, because the assignment forbids constructing a new family here.
- **U1.** The exact constant and lower-order term. Not a meaningful target.
- **U2.** A parameterized bound `r <= f(γ(T), n)` better than both `γ(T) + O(√n)` and
  `2√n + 3`. The only item with mathematical content. Not attempted to proof, and not the
  assignment's target.
- **U3.** An infinite separation family with `r = ω(γ' - γ)`. Not constructed. Moot, because
  the binary upper bound is already published.
- **U4.** An algorithm other than hitting set with preselected elements. None exists; the
  problem is the same NP-hard hitting set.

## What was not done

- No `tiny-oracle/`. The assignment allows it only if the literature gate survives. It does
  not survive. No `oracle.py`, `verify.py`, `test_oracle.py`, `counterexamples.json` or
  `results.json` was written.
- No benchmark, no corpus, no production change, no workflow change.
- CDG-RQ-003 and CDG-RQ-004 were not reopened.

## What would reopen this

Only one thing: a demonstration that Lemma 2's construction does **not** contain the given
`Γ`, or a single instance with `r(T, T', Γ) > ⌊√n⌋ + ⌈√n⌉ + 2`. The first is contradicted by
the proof text; the second is a finite check. Neither was found.

## Pins

- Repository: `Satwik-P28/cdg-evidence-retrieval`
- Branch: `research/cdg-rq-005-attractor-repair`
- Base: `main` at commit `1e2f829ebe1905972258d2da5fcac18565fe992c`, tree
  `aa02cc53d1a3c3f5abc5ad3b91c022bbb0c8d094`
- Stage 0 artifacts commit: `f84ff7d82ab69ba0f782f8161756f9744e123990`, tree
  `cedcfedf916be6b17e3965595c5c788e68284ad6`
- Alphabet-regime revision: `c9c5023ae7ede8ce4236ce51c6d6e2ba31c54a41`, tree
  `9c6175cee17f505b91642700e0bc2a590c137487`
- Branch head: the commit that adds this line. Its hash and tree are recorded in the PR body
  and in the Stage 0 report, because a file cannot contain the hash of the commit that
  contains it.

## Closing statements

- **Branch:** `research/cdg-rq-005-attractor-repair`
- **Head and tree:** recorded below.
- **Stage 0 decision:** KILL.
- **New mathematical claim:** none survived. No new claim is asserted.
- **Exact existing result that most nearly implies the target:** Lemma 2 of Fujie, Shibata,
  Nakashima and Inenaga, *Tight Additive Sensitivity on LZ-style Compressors and String
  Attractors*, arXiv:2506.22778 (2025), which gives the binary upper bound. Theorem 3.1 of the
  same paper (Akagi, Funakoshi, Inenaga, Inf. Comput. 291, 2023) gives the lower bound only in
  the alphabet regime of its construction.
- **Binary `Θ(√n)`:** not established. The upper half is binary; the lower half is not.
- **Cheapest step that would falsify the claim:** exhibit one string `T`, one substitution and
  one minimum attractor `Γ` with `r(T, T', Γ) > ⌊√n⌋ + ⌈√n⌉ + 2`. An exhaustive check over
  binary strings of length up to 8 would settle it in seconds.
