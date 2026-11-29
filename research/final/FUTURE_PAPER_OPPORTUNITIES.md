# FUTURE_PAPER_OPPORTUNITIES (ranked)

| rank | direction | novelty | evidence now | work required |
|---|---|---|---|---|
| 1 | **Term-sliced document checkpoints**: one per-term offset directory inside each checkpoint plus one position stream, read by range; possibly with page-aligned chunks so a term slice is one page read | medium-high: nobody reports per-term activation for a shared versioned representation | R226/R227 localize the entire remaining gap to this decode | implement the format; rerun the R224 battery; target P95 ≤ 1.2× control with ≥15% complete-archive saving on two corpora |
| 2 | **Contract paper**: "bounded index reconstruction" as a first-class property, with activation measured per term query, plus admission tests | medium: contracts exist for source reconstruction in this programme; index-side contract is new here | R227 numbers + the negative that depth bounds do not bound work | formalize the contract family (depth, bytes, additive+proportional), prove what each buys, measure 3 formats |
| 3 | **Evidence receipts for positional answers** (extend R144/R153 from source to index): a receipt that names the checkpoint, map and exception blobs used | medium | receipts exist for source only | implement, then measure receipt size and verification cost |
| 4 | **Repetitive-collection positional indexes with real long histories** (CPython/BIPs/Wikipedia subset): the missing tier-4 validation for every storage claim in the programme | low-medium (data contribution) | none: no tier-4 corpus reachable here | acquire + license corpora, freeze, run the battery; this is prerequisite for any generalisation claim |
| 5 | **Compressed anchor directories with Elias-Fano / partitioned EF** for position lists | low (applying known codecs) | profile says codec is not the bottleneck | only worth doing after direction 1 |
| 6 | **Learned/adaptive selection over the formats** | low | R197–R205 showed no gain over an inferior space | not recommended |

## Explicitly not recommended

* More variants of shared-transform encodings (N43–N45).
* TF headers (N35), adaptive per-term switching (N34), signed n-gram phrase corrections (R213),
  selective coverage for phrases (N33).
* Any claim of a new compression primitive from relative positions: He & Suel 2012 is prior art.
