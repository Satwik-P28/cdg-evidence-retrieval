# Problem statement — minimum sufficient evidence under an exact reconstruction contract

This file fixes the instance, the contract and the evidence languages. Everything later in
this directory refers to these definitions and to no others.

## 1. Instance

A **bounded instance** is a tuple `(Σ, T, Q, L, 𝓛, D)`:

| symbol | meaning |
|---|---|
| `Σ` | finite alphabet of token ids, `|Σ| >= 2` |
| `T` | the source, `T ∈ Σ^n`; the length `n` is known to the decoder |
| `Q` | the obligation family, `Q = (P_1, ..., P_q)`, each `P_i ∈ Σ^{m_i}` with `1 <= m_i <= L` |
| `L` | the maximum phrase length; part of the instance, not a tuning knob |
| `𝓛` | the evidence language (section 3) |
| `D` | the decoder, a fixed deterministic map from evidence to answers |

The instance is bounded because `n`, `L`, `q`, `Σ` and `D` are all fixed before any question
is asked. There is no distribution over sources and no query workload beyond `Q`.

## 2. Contract

For a source `U ∈ Σ^n` and a phrase `P` with `1 <= |P| <= L`, the **overlapping occurrence
set** is

```
Occ(P, U) = { s : 0 <= s <= n - |P| and U[s .. s+|P|) = P }.
```

The **answer map** of the instance on `U` is

```
α_U : Q -> 2^{0..n},   α_U(P) = Occ(P, U).
```

The **reconstruction contract** is: for every `P` in `Q`, output the exact set `α_T(P)`.

The contract is exact and total:

- every obligation is answered, including obligations whose answer is the empty set;
- the answer is a set of start positions, so it is a span set, not a count and not a rank;
- no approximation, no confidence value, no "top-k", no coordinate outside the span set;
- the decoder may not answer a superset or a subset of the true span set.

Two things are deliberately **not** in the contract: reconstructing `T`, and answering
phrases outside `Q`. That is the whole difference from ordinary compression, and section 5
makes it precise.

## 3. Evidence languages

Evidence is what the decoder is given besides the instance parameters. Three languages are
used in this report.

**Literal evidence `𝓛_lit`.** `E` is a bit string. The decoder has no access to `T`. This is
the classical "describe the answer" language and it is used only for the counting bound.

**Positional evidence `𝓛_pos`.** `E = (S, T[S])` where `S ⊆ [0, n)` is a set of revealed
positions and `T[S]` is their values. The decoder reads only the revealed positions. The
**consistent set** is

```
C(S) = { U ∈ Σ^n : U[i] = T[i] for every i in S }.
```

This is the language that models "retain the minimum evidence": the retained evidence is a
partial source, and its size is `|S|`.

**Joint evidence `𝓛_joint`.** Two revisions `T, T'` with a verified alignment, and evidence
`E = (S, T[S], S', T'[S'], A)` where `A` is the alignment. The decoder reads only revealed
positions, and it knows `A`, so a revealed position on one side determines its aligned image
on the other. This language is defined here because the assignment asks about "related
revisions", but it is **not solved** in this Stage 0 pass; see `02-lower-bound.md` section 6
and `stage0-decision.md`.

## 4. Sufficiency and the minimum

**Sufficiency.** Evidence `E` is **sufficient** for `T` iff

```
α_U = α_T   for every U in C(E).
```

That is: the evidence pins down the answers, not the source. A source that differs from `T`
everywhere outside `S` is allowed, as long as every obligation gets the same span set.

**Minimum.** For an evidence language `𝓛`,

```
μ(𝓛, T, Q) = min { |E| : E ∈ 𝓛 and E is sufficient for T }.
```

For `𝓛_pos` the size is `|S|`; for `𝓛_lit` it is the bit length.

**Decoding constraints.** Three are imposed, and one is deliberately left out:

- `(D1)` the decoder knows `n`, `Q`, `L`, `Σ` and the evidence language;
- `(D2)` the decoder reads only the revealed positions, and it may not guess a value;
- `(D3)` the decoder is deterministic and must answer every obligation;
- **not imposed:** a bound `c` on the decoder's operation count. Without such a bound the
  minimum evidence is a pure information quantity, and a decoder may be arbitrarily slow.
  This is a real gap in the formulation and it is recorded as missing in
  `stage0-decision.md`.

## 5. Why this is not ordinary compression

Ordinary compression asks for the shortest description from which `T` can be rebuilt. Here:

- Any `E` that rebuilds `T` is sufficient, so `μ(𝓛_pos, T, Q) <= n` always, and the
  interesting quantity is how far below `n` the contract allows the evidence to go.
- The contract can also force the evidence up to `n`: if `Q = {(a^m)}` and `T = a^n`, then
  every position belongs to an occurrence and every position must be revealed
  (`02-lower-bound.md`, Corollary 5.1). So the query contract is not a free win; it is a
  different objective, and it can be as demanding as reconstruction.
- The object of study is therefore the pair (contract, minimum), not the compressed size of
  a document. A representation that is small as a compression of `T` can be useless here,
  and a representation that is large can be optimal.

## 6. Out of scope for this pass

- No corpus, no benchmark, no timing comparison.
- No production code and no change to any existing code path. The only code is
  `checks/tiny_solver.py` and `checks/run_checks.py`, which are exact solvers on tiny
  instances.
- No claim about real documents. Every number in this directory comes from a finite
  exhaustive check on binary instances of length at most 8.
- No claim of novelty. `prior-art-attack.md` and `stage0-decision.md` decide that question,
  and the decision is negative.
