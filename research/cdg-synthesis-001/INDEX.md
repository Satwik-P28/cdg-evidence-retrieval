# CDG-SYNTHESIS-001 — index

Short index to the consolidation register. Read
[`REGISTER.md`](REGISTER.md); it holds every claim and its evidence.

## What this is

One consolidation round of the measured ground, for the owner's decision on the next
concrete gap. No new algorithm, no new experiment, no new measurement, no manuscript
text, no product code. Written 2026-12-14 against the merged records at `main`
`c02eef12ab8f907506e6d8387a5f334269ef7e4f` and the review branches named in the
register.

## What is inside

| Section | Items | What it answers |
| --- | ---: | --- |
| 1. Measured bottlenecks | 11 | What costs what, on which machine, at which scale, and who reproduced the timing |
| 2. Surviving mechanisms | 5 | What still stands, its exact guarantee, and what it costs to keep |
| 3. Negative results | 6 | FB-003 (bounded negative), SCALE-001's limits, the absent PRUNE-001, RQ-003, RQ-006, COLD-001's own negatives |
| 4. Prior-art boundaries | 6 | What a known method already gives, with references, and what the record says remains open |
| 5. Unresolved algorithmic gaps | 7 | Three untested, two killed, two unknown; each with the evidence that keeps it open |

Plus: an API-verified evidence table (E1–E22, blob sha and sha256 per file), six
recorded disagreements, and ten things that could not be verified.

## How to read the labels

**LOCAL** — checked in this workspace, not measured. **PUBLISHED** — named branch,
full commit sha, file read back through the API. **REVIEWED** — an independent review
of that exact sha; not acceptance. **ACCEPTED** — an acceptance record exists for that
exact revision and names its limits.

## Two facts to read first

1. **One timing, of all of them, was reproduced by a second person**: the cold-frame
   paired ratio of CDG-COLD-001, re-run on another machine at `0.06440 [0.05725,
   0.06990]`. Every other timing is single-run and single-machine.
2. **CDG-PRUNE-001 is not in this repository.** No path, commit or phrase match exists
   in any branch or in the `main` tree. That kill is therefore not consolidated, and
   the question it names is recorded as **unknown**, not as settled.

## Files

- `REGISTER.md` — the register.
- `INDEX.md` — this file.

No other file is added or changed by this assignment.
