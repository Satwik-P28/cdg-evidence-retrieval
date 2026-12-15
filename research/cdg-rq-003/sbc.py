"""Alignment-aware signed boundary cancellation (SBC).

Contract
--------
Given token sequences ``ref`` (old revision) and ``new`` (new revision), a
verified alignment between them, and a maximum phrase length ``L``, answer for
every phrase ``P`` with ``1 <= |P| <= L`` the exact signed difference

    C_new(P) - C_ref(P)

of overlapping occurrence counts.  Only the integer difference is returned.

Mechanism
---------
1. *Cancellation from the alignment*: a start whose full ``L``-window lies
   inside one equal region is cancelled against its aligned image in the other
   revision (the map is a window-preserving bijection, see
   ``correctness-proof.md`` Lemma 3).  Remaining starts are *affected*.
2. *Consolidation*: the affected starts are the complement of the region
   interiors, so they form at most ``p`` maximal intervals.  Each interval is
   materialised once as one token slice ``X`` plus a signed copy of its tail
   ``Y = X[valid:]``.  Validity of the offset range is therefore carried by a
   subtraction, not by per-context markers.
3. *Cancellation before evaluation*: equal ``(tokens, valid)`` blocks with
   opposite signs are combined and zero-weight blocks are dropped.
4. *Sharing across phrase lengths*: all blocks are concatenated with a
   separator outside the token alphabet and one weighted suffix automaton is
   built.  ``mass(q)`` is the sum of position weights over ``endpos(q)``, so a
   phrase query is one walk of length ``|P|``.

Nothing is pruned on aggregates: a zero aggregate never removes longer-phrase
contributions, so exactness does not depend on the query distribution.
"""

from __future__ import annotations

from dataclasses import dataclass

SEP = -1  # separator symbol; every token id must be >= 0


# --------------------------------------------------------------------- varint


def put_uvarint(out: bytearray, value: int) -> None:
    if value < 0:
        raise ValueError("uvarint needs a non-negative value")
    while value >= 0x80:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)


def put_svarint(out: bytearray, value: int) -> None:
    put_uvarint(out, value << 1 if value >= 0 else ((-value) << 1) - 1)


def read_uvarint(data: bytes, offset: int) -> tuple[int, int]:
    shift = 0
    value = 0
    while True:
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, offset
        shift += 7


def read_svarint(data: bytes, offset: int) -> tuple[int, int]:
    raw, offset = read_uvarint(data, offset)
    return (raw >> 1 if raw & 1 == 0 else -((raw + 1) >> 1)), offset


# ------------------------------------------------------------------ alignment


@dataclass(frozen=True, slots=True)
class Region:
    """A token-identical run: ``ref[ref_start:ref_end] == new[rev_start:...]``."""

    ref_start: int
    ref_end: int
    rev_start: int

    @property
    def length(self) -> int:
        return self.ref_end - self.ref_start

    @property
    def rev_end(self) -> int:
        return self.rev_start + self.length


def verify_alignment(ref, new, regions) -> tuple[Region, ...]:
    """Check a supplied alignment.  Raises ``ValueError`` on any violation.

    Maximality is *not* required: a smaller equal region is still a sound
    cancellation witness, it only cancels fewer starts.
    """
    out: list[Region] = []
    previous_ref_end = 0
    previous_rev_end = 0
    for raw in regions:
        region = raw if isinstance(raw, Region) else Region(*raw)
        if region.length <= 0:
            raise ValueError("empty alignment region")
        if region.ref_start < previous_ref_end or region.rev_start < previous_rev_end:
            raise ValueError("alignment regions overlap or are unsorted")
        if region.ref_end > len(ref) or region.rev_end > len(new):
            raise ValueError("alignment region outside a sequence")
        if tuple(ref[region.ref_start : region.ref_end]) != tuple(
            new[region.rev_start : region.rev_end]
        ):
            raise ValueError("alignment region is not token-identical")
        out.append(region)
        previous_ref_end = region.ref_end
        previous_rev_end = region.rev_end
    return tuple(out)


def alignment_difflib(ref, new) -> tuple[Region, ...]:
    """Divergence-free alignment from ``difflib`` longest matching blocks.

    Used for real text where no edit script is available.  Every returned
    region is re-checked by :func:`verify_alignment` before use.
    """
    import difflib

    matcher = difflib.SequenceMatcher(a=list(ref), b=list(new), autojunk=False)
    regions = tuple(
        Region(block.a, block.a + block.size, block.b)
        for block in matcher.get_matching_blocks()
        if block.size > 0
    )
    return verify_alignment(ref, new, regions)


# ------------------------------------------------------------------ intervals


def affected_intervals(length: int, ranges, L: int) -> list[tuple[int, int]]:
    """Maximal intervals of starts whose full ``L``-window is not cancellable.

    ``ranges`` are the equal regions in one sequence's own coordinates, as
    ``(start, end)`` pairs, sorted and disjoint.  Cancellable starts of a
    region are ``[start, end - L]``; the return value is the complement inside
    ``[0, length)``, merged into maximal intervals.
    """
    if L <= 0:
        raise ValueError("L must be positive")
    if length <= 0:
        return []
    out: list[tuple[int, int]] = []
    cursor = 0
    for start, end in ranges:
        high = end - L  # last cancellable start of this region
        if high < start:
            continue
        if start > cursor:
            out.append((cursor, start))
        if high + 1 > cursor:
            cursor = high + 1
    if cursor < length:
        out.append((cursor, length))
    return out


def iter_affected_starts(length: int, ranges, L: int):
    """Enumerate the affected starts one by one (used by the baseline arms)."""
    for start, end in affected_intervals(length, ranges, L):
        yield from range(start, end)


def region_ranges(regions, *, new_side: bool) -> list[tuple[int, int]]:
    if new_side:
        return [(region.rev_start, region.rev_end) for region in regions]
    return [(region.ref_start, region.ref_end) for region in regions]


# --------------------------------------------------------- suffix automaton


class SuffixAutomaton:
    """Suffix automaton with a signed weight per text position.

    ``mass[q]`` is the sum of position weights over ``endpos(q)``, so the
    answer for a phrase is the mass of the state reached by reading it.
    """

    __slots__ = ("next", "link", "length", "mass")

    def __init__(self, symbols, weights) -> None:
        self.next: list[dict[int, int]] = [{}]
        self.link: list[int] = [-1]
        self.length: list[int] = [0]
        self.mass: list[int] = [0]
        nxt, link, length, mass = self.next, self.link, self.length, self.mass
        last = 0
        for symbol, weight in zip(symbols, weights):
            cur = len(nxt)
            nxt.append({})
            length.append(length[last] + 1)
            link.append(0)
            mass.append(weight)
            p = last
            while p != -1:
                edges = nxt[p]
                if symbol in edges:
                    break
                edges[symbol] = cur
                p = link[p]
            if p == -1:
                link[cur] = 0
            else:
                q = nxt[p][symbol]
                if length[p] + 1 == length[q]:
                    link[cur] = q
                else:
                    clone = len(nxt)
                    nxt.append(dict(nxt[q]))
                    length.append(length[p] + 1)
                    link.append(link[q])
                    mass.append(0)
                    while p != -1 and nxt[p].get(symbol) == q:
                        nxt[p][symbol] = clone
                        p = link[p]
                    link[q] = clone
                    link[cur] = clone
            last = cur
        # Weighted propagation over the suffix-link tree, decreasing length.
        # Counting sort by length keeps this linear and avoids a key-function
        # sort over every state, which dominated construction time in profile.
        size = len(nxt)
        if size > 1:
            buckets = [0] * (max(length) + 1)
            for v in range(1, size):
                buckets[length[v]] += 1
            running = 0
            for index in range(len(buckets)):
                count = buckets[index]
                buckets[index] = running
                running += count
            order = [0] * (size - 1)
            for v in range(1, size):
                bucket = length[v]
                order[buckets[bucket]] = v
                buckets[bucket] += 1
            for index in range(size - 2, -1, -1):
                v = order[index]
                mass[link[v]] += mass[v]

    def query(self, phrase) -> int:
        node = 0
        nxt = self.next
        for symbol in phrase:
            node = nxt[node].get(symbol, -1)
            if node < 0:
                return 0
        return self.mass[node]


# ------------------------------------------------------------------- the SBC


class SBC:
    """Compact signed correction structure for one verified revision pair."""

    #: format tag for the serialized representation
    MAGIC = b"SBC1"

    def __init__(self, ref, new, regions, L: int) -> None:
        if L <= 0:
            raise ValueError("L must be positive")
        self.L = L
        self.ref_length = len(ref)
        self.new_length = len(new)
        # Correction B2: this re-verification runs inside F's timed build, and no
        # other arm repeats it (the harness verified the same regions already).
        # It compares every aligned token, Theta(sum of region lengths), and
        # those comparisons are NOT counted in ``materialized_tokens`` below.
        self.regions = verify_alignment(ref, new, regions)

        affected = 0
        intervals = 0
        raw_blocks: list[tuple[tuple[int, ...], int, int]] = []
        for sequence, sign, new_side in ((ref, -1, False), (new, +1, True)):
            length = len(sequence)
            for start, stop in affected_intervals(
                length, region_ranges(self.regions, new_side=new_side), L
            ):
                valid = stop - start
                ell = min(stop + L - 1, length) - start
                raw_blocks.append((tuple(sequence[start : start + ell]), valid, sign))
                affected += valid
                intervals += 1

        # Cancellation before query evaluation: only exact (tokens, valid)
        # equality is combined, because a block's contribution depends on
        # nothing else.
        table: dict[tuple[tuple[int, ...], int], int] = {}
        for tokens, valid, sign in raw_blocks:
            key = (tokens, valid)
            table[key] = table.get(key, 0) + sign
        blocks = [(tokens, valid, weight) for (tokens, valid), weight in table.items() if weight]
        blocks.sort(key=lambda item: (item[0], item[1], item[2]))

        self.blocks = len(blocks)
        self.affected_starts = affected
        retained = sum(abs(weight) * valid for _, valid, weight in blocks)
        self.cancelled_starts = affected - retained
        self.cancellation_rate = (
            self.cancelled_starts / affected if affected else 0.0
        )
        self.raw_blocks = len(raw_blocks)
        self.affected_intervals = intervals

        symbols: list[int] = []
        weights: list[int] = []
        materialized = 0
        stored = 0
        tail_symbols = 0
        # Correction B5: ``materialized`` counts only the symbols of the
        # *surviving* correction blocks and their signed tails, after
        # cancellation.  It does not count the raw per-interval slice copies at
        # ``raw_blocks.append`` above, nor the tuple hashing and sorting of the
        # cancellation table, nor the alignment verification, nor the automaton
        # construction.  It is a representation-size counter, not a total-work
        # counter, and it is not comparable with arm E2's compared-and-copied
        # counter or with arms D/E's per-context A*L copies.
        for tokens, valid, weight in blocks:
            symbols.extend(tokens)
            weights.extend([weight] * len(tokens))
            materialized += len(tokens)
            stored += len(tokens)
            symbols.append(SEP)
            weights.append(0)
            tail = tokens[valid:]
            if tail:
                symbols.extend(tail)
                weights.extend([-weight] * len(tail))
                materialized += len(tail)
                stored += len(tail)
                tail_symbols += len(tail)
                symbols.append(SEP)
                weights.append(0)
        self.materialized_tokens = materialized
        self.stored_symbols = stored
        self.tail_symbols = tail_symbols
        self.correction_symbols = len(symbols)
        # Correction B2: the automaton build and the serialization both run
        # inside this timed constructor, so F's recorded construction time
        # includes its serialization.  Arms C, D, E and E2 encode lazily in
        # ``stats()``, outside their timed build, so the construction comparison
        # is not matched.
        self.automaton = SuffixAutomaton(symbols, weights)
        self.serialized_bytes = len(self.encode())

    # ------------------------------------------------------------- queries

    def query(self, phrase) -> int:
        """Exact ``C_new(P) - C_ref(P)`` for ``1 <= |P| <= L``."""
        if not phrase:
            raise ValueError("an empty phrase has no defined occurrence count")
        if len(phrase) > self.L:
            raise ValueError("phrase longer than the contracted maximum L")
        return self.automaton.query(phrase)

    # -------------------------------------------------------- serialization

    def encode(self) -> bytes:
        """Encoding of the automaton: states, signed masses, transitions.

        Correction B3: this is not self-contained.  No arm stores the pair's
        token vocabulary, so the integer token ids and the phrase ids can only
        be interpreted with the same vocabulary map that the harness built for
        the pair.  The automaton stores no copy of the correction text and no
        per-context offset, which is the narrower claim that does hold.
        """
        automaton = self.automaton
        out = bytearray(self.MAGIC)
        put_uvarint(out, self.L)
        put_uvarint(out, len(automaton.next))
        for state in range(len(automaton.next)):
            put_svarint(out, automaton.mass[state])
            transitions = automaton.next[state]
            put_uvarint(out, len(transitions))
            for symbol in sorted(transitions):
                put_svarint(out, symbol)
                put_uvarint(out, transitions[symbol])
        return bytes(out)

    @classmethod
    def from_bytes(cls, blob: bytes) -> "SBCView":
        if not blob.startswith(cls.MAGIC):
            raise ValueError("SBC magic mismatch")
        offset = len(cls.MAGIC)
        L, offset = read_uvarint(blob, offset)
        count, offset = read_uvarint(blob, offset)
        nxt: list[dict[int, int]] = []
        mass: list[int] = []
        for _ in range(count):
            value, offset = read_svarint(blob, offset)
            mass.append(value)
            degree, offset = read_uvarint(blob, offset)
            transitions: dict[int, int] = {}
            for _ in range(degree):
                symbol, offset = read_svarint(blob, offset)
                target, offset = read_uvarint(blob, offset)
                transitions[symbol] = target
            nxt.append(transitions)
        if offset != len(blob):
            raise ValueError("SBC trailing bytes")
        return SBCView(L, nxt, mass)


class SBCView:
    """Decoded SBC representation that can answer queries but not be edited."""

    def __init__(self, L: int, nxt, mass) -> None:
        self.L = L
        self.next = nxt
        self.mass = mass

    def query(self, phrase) -> int:
        if not phrase:
            raise ValueError("an empty phrase has no defined occurrence count")
        if len(phrase) > self.L:
            raise ValueError("phrase longer than the contracted maximum L")
        node = 0
        for symbol in phrase:
            node = self.next[node].get(symbol, -1)
            if node < 0:
                return 0
        return self.mass[node]


def build(ref, new, regions, L: int) -> SBC:
    return SBC(ref, new, regions, L)
