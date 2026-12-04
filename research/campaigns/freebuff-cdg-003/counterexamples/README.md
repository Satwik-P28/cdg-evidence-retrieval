# Counterexamples retained by CDG-FB-003

`boundary-candidate/` contains witnesses produced while testing a proposed
compact-count shortcut that inferred copied windows from interval endpoints
instead of verifying the complete window. The shortcut undercounted repeated
tokens (for example phrase `a a a` reported 3 instead of 7) and made the count
path slower. It was rejected and removed; the witnesses are retained as
negative evidence and one minimized case is pinned as a regression test in
`tests/integrated/test_compact_shared.py`.

These files are data, not expected outputs: `expected` is the independent
oracle result at the time of the failure, `actual` is the rejected candidate.
