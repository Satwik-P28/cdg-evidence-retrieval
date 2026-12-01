# R242 hosted CI audit

Original run 46514134146 (babc3f3) failed because Node 20 lacks zstdDecompressSync. Branch research/round-242-ci-repair commit c8c135d pins Node 22.23.5. New run 46557271656 / job 142335395562 completed with failure. Build, result verifier (20 files, 0 errors), table regeneration passed. Independent pipeline executed and returned:
{"histories":100,"ledger_entries":954,"prefix_comparisons":2308,"prefix_failures":0,"receipt_comparisons":1354,"receipt_failures":0,"ranking_comparisons":1354,"ranking_failures":0,"source_checks":954,"source_failures":0,"negative_controls":200,"negative_controls_detected":196}
VERDICT FAIL failures=4.

The earlier R242 local 200/200 result is not reproduced on this environment. Do not report CI as passing.

Code audit of reference_v2.mjs lines 308–330: flips bit 0 of byte 4 of the first compressed frame, then checks decompressed length and source digest. The likely explanation is a frame-header mutation that preserves decoded content; this is a hypothesis until the four exact frames and mutation outcomes are isolated. Source integrity and serialized-frame integrity are different contracts. A source digest alone cannot reject every change to a semantically equivalent encoding. Another problem: the altered-prefix negative control simply compares a manually edited string with its original, rather than calling the actual receipt/prefix verifier, so its success is not evidence of adversarial verifier robustness.

Required correction: retrieve failed cases, compare compressed digest, decoded digest and length independently; classify malformed, source-changing, source-preserving and ambiguous cases; test actual verifier on changed prefix and receipt, not string inequality. If stored-frame integrity is claimed, authenticate the compressed frame or its canonical representation separately. Preserve the original result and rerun unchanged controls alongside a versioned strengthened suite. No test thresholds changed in this audit. No source-integrity failure demonstrated by the aggregate output, but the claimed corruption rejection is not supported across environments.

Workflow: https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/46557271656
