# R237 — resource-certified index access

The brief's framing is right and worth restating precisely: a dependency **depth** bound is
not a **work** bound. R224's arm P has depth 2 and replay length 1, and it activated a
median 169 kB of compressed data to answer one term. R235's `SL16` has the same depth and
replay and activates a median 10.5 kB. Depth alone says nothing about either.

This round (a) defines the contracts, (b) measures the storage cost of enforcing each on the
two corpora, (c) gives the admission rule that the measurements imply, and (d) states what
was **not** implemented.

## 1. Definitions

For one requested representation `r` (here: one term's exact position list at one revision),
under a fixed cache configuration:

| symbol | meaning | how it is measured |
|---|---|---|
| `D(r)` | dependency depth: objects that must be decoded in order | counted by the reader (`dependency_depth`) |
| `R(r)` | replay length: transforms applied in sequence | counted (`max_replay`) |
| `A(r)` | compressed bytes **activated** for `r` | sum of frame sizes read for `r` (`_call_bytes`) |
| `B(r)` | logical bytes decoded: positions materialised, 8 B each | counted (`max_decoded_bytes_per_term`) |
| `S(r)` | lookup-directory bytes touched | frame directory rows read; zero for `SL` (arithmetic block id) |
| `L(r)` | returned positions | `o` in R236 |
| `N_q` | requested lists in a query | number of (phrase term) requests |

Two contracts, deliberately separate:

* **Activation contract** — bytes moved out of the archive:
  `A(r) ≤ F_act + α_act · L(r)`.
* **Decoding contract** — logical bytes materialised:
  `B(r) ≤ F_dec + α_dec · L(r)`.

An additive term is required: absent terms and one-position lists have `L(r) = 0` or
`L(r) = 1`, so a purely proportional contract would be either vacuous or unsatisfiable. No
ratio is ever reported with a zero denominator: where `L(r) = 0` the report gives the
absolute bound `F`, not a ratio.

Whole-query bound (derived, not asserted as constant):

    A(query) ≤ Σ_{r in query} (F_act(r) + α_act · L(r))

which is why the sprint never claims constant-time retrieval for arbitrary queries: the sum
grows with the number of requested lists, which is the honest shape.

## 2. Measured contract/storage trade-off (AP)

Same archive content, four activation contracts, measured per-term activation at zero cache
over 120 active keys and 60 terms (`experiments/round-235/out-ap/activation-per-term.json`):

| layout | `F_act` median | `F_act` P95 | `F_act` max | index B | complete B | vs control |
|---|---|---|---|---|---|---|
| `PB` | 169,264 | 175,975 | 177,571 | 1,019,904 | 2,142,208 | −20.15% |
| `SL64` | 30,499 | 37,211 | 38,807 | 1,024,000 | 2,146,304 | −20.00% |
| `SL16` | 10,488 | 20,392 | 22,222 | 1,048,576 | 2,170,880 | −19.08% |
| `SL1` | 897 | 9,656 | 12,829 | 1,269,760 | 2,392,064 | −10.84% |

Reading the table as a contract frontier: tightening the activation bound from 169 kB to
1 kB costs 24.5% more index bytes; from 169 kB to 10.5 kB costs 2.8%. The marginal price of
the last factor of 12 in the bound is much lower than the first. `α_act` (bytes per
returned position) is not separable from `F_act` on these corpora because the frame is
dominated by the term's own lists; the exception component supplies a clean proportional
term, measured at mean 45.9 B per term blob (median 24 B) over 8,338 term blobs.

Depth and replay contracts are free in these layouts: `D = 2`, `R ≤ 1` at checkpoint stride
8. The depth-bounded alternative from R224 (`P2`, `D ≤ K−1 = 8`, `R = seq−base`) pays 917,504 B
and 12,064 µs P95 — i.e. the depth bound is *cheaper* in storage and *worse* in latency,
which is exactly why depth cannot stand in for work.

Logical decoding (`B(r)`): one anchor list per (doc, revision) plus at most one exception
list, measured as `max_decoded_bytes_per_term`; for `SL16` the median is 8·`o` with `o` from
the R235 family table, against `PB`'s 8·(all positions of the document). This is the
quantity that R219's accounting never charged and that made the shared-transform arm look
competitive when it was not.

## 3. Admission rule implied by the measurements (specified, not implemented)

Given an activation budget `A_max` per term and a measured mean frame size per term list
`f` in a block of size `k`:

* `k = 1`: `f = 35.6 B`/list, frame overhead dominates (370,775 B of frames over
  299,243 B of payload).
* `k = 16`: `f = 276.7 B`/frame, 805 frames, 222,774 B.
* `k = 64`: `f = 956.5 B`/frame, 206 frames, 197,029 B.

So the admissible block size under a per-term activation budget is `k ≤ A_max / f(k)`, with
`f` increasing in `k` (because a block holds `k` terms' lists): solve by sweep, exactly as
measured here. That is the *construction-time* half of the admission algorithm the brief
asks for. The remaining half — compute each dependency's serialized cost, compute its
reconstruction dependency set, reject if the contract would be violated, fall back to an
independently accessible representation — is **specified and not implemented**: the sprint
had one hour of experimentation and chose to spend it on the layout sweep, which is the
input to that admission algorithm. Nothing in this report depends on the admission
algorithm existing.

## 4. Does jointly certifying source and index access buy something new?

Honest answer after this sprint: **not demonstrated**. The per-term contracts are a
formulation, and the measurement shows the storage price of tightening them; but the sprint
did not show that certifying source *and* index access together produces a capability that
a versioned index with a per-query decode-cost budget does not already have. The closest
prior art (He–Suel's partitioning under time-range constraints; PISA's block codecs) already
exposes block-level decode cost to the query planner.

What can be defended is narrower and is stated as such in the originality audit: a
*per-term* activation/decoding contract with an additive term and a measured storage
frontier for enforcing it, on an archive where the same contract holds for source
reconstruction. That is a systems formulation with evidence, not a new capability.

## 5. Verdict

* Contract formulation: complete and precise (§1).
* Storage cost of enforcing activation bounds: measured at four points on AP (§2).
* Admission algorithm: specified, not implemented; the measured `k → f(k)` curve is its
  construction-time input.
* Joint source+index certification: not demonstrated, and not claimed.
