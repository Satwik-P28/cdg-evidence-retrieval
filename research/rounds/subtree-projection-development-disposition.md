# Exact cross-kernel projected subtree reuse: development disposition (2026-12-03)

**Disposition: retain as experimental research; overall performance screen not met. No production algorithm, retrieval speed, external replication or novelty claim.**

Frozen scalar engine commit 013a618e28d63f3b575c23d73d852614e2eb78ba. Candidate is exact byte-based feature-column interning within an immutable snapshot; constant keys include domain length and IEEE bit identity, no floating-point reassociation. Initial candidate and oracle controls are in scripts/subtree_projection_experiment.py and scripts/benchmark_interned_projection.py. Fresh workload test registered in 9d651c8cace89a1b9c60056c555861c5f4fc0f5d, workflow/source head 0c9ec9c37f39452dce7b971acd1088d198524304.

## Results

Initial single-runner synthetic result 1.154/1.233/1.068x versus exact per-kernel caching. Same-workload independent hosted jobs in run 47161567146 reproduced 1.130–1.142x, 1.219–1.228x, 1.068–1.073x respectively; these are internal repeat measurements, not fresh workload confirmation.

The separately predeclared fresh synthetic workload adds 4 domains, varying row count, deeper trees and repeated subtrees, prepared per-kernel baseline and signed zero. Seeds 8201/8202/8203, 9 randomized paired blocks per design per hosted job. All three jobs (144469379869, 144469379813, 144469379178) actually executed oracle, timing and memory steps. 12,960 fresh scalar vector comparisons, zero mismatches; 81 fresh paired blocks, setup inclusive, oracle excluded, memory measured separately with tracemalloc.

| Fresh design | Median ratio vs prepared baseline (range of 3 runner medians) | Median ratio vs exact per-kernel (range) | Peak Python bytes: candidate / exact per-kernel / prepared | Screening |
|---|---:|---:|---:|---|
| 8201, small shared | 1.0465–1.0566 | 1.0533–1.0627 | 327075 / 321601 / 321815 | 2/3 runner jobs pass |
| 8202, larger shared | 1.0160–1.0230 | 1.0291–1.0340 | 393415 / 372132 / 375954 | 0/3 pass |
| 8203, larger unshared | 1.0032–1.0081 | 1.0154–1.0219 | 391504 / 371147 / 373515 | 0/3 pass |

The predeclared screen was median speedup >=1.05 versus both competitors and peak traced allocation <=1.10 times the smaller baseline memory. Overall 0/3 runner jobs passed all three designs. Do not optimize thresholds after observing these results. This screen is not a statistical generalization guarantee. Traced Python allocation is not total RSS. The fresh synthetic designs are now exposed and may be used for development only.

Raw archive verification: all 3 ZIP digests, CRC checks and 24 internal manifest entries verified, and every ratio and screening decision recomputed from raw samples (interactive independent evidence review).
- https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/47166905376/artifacts/15757165148 SHA256 9e25f122d6037bb1c75a8e23539b5842b6b71089d1c35438e0f13ddf21206804
- https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/47166905376/artifacts/15754424552 SHA256 86fce13370b917f230e520d46bff5ed4e061e522143c1279e9f22bd55d4df0b1
- https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/47166905376/artifacts/15755688057 SHA256 d8997e65ae1a545d70dae85416f661d2886ed12cbdc38f46a14266375438d0bc

## Reproduce

Use the read-only workflow .github/workflows/subtree-projection-oracle.yml, exact engine commit and candidate source, Python 3.12 with zstandard==0.25.0 and rapidfuzz==3.14.3. Run the three scripts with --engine experiments/round-292/engine.py (benchmark scripts also take --out). Store runner identity, versions, raw timing blocks and SHA-256 manifests. No holdout consumption.

## Next independent hypothesis

Key construction is a plausible remaining cost, not yet established by profiling. Compare equal-budget bounded exact node-key memoization and prepared per-kernel memoization, with setup, memory and identity-lifetime accounting. Profile before selecting optimization; measure separately on development data and freeze genuinely fresh workloads before confirmation. Preserve negative results. Do not change the original experiment, claim speed from arithmetic counts, or promote the candidate to production.
