# WIKECD_INVESTIGATION.md — R242

Raw evidence: `raw/wikecd-probe.json`, `raw/wikecd-pip-freeze.txt`. Code:
`experiments/round-242/wikecd_probe.py`. Table: `tables/wikecd.csv`.

## 1. The question R240 left open

R240 reported that WikECD 0.1.1 selected no deltas on every history it was given, and
described that as a property of the value model. A reviewer could reasonably answer
that the authors misused the API, passed the wrong representation or mis-set a
parameter. R242 reads the installed upstream source and runs three synthetic histories
to separate those explanations. The installed distribution is `wikecd==0.1.1` from
PyPI; module digests are in the raw file.

## 2. What the published code does

`compress_article` passes only revision **lengths** to the planner:

```
chosen_transitions, partitions = optimal_partition_indices(
    sizes, time_budget=time_budget, ...)
```

and the planner computes

```
diffs   = [2 * abs(sizes[i] - sizes[i-1]) for i in 1..n-1]
values  = [diffs[i-1] - sizes[i-1] for i in 1..n-1]   # memory_saved_values
weights = [sizes[i-1] + diffs[i-1] ...]              # time_cost_weights
items   = [(i, v, w) for ... if v > 0 and w > 0]
if not items: return set(), [[i] for i in range(n)]
```

(`compression/diff_utils.py`, `compression/partitioner.py`; exact lines and SHA-256 in
`raw/wikecd-probe.json`). Two consequences follow directly from the code:

1. **Value is a size-change heuristic.** `value = 2|Δsize| − size_prev` is positive
   only when a revision more than doubles (or grows by more than half) in length. A
   content edit that keeps the length roughly constant has a negative value and is
   filtered out before any solver runs. Content similarity is never seen.
2. **The budget is in the wrong unit.** `time_budget` defaults to `n²`, while every
   weight is in bytes. For a six-revision history the default budget is 36; the
   smallest measured weight is 126,630. No delta can be afforded at the default, and
   R240's largest cell (32·n² = 1,152) is still four orders of magnitude too small.

The patch representation compounds this: a "delta" partition stores the complete
`difflib.ndiff` output, including unchanged lines, so a one-line edit in a 111 KB
article produces a 114,525 B patch.

## 3. Three histories

| history | revisions | published values | default budget | deltas at default | deltas at 1e9 (diagnostic) | retained at default |
|---|---:|---|---:|---:|---:|---:|
| constant-size content edit (one line changed in ~111 KB) | 4 | −111,427 / −111,438 / −111,434 | 16 | 0 | 0 | 144,497 B |
| size swing (14 KB ↔ 70 KB) | 6 | +98,490 / +42,210 / … | 36 | 0 | 5 | 3,525 B |
| upstream's own test shape (`a`, `ab`, `abc`) | 3 | +1 / 0 | 9 | 1 | 1 | 287 B |

Readings:

* The content-edit history **cannot** select a delta at any budget, because every value
  is negative. This is the mechanism R240 observed on Wikipedia.
* The size-swing history has positive values, yet still selects **nothing** at the
  default budget or at 32·n², because 36–1,152 cannot pay a 126,630 B weight. With a
  budget of 10⁹ — not an upstream setting, run only as a diagnostic — it selects five
  deltas and shrinks the serialized article from 3,525 to 3,243 B (8%). The patch
  payload at that point is 426,300 B of ndiff for a 70 KB source; gzip is doing the
  work, not the delta.
* The only case that selects a delta at the default budget is upstream's own
  three-byte test, where the weights happen to fit `n²`. That is why the package's
  sanity test passes while no realistic article ever deltifies.

## 4. Verdict

The literal-only output is **not** an input-representation or parameter error by the
R240 authors. It follows from two published implementation choices: a value function
that measures length change rather than content change, and a time budget expressed in
squared revision counts while costs are expressed in bytes. Even if a caller picks the
one combination that admits a delta (a huge undocumented budget on a size-swinging
history), the patch encoding stores the full diff, so the gain is marginal.

The manuscript must therefore describe WikECD 0.1.1 as a system whose published planner
does not select differential coding for steady-size article histories, and must not
attribute the resulting ratio to CDG's algorithm. R240's partition comparison stays a
comparison against a literal-only store (L16).

## 5. Limits

* Two synthetic histories and one upstream test shape; no new Wikipedia fetch for this
  probe. The native-article evidence remains R240's.
* The probe calls the upstream API as published; it does not patch the value model. A
  corrected value model would be a different composition and is not attributed to
  WikECD.
* The 10⁹ diagnostic is explicitly not an upstream setting and is not used for any
  comparative claim.
* Only the compression path is exercised; retrieval, partitioning and storage classes
  are out of scope for this question.
