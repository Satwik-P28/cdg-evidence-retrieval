# Pre-correction artifacts (reviewed head `ad0effd`)

These are the exact artifacts the external reviewer examined in PR #149, copied byte-for-byte out of commit `ad0effdc93a77b6ee9b790c2d6bf91f488894e2c` **before** any correction was applied. They are preserved so the pre-correction experiment stays inspectable and is never silently overwritten.

| File | SHA-256 |
| --- | --- |
| `protocol.json` | `8ab08ef0317587f985ac2591abf954ad01fc5e7668adb56b7abbcce9b4ae9d2b` |
| `oracle_headroom.csv` | `6dc88b43520c22292b372a14cac13239e6936255d13a97e8e34a72f35aaac027` |
| `headroom_vs_factors.svg` | `dbff1272057b68a3ce01eecc4944b1e671c4aa45ce66858e0667c36907932591` |
| `results.json` | `d140f095f465861621bba68c51356b9c713c61bd9bb9efc91f76d8a546b05eaf` |
| `pilot_qasper.csv` | `ef07b7845f0e8ef9a4d4d31eb0bdfb167dcecded482c5c5b1a428a6030bdfe5e` |
| `pilot_hotpotqa.csv` | `3c35b56bf4fc4302a95663301ff8d4ac8a8b78f82b6aeef0a0df2e53c94c4b7f` |
| `audit_recomputed.json` | `f38c8c1512f81cd266eb4916ae54e447c0cb26c66761aa1808c628cd6d36073b` |

Machine-readable copy: [`SHA256SUMS.txt`](SHA256SUMS.txt).

`protocol.json` is byte-identical to the current one: the frozen protocol was never edited, before or during the correction. The corrected run reuses the same seeds, weights, workload definitions and falsification threshold; only the defects listed in the review (B1-B4) were repaired, plus reporting and audit changes (B5-B8).

**Headline comparison (same seeds, same weights):**

| Quantity | Pre-correction | Corrected |
| --- | ---: | ---: |
| Synthetic mean H | 4.25% | **12.44%** |
| Synthetic median H | 0.00% | **10.80%** |
| Positive instances | 457/1,000 | **860/1,000** |
| `uniform` | 16.21% | 28.48% |
| `clustered` | 2.55% | 9.80% |
| `mixed` | 1.76% | 10.62% |
| `redundant` | 0.41% | 10.92% |
| `paper_like` | 0.32% | 2.37% |
| QASPER mean H | 14.21% | 16.01% |
| HotpotQA mean H | 0.00% | 0.0062% |
| Co-access layouts selected (synthetic) | 2/1,000 | 5/1,000 |
| Incremental co-access, mean | (not reported) | 0.0042 pp |

The corrected run is **more** favourable to layout optimization overall and still shows that the co-access mechanism contributes essentially nothing on top of conventional frame granularity. Both facts are reported; the gate was not adjusted.
