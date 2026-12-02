# Candidate lineage (R294)

Genotype space: 4200 points over `container_choice`, `intersection`, `materialization`, `partition`, `primary_context`, `sharing`, `temporal_encoding`.

| source | best genotype hash | cost | storage | query units |
| --- | --- | --- | --- | --- |
| enumerate | `container_choice=gapvar|partition=fixed:16|intersection=naive|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3766.0 | 3290 | 476 |
| random | `container_choice=all|partition=fixed:16|intersection=two_pointer|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3766.0 | 3290 | 476 |

## Pareto archive (model costs)

| hash | storage | query units | partition | containers | sharing |
| --- | --- | --- | --- | --- | --- |
| `container_choice=gapvar|partition=fixed:16|intersection=naive|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=naive|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=naive|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=two_pointer|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=two_pointer|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=two_pointer|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=gallop|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=gallop|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=gallop|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=adaptive|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=adaptive|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=adaptive|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=skip|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=skip|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=fixed:16|intersection=skip|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | fixed:16 | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=naive|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=naive|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=naive|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=two_pointer|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=two_pointer|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=two_pointer|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=gallop|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=gallop|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=gallop|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=adaptive|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=adaptive|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=adaptive|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=skip|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=skip|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=dp:None|intersection=skip|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | dp:None | gapvar | none |
| `container_choice=gapvar|partition=approx:4|intersection=naive|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | approx:4 | gapvar | none |
| `container_choice=gapvar|partition=approx:4|intersection=naive|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | approx:4 | gapvar | none |
| `container_choice=gapvar|partition=approx:4|intersection=naive|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | approx:4 | gapvar | none |
| `container_choice=gapvar|partition=approx:4|intersection=two_pointer|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | approx:4 | gapvar | none |
| `container_choice=gapvar|partition=approx:4|intersection=two_pointer|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | approx:4 | gapvar | none |
| `container_choice=gapvar|partition=approx:4|intersection=two_pointer|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | approx:4 | gapvar | none |
| `container_choice=gapvar|partition=approx:4|intersection=gallop|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | approx:4 | gapvar | none |
| `container_choice=gapvar|partition=approx:4|intersection=gallop|temporal_encoding=bitmap|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | approx:4 | gapvar | none |
| `container_choice=gapvar|partition=approx:4|intersection=gallop|temporal_encoding=deltas|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | approx:4 | gapvar | none |
| `container_choice=gapvar|partition=approx:4|intersection=adaptive|temporal_encoding=runs|primary_context=flat|sharing=none|materialization=none` | 3290 | 476 | approx:4 | gapvar | none |

## Measured arms (Stage A)

- git/cont-adaptive: complete 6404354 B, index 3551980 B, mismatches 0/0
- git/cont-gapvar: complete 6636722 B, index 3784348 B, mismatches 0/0
- git/fts5-highlight: complete 13096470 B, index 10244096 B, mismatches 0/0
- git/fts5-native: complete 5518870 B, index 2666496 B, mismatches 0/0
- git/occ-slab-w32-plain-raw: complete 8528354 B, index 5675980 B, mismatches 0/0
- git/occ-slab-w32-plain-zstd: complete 5895986 B, index 3043612 B, mismatches 0/0
- git/occ-slab-w64-plain-raw: complete 10972336 B, index 8119962 B, mismatches 0/0
- git/occ-slab-w64-plain-zstd: complete 6249741 B, index 3397367 B, mismatches 0/0
- git/pos-adaptive: complete 6404346 B, index 3551972 B, mismatches 0/0
- git/pos-gapvar: complete 6636714 B, index 3784340 B, mismatches 0/0
- git/r173-blocked-best-zstd: complete 5535747 B, index 2683373 B, mismatches 0/0
- stdlib/cont-adaptive: complete 1265308 B, index 798353 B, mismatches 0/0
- stdlib/cont-gapvar: complete 1320175 B, index 853220 B, mismatches 0/0
- stdlib/fts5-highlight: complete 2502667 B, index 2035712 B, mismatches 0/0
- stdlib/fts5-native: complete 987147 B, index 520192 B, mismatches 0/0
- stdlib/occ-slab-w32-plain-raw: complete 1572763 B, index 1105808 B, mismatches 0/0
- stdlib/occ-slab-w32-plain-zstd: complete 1251194 B, index 784239 B, mismatches 0/0
- stdlib/occ-slab-w64-plain-raw: complete 1942520 B, index 1475565 B, mismatches 0/0
- stdlib/occ-slab-w64-plain-zstd: complete 1360807 B, index 893852 B, mismatches 0/0
- stdlib/pos-adaptive: complete 1265300 B, index 798345 B, mismatches 0/0
- stdlib/pos-gapvar: complete 1320167 B, index 853212 B, mismatches 0/0
- stdlib/r173-blocked-best-zstd: complete 1135261 B, index 668306 B, mismatches 0/0
