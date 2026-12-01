# R247: residue-quotient positional certificates (exploratory)

Source motivation: Anthropic formal-math/lattices README and docs/INDEX.md (Paper 1 canonical filtrations, duality, congruence lattices); Alpöge theta-lift/divisibility proof exposition; Masullo adelic theta/trace program (main cancellation gap open). No quantum algorithm implemented, no dependence on RH, and modular occupancy filtering is elementary rather than a new lattice theorem. Closest controls include compressed positional retrieval, biword filters, Bloom filters, and source-on-demand positional ranking. See https://www.sciencedirect.com/science/article/abs/pii/S0306437919305186 and https://pmc.ncbi.nlm.nih.gov/articles/PMC5445192/.

## Mechanism
For a term's position set S and modulus m, retain occupied residue classes. Expand to an upper set U={x in [0,N): x mod m belongs to S mod m for every selected m}. S subset U, so shifted intersection of U sets bounds exact phrase frequency above. Zero certifies absence. If every posting is exact, intersection is exact; otherwise positive results require exact source fallback (even if all moduli are coprime). E.g. {13,19} yields false possible start 0 for moduli 13 and 19. Multiple moduli do not imply exact CRT reconstruction of sets. Store exact one-byte offsets if term frequency <= bit budget in bytes, otherwise packed occupancy masks. Frequency and lexicon assumed available for all arms. No claims of cryptographic authentication, temporal ranking, or complete lossless index in isolation.

## Executed local pilot
Python 3.13.5, libzstd 1.5.7 level 3, 100 lexically first top-level stdlib .py files, regex [A-Za-z_][A-Za-z_0-9]*|\\d+, lowercase, disjoint complete 256-token blocks, 1269 blocks, 139145 term-document postings. Token corpus SHA256 9e133ca3c6f8690da581898e10744ea3358930b4f1e9703f0727548c3e5ef2d2. RNG seed 247: 600 unique actual contiguous phrases of lengths 2–4, plus 600 unique sampled within-document token tuples. Evaluate every cooccurring candidate; 60833, 7120 true positive, 53713 true negative, exact source-scan total phrase count 11010. Source-scan oracle independently agrees with set-intersection boolean oracle. Actual posting payload bytes serialized, parsed, zstd compressed and decompressed per document; all 10152 codec roundtrips passed. Across eight arms 486664 upper-bound/exact-count checks, zero violations. These queries are convenience synthetic development data; protocol not preregistered.

| Moduli | Raw positional B | zstd positional B | rejected | exact positive | source fallback | negative fallback |
|---|---:|---:|---:|---:|---:|---:|
| exact offsets |324864|337554|53713|7120|0|0|
|32|254264|265683|44361|1739|14733|9352|
|13+19|254264|265665|45069|1739|14025|8644|
|64|294682|306031|50244|3956|6633|3469|
|29+35|294682|306133|50831|3956|6046|2882|
|128|315221|326830|52948|5964|1921|765|
|61+67|315221|327110|53039|5964|1830|674|
|256 exact bitmap hybrid|322961|335347|53713|7120|0|0|

Preliminary delta-varint control was weaker for 256-token blocks, replaced in final table by one-byte exact offsets and exact 256-bit hybrid. Dual moduli modestly improve rejection at matched raw budget; no claim of global optimality. Final exact/hybrid control includes actual per-document zstd framing but not offsets/directory, source, frequency index, version metadata, proof bytes or SQLite pages. Queries were evaluated on parsed in-memory payloads, not actual random access. No timing, physical IO, historical rank replay, latency, or end-to-end storage claim. Actual zstd compressed frame size can exceed raw bytes for these short documents. This exploratory result was measured before the report was committed. 

## Next gate
Integrate in R173/R174 native frequency/position pipeline and R246 range projection. Compare exact gap/bitpacked/Elias-Fano postings, exact adaptive bitmap, frequency-only source fallback, strong biword and Bloom controls at measured complete archive size. Include phrase counts and historical rankings, source decode and fallback bytes, held-out query families, and paired repeat timings. Use corpus/chronology-separated training to select fixed or adaptive budgets; optimize full archive Pareto tradeoff. No final holdout reuse. Do not adopt if strong exact baselines dominate.
