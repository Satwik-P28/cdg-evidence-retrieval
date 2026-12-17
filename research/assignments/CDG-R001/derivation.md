# CDG-R001: derivation of the co-access benefit bound (frozen)

**Frozen before any held-out evaluation.** This file defines the bound. It is
hashed in `manifest.json` before the held-out run, and the definition below is
not changed afterwards. A failed validity or tightness test is recorded as a
negative result, not repaired by rewording the bound.

Everything here uses the committed Phase 0.1 definitions. No committed artifact
is rewritten, no dataset is downloaded, and no production code is modified.

## 1. Objects, exactly as the committed code defines them

Fifteen layouts `L` are enumerated per workload instance
(`experiments/joint-evidence/candidate_layouts.py`):

- **Conventional** `L_c` (12): `independent_zstd`; `fixed_4096/16384/65536`;
  `cdc_1024/4096/16384`; `adjacent_para_2/4/8`; `shared_para`; `shared_cdc_1024`.
- **Co-access** `L_x` (3): `coaccess_para_2/4/8`, grouped by annotated query
  co-access. Enumeration of this family consumes gold structure, which is why it
  is the oracle-informed space and never the blind baseline.

For a layout `G`:

- `S(G)` — persisted bytes (pack + index, or the linked pack for hypothetical
  layouts).
- `U(G)` — expected update bytes, `mean_d` of the compressed bytes of the
  distinct frames holding any byte of document `d`.
- `C(G, q)` — the exact minimum acquisition cost for query `q`: a weighted
  set-cover over candidates, where a selected frame is charged once per query
  and each selected candidate is charged `token_weight` times its raw bytes.
- `J(G) = lambda_s S(G) + sum_q C(G, q) + lambda_u U(G)`, with the protocol
  weights `lambda_s = 1`, `lambda_u = 3`, `token_weight = 0.25`,
  `read_weight = 1`.

Matched-format accounting (review item C1, arm B) charges **every** layout its
`CDGLK1` serialised length, `S(G) := storage_serialized_bytes`. This derivation
uses arm B only, so no layout conclusion here depends on the heterogeneous
encoding mix.

Budget and optima, for budget factor `beta`:

```
cap      = beta * S_min,        S_min  = min_{G in L_c} S(G)
F(beta)  = { G in L : S(G) <= cap }
J_conv   = min_{G in L_c and F} J(G)
J_ind    = min over the two acquisition-blind rules restricted to L_c of J(G)
J_joint  = min_{G in F} J(G)
```

The target quantity is the incremental co-access benefit

```
I(beta) = (J_conv - J_joint) / J_ind  >= 0
```

## 2. Identity: a per-layout lower bound is all that is needed

```
min_{G in F} J(G) = min( J_conv , min_{G in L_x and F} J(G) )
```

Therefore

```
I(beta) = max( 0 , max_{G in L_x and F} ( J_conv - J(G) ) ) / J_ind.        (1)
```

Equation (1) is an identity, not an approximation. It says the maximum
incremental benefit is exactly the largest advantage any single feasible
co-access layout holds over the conventional optimum. Substitute any lower bound
`LB(G) <= J(G)`:

```
B(beta) = max( 0 , max_{G in L_x and F} ( J_conv - LB(G) ) ) / J_ind  >=  I(beta).   (2)
```

Validity of (2) needs no distributional assumption, no concentration argument
and no independence assumption. It needs only `LB(G) <= J(G)` and `J_ind > 0`.
This is the whole structure of the certificate: a max-plus substitution in a
finite set of three alternatives.

## 3. Three instantiations

### B0 — the envelope bound (already in the committed artifacts)

`J_conv <= J_ind`, because both minima are taken over conventional layouts and
the blind rules choose inside that space. Hence

```
I(beta) <= (J_ind - J_joint) / J_ind = H(beta).                             (3)
```

`H` is the reported headroom. `B0 = H` is available at zero additional cost
**given the completed measurement**, because `H` is recorded in the committed
`matched_format_rows.csv` and `matched_format_results.json`. It is *not*
available in a cold start: computing `H` requires `J_joint`, that is, the exact
solve it would certify.

### B1 — the storage/update bound

All frame costs and token costs are non-negative, so `C(G, q) >= 0` and

```
LB1(G) = lambda_s S(G) + lambda_u U(G) <= J(G).
```

`B1` follows from (2). It needs only `S` and `U` of the three co-access layouts,
which are free once the layouts are enumerated. It prices no read at all.

### B2 — the LP-relaxation bound

For one query, the exact program is a binary covering program: `x_c` selects a
candidate, `y_f` activates a frame, coverage rows require every required facet to
be covered, activation rows require `y_f >= x_c` for every candidate-frame
incidence, and the objective is `sum_f read_weight * c_f y_f +
token_weight * sum_c b_c x_c`. Its LP relaxation replaces `{0,1}` by `[0,1]`.

The relaxation's feasible set contains the integer feasible set and its costs
are non-negative, so

```
LP(G, q) <= C(G, q)   for every G and q,
LB2(G) = lambda_s S(G) + lambda_u U(G) + sum_q LP(G, q) <= J(G),
B2     = max(0, max_{G in L_x and F} (J_conv - LB2(G)) / J_ind).            (4)
```

`LP <= IP` is the standard relaxation inequality for a covering program. Its
integrality gap is bounded by `H_n` and can be as large as `Theta(log n)` in the
worst case, so B2 is not guaranteed to be tight; the measured gap is reported
per instance.

## 4. Ordering and the honest strength statement

- `B2 <= B1` always, by `LP(G,q) >= 0`.
- `B0` and `B2` are **not** ordered. B0 uses the fact that no conventional layout
  beats `J_ind`; B2 uses a per-layout price floor. Either can be smaller.
- Therefore the only defensible claim is: **the tightest bound this class can
  offer is `min(B0, B2)`, and B0 is free only after the exact solve.**
- No bound in this class can be tighter than the exact quantity, and (1) shows
  the exact quantity is a maximum over three alternatives. A certificate that
  is materially tighter than `B0` must therefore price at least one co-access
  layout's per-query read cost. `B2` is the strongest such price that is not an
  exact integer solve.

## 5. What the derivation does not claim

- It does not claim that co-access layouts are useless in general. It bounds the
  incremental benefit **within the evaluated layout families, workloads and
  objective weights of Phase 0.1**.
- It does not claim a physical I/O or latency result. `J` is an explicitly
  weighted exchange rate.
- It does not claim novelty for the relaxation inequality, which is textbook.

## 6. Falsification conditions (checked in `results.csv`)

The derivation is rejected if any of these occurs:

1. `B2 < I - 1e-12` on any instance (a valid counterexample).
2. `LP(G, q) > C(G, q) + 1e-9` on any instance (the relaxation is not a lower
   bound as implemented).
3. A negative LP value or a non-finite bound.
4. `B1 < I - 1e-12` on any instance.

Any one of these is reported as a failed derivation with the offending instance
named. It is not silently fixed and the held-out numbers are not re-run with a
different bound.
