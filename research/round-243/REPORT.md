# R243: selective evidence-range projection

Status: exploratory pilot, not an adopted CDG representation. Parent R242 babc3f3. Publication branch untouched. Protocol 07c0bd0, implementation ba3385c, outcomes ffdd012. Results computed in a JS isolate using public GitHub file responses, not on a local clone.

| Corpus | Whole archive B | 256B archive B | overhead | whole median activation | 256B median | gain |
|---|---:|---:|---:|---:|---:|---:|
| CPython heapq | 40,844 | 41,308 | 1.14% | 63.699x | 6.029x | 10.56x |
| Flask quickstart | 67,824 | 68,828 | 1.48% | 126.291x | 2.555x | 49.43x |

Eight revisions per history, four layouts, 16 checks per revision/layout: 1,024 total and zero mismatches. Each record is serialized to a byte array and re-parsed; no disk I/O claim. Fixed 256, 1024, 4096 and whole layouts all retained. All three framed layouts meet the exploratory twofold/5% gate. Full-revision reads retain ~1x logical activation because raw copy spans reference a single anchor; this is not comparable to R242 codec ratios.

## Prior art and stronger control
- Arroyuelo et al., Universal Indexes for Highly Repetitive Document Collections, https://arxiv.org/abs/1604.08897: compressed differential inverted indexes and integrated text/index alternatives.
- Kreft and Navarro, On compressing and indexing repetitive sequences, https://www.sciencedirect.com/science/article/pii/S0304397512001259: LZ-End extraction and self-index.
- Bhattacherjee et al., Principles of Dataset Versioning: Exploring the Recreation/Storage Tradeoff, https://pmc.ncbi.nlm.nih.gov/articles/PMC5526644/: formal version placement tradeoffs.
- Robust relative compression of genomes with random access, https://doi.org/10.1093/BIOINFORMATICS/BTR505: random-access compressed reference and multi-reference tradeoffs.

Range extraction is not novel. Whole-anchor activation is intentionally a geometry control, not a competitive raw random-access baseline: a raw anchor permits direct byte-range reads, so its ideal activation is at most requested copy bytes plus patch bytes. The next experiment must compare genuinely compressed frames, seekable codecs, direct raw reads, and a relative-LZ baseline, with directory bytes, decompressor output and full-revision cost charged. For an excerpt of length l, at most k distinct frames of size B and a full patch record of p bytes, activation <= kB+p; this is a trivial bound, not a theoretical contribution. For small passages the patch scan is a potential bottleneck. A candidate next experiment is indexing patch output intervals and selecting frame granularity under a hard per-request decode budget.

## Limitations and protocol implementation choices
- No entropy codec; absolute sizes are not comparable to R242. No timings, physical I/O, cryptographic verification, end-to-end retrieval, or independent human validation.
- Metadata parsed and resident, no persistent random-access directory charged. Frame headers charged in retained bytes, not payload activation.
- Matches use an 8-byte seed, 16 positions and minimum accepted match length 12 (the last parameter was not specified in the protocol). Checkpoint every fourth revision starting with the first. No tuned parameter sweep beyond the specified frames.
- Public GitHub connector text was UTF-8 encoded; source identity is pinned by Git commit ID, but independent raw-byte acquisition and standalone Node execution have not been observed. Two convenience histories overlap the broader research domains; not a held-out evaluation. The upstream commit list may include unchanged file content.
- Source excerpts are evenly spaced, not retrieved evidence. No quality claim.

## Reproduction
From repository root with Node 20+ and network access:
```sh
node experiments/round-243/fetch_fixture.mjs research/round-243/raw/results.json > /tmp/r243-fixture.json
node experiments/round-243/pilot.mjs /tmp/r243-fixture.json > /tmp/r243-recomputed.json
```
The computed JSON array should match the results array in raw/results.json. Loader checks raw UTF-8 byte length for every pinned source. This reproduction path was authored but not independently executed in the current environment.

## Next gate
Implement independent zstd frame layouts and a seekable whole-reference alternative, actual patch position directory, and exact range proof or full source digest fallback. Use larger prospectively frozen histories and queries, paired full/excerpt timings and byte accounting. Do not admit a representation unless it improves at least one point on a strong matched Pareto frontier without weakening exactness.
