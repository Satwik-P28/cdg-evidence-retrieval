# Verification receipt: initial hosted anchor screen

Frozen original head: 043a1421880debff1bf554a1c3c2be7cb69d1db6
Run: https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/47475968426
Job: 145535372481 (success); artifact: 15913687812 (retention-limited).
ZIP SHA-256: 27a295636c6f20709391bc435d91b1f29a8c1af0237e944aa91d3eeddafd77ba (downloaded ZIP matched GitHub digest).
costs.json SHA-256: fa7fee16be834b09168a8826826337c1b5e7c036bb9a3d3938cd2730378ec130
results.json SHA-256: 9ef7ce5823554463f1c72ac6bcdeeb0b8af653b2d8ec9b2dadac617922931501

A separate Python exhaustive literal-subset calculation, run outside the hosted workflow on the downloaded original artifact, independently reproduced all 64 optima and both greedy comparators, checked every selected witness, all admitted integer cost bounds, identity-manifest digests and full expected result coverage. 16 histories, 108 revisions; 605 reported codec roundtrips (not independently decoded from raw source in this audit). 19 of 64 history/window pairs strictly improved over matched window greedy. Repeated windows are not independent samples. No inference, speedup, complete archive saving or source-family generalization is warranted.

| Corpus | W | Snapshot payload | Window greedy | Exact window | Last-K literal greedy | Histories improved vs window greedy |
|---|---:|---:|---:|---:|---:|---:|
| CPython | 1 | 651311 | 330410 | 330402 | 146199 | 1 |
| CPython | 2 | 651311 | 293317 | 293073 | 146199 | 3 |
| CPython | 4 | 651311 | 175800 | 175800 | 146199 | 0 |
| CPython | 8 | 651311 | 176168 | 175728 | 146199 | 1 |
| BIPs | 1 | 548041 | 295738 | 293637 | 118501 | 3 |
| BIPs | 2 | 548041 | 199137 | 198868 | 118501 | 2 |
| BIPs | 4 | 548041 | 144634 | 142311 | 118501 | 5 |
| BIPs | 8 | 548041 | 121306 | 109027 | 118501 | 4 |

Interpretation: the exact finite-window method always matches or beats the comparator in its own feasible class, but loses to last-K-literal greedy on every CPython window. Only BIPs W=8 beats last-K-literal greedy in these descriptive totals. Do not promote. The prior selection sampled exposed corpus families and excludes short or oversized histories; no prospective test.

## Rigor gates
The separately implemented Python verifier is now a hosted gate, including negative controls for missing/duplicated rows, wrong optimum, invalid witness and tampered identity. It does not prove that all omitted edges are ineligible because rejected compressed costs are not retained, nor authenticate original bytes from hashes alone. Future codec-cost generation must retain rejected costs and independently reconstruct fresh pinned sources before making stronger claims. Keep original artifact identity; do not replace original run with later checks. Record environment and exact head, checkout, code digests and run attempt. No changes to frozen NCUR/R129. Independent human review remains pending.
