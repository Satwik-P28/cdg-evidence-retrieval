# R294/R302 reconciliation

Parents: R302 a21eb9ae1653571b45aeb398374744761411b8d8; R294 a232eb8a57b87aeac68cefc6ef151683bfae1398.

R302 is the base tree. All R294 added/renamed files and non-conflicting changes are imported by original Git blob identity. Renames are copied rather than deleting the original FTS5 paths because R302 code still uses them. The experiment ledger is unioned by id with R302 preferred for conflicting rows (R272-DISPATCH); original R294 registries and state are preserved verbatim under r294/. Hypotheses use R302 status for matching ids; prior versions remain available. No timings were rerun. This branch does not modify main or publication/acmse-2027. R294 and R302 comparisons must not be conflated; the former's negative repeated-query results remain valid for its workload. 
