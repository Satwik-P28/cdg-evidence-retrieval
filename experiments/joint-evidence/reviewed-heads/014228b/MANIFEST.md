# Reviewed head 014228b: preserved Phase 0.1 artifacts

Review 2 (chatgpt-pr149-review-2.md) reviewed commit `014228b` and required that the corrected
heterogeneous-format results be preserved under that exact head. They are preserved twice over:
immutably in git at `014228b`, and here by digest. Nothing in this directory is regenerated.

Retrieve any artifact with:

```
git show 014228b:<path> > <path>
sha256sum -c SHA256SUMS.txt   # run from experiments/joint-evidence
```

| artifact | sha256 |
| --- | --- |
| `protocol.json` | `8ab08ef0317587f985ac2591abf954ad01fc5e7668adb56b7abbcce9b4ae9d2b` |
| `results.json` | `8e3b4801e5267b8a38043dfebc3a9cbd4cb9e822dae69d2ea794502a2436655a` |
| `oracle_headroom.csv` | `5ce8c79f242ecad6fd045ff9810f4cb216b306f86dd72b9138538a8d709fe04f` |
| `headroom_vs_factors.svg` | `e8c1b79f4685d6b68ecc5727aca0cc82921bd65336062445065d494bb2533098` |
| `pilot_qasper.csv` | `76be0d07427afa5bafaff514f5ab9f6f57e64f2cc3538b94fa499547f7fc7c76` |
| `pilot_hotpotqa.csv` | `8d1e8d4a0b82eafd7508e7b6baec0835870906f4b41e642b6c3de3727b3a4364` |
| `audit_recomputed.json` | `197165e75db4fc0fd833ab5c57d891a2a33e1c4e3bfa61b7206e64b5c9581ff3` |
| `attribution.json` | `bd443bf4af95207dc53df85d2bd4d2f284027a5d05b36d99985b53a04c8d394d` |
| `protocol-effective.json` | `9f11ea7a9f2effd78abd6bab8dd95070755ab6821f082d5fcf7830a904f4b641` |
