"""Shared-reference temporal structure with exact boundary correction.

Motivation
----------
A revision is usually close to a reference revision.  Instead of storing a full
positional posting list per revision, this structure stores

* an exact alignment (maximal equal token runs) between reference and revision,
* the token ids of the positions that are *not* covered by an equal run,

and answers phrase counts by combining two exact parts.

Correctness decomposition
-------------------------
Let ``m`` be the phrase length and let equal runs map reference ``[a, b)`` to
revision ``[a + d, b + d)``.

1. **Copied-region contribution.**  A reference phrase start ``p`` contributes
   iff ``a <= p`` and ``p + m <= b``, i.e. ``p in [a, b - m]``.  Summing over
   runs gives the endpoint row

       +1 at ``b - m + 1``   (counts ``p < b - m + 1``)
       -1 at ``a``

   and the row is evaluated by a typed kernel from :mod:`cdg.kernels`.
2. **Boundary, modified-region and child-only contribution.**  Every revision
   start that is *not* fully inside one equal run is enumerated explicitly:
   for an equal run, starts in ``[max(a', b' - m + 1), b')`` whose window pokes
   past the run end; for each non-equal gap, every start inside it.  Each
   candidate window is reconstructed token by token (reference token for copied
   positions, stored local token otherwise) and compared exactly.

The two sets are disjoint and cover every start, so the sum is exact.  This is
the check the campaign asked for *before* integrating the prepared endpoint
kernel: copied contributions are only valid together with explicit
boundary-crossing, modified-region and child-only handling.

Complexity
----------
Let ``R`` be the number of equal runs, ``L`` the number of local tokens and
``m`` the phrase length.  Candidate starts are ``O(L + R*m)`` and each costs
``O(m)``, so a query is ``O((L + R*m) * m)`` plus the kernel cost over the
reference occurrences.  Storage is ``O(L + R)`` instead of ``O(tokens)``.
Worst case (no equal runs) it degenerates to a linear scan, which is exact but
as expensive as brute force; the engine only claims a benefit when the history
is redundant, and benchmarks report the crossover.
"""

from __future__ import annotations

import difflib
import hashlib
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

from .errors import CorruptionError, InvalidQuery, SchemaError
from .kernels import EndpointRow, Prepared, get_kernel
from .postings import FORMAT_VERSION, put_uvarint, read_uvarint

SHARED_MAGIC = b"CDGSH1\n"
DIGEST_BYTES = 32


class _Window(Sequence[int]):
    """Read-only view of a sorted occurrence list slice without copying.

    ``bisect`` needs random access; a real slice would copy every restricted
    occurrence, so a two-integer view keeps the restriction O(R log O) in space
    and lets the typed kernel evaluate only the copied windows.
    """

    __slots__ = ("_values", "_start", "_stop")

    def __init__(self, values: Sequence[int], start: int, stop: int):
        self._values = values
        self._start = start
        self._stop = stop

    def __len__(self) -> int:
        return self._stop - self._start

    def __getitem__(self, index):
        if isinstance(index, slice):
            return tuple(self._values[self._start + i] for i in range(*index.indices(len(self))))
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError("window index out of range")
        return self._values[self._start + index]


@dataclass(frozen=True, slots=True)
class EqualRegion:
    """A maximal run copied verbatim: reference ``[ref_start, ref_end)``."""

    ref_start: int
    ref_end: int
    rev_start: int

    @property
    def length(self) -> int:
        return self.ref_end - self.ref_start

    @property
    def rev_end(self) -> int:
        return self.rev_start + self.length


@dataclass(frozen=True, slots=True)
class Alignment:
    """Exact alignment as non-overlapping equal runs in increasing order."""

    regions: tuple[EqualRegion, ...]
    _rev_starts: tuple[int, ...] = field(init=False, repr=False, compare=False, default=())
    _ref_starts: tuple[int, ...] = field(init=False, repr=False, compare=False, default=())

    def __post_init__(self) -> None:
        previous_ref_end = 0
        previous_rev_end = 0
        for region in self.regions:
            if region.length <= 0:
                raise ValueError("empty alignment region")
            if region.ref_start < previous_ref_end or region.rev_start < previous_rev_end:
                raise ValueError("alignment regions overlap or are unsorted")
            previous_ref_end = region.ref_end
            previous_rev_end = region.rev_end
        # Cached starts: rev_to_ref/token_id_at are called once per candidate
        # token, so rebuilding these tuples per lookup made shared counting
        # needlessly quadratic in the number of regions.
        object.__setattr__(self, "_rev_starts", tuple(region.rev_start for region in self.regions))
        object.__setattr__(self, "_ref_starts", tuple(region.ref_start for region in self.regions))

    @classmethod
    def from_tokens(cls, reference: Sequence[object], revision: Sequence[object]) -> "Alignment":
        """Align with the standard-library matcher; heuristics are disabled."""
        matcher = difflib.SequenceMatcher(a=reference, b=revision, autojunk=False)
        regions = tuple(
            EqualRegion(block.a, block.a + block.size, block.b)
            for block in matcher.get_matching_blocks()
            if block.size > 0
        )
        return cls(regions)

    def endpoints_for(self, phrase_length: int) -> EndpointRow:
        """Endpoint row for the union of copied windows of length ``m``."""
        if phrase_length <= 0:
            raise InvalidQuery("phrase length must be positive")
        pairs: list[tuple[int, int]] = []
        for region in self.regions:
            if region.length >= phrase_length:
                pairs.append((region.ref_start, -1))
                pairs.append((region.ref_end - phrase_length + 1, 1))
        return EndpointRow.from_pairs(pairs)

    def local_regions(self, revision_length: int) -> tuple[tuple[int, int], ...]:
        """Complement of the equal runs in revision coordinates."""
        gaps: list[tuple[int, int]] = []
        cursor = 0
        for region in self.regions:
            if region.rev_start > cursor:
                gaps.append((cursor, region.rev_start))
            cursor = region.rev_end
        if cursor < revision_length:
            gaps.append((cursor, revision_length))
        return tuple(gaps)

    def rev_to_ref(self, position: int) -> int | None:
        index = bisect_right(self._rev_starts, position) - 1
        if index >= 0:
            region = self.regions[index]
            if position < region.rev_end:
                return region.ref_start + (position - region.rev_start)
        return None

    def ref_to_rev(self, position: int) -> int | None:
        index = bisect_right(self._ref_starts, position) - 1
        if index >= 0:
            region = self.regions[index]
            if position < region.ref_end:
                return region.rev_start + (position - region.ref_start)
        return None


@dataclass(frozen=True, slots=True)
class SharedIndex:
    """Persistable shared-reference index for one revision."""

    rev_len: int
    alignment: Alignment
    local_positions: tuple[int, ...]
    local_token_ids: tuple[int, ...]

    def __post_init__(self) -> None:
        if self.rev_len < 0:
            raise ValueError("negative revision length")
        if len(self.local_positions) != len(self.local_token_ids):
            raise ValueError("local position/token arrays differ in length")
        previous = -1
        for position in self.local_positions:
            if position <= previous:
                raise ValueError("local positions must be strictly increasing")
            if position >= self.rev_len:
                raise ValueError("local position out of range")
            previous = position
        for token_id in self.local_token_ids:
            if token_id < 0:
                raise ValueError("negative token id")
        # Local positions must be exactly the complement of the equal runs.
        expected = []
        cursor = 0
        for region in self.alignment.regions:
            if region.rev_end > self.rev_len or region.ref_end < region.ref_start:
                raise ValueError("alignment region outside the revision")
            expected.extend(range(cursor, region.rev_start))
            cursor = region.rev_end
        expected.extend(range(cursor, self.rev_len))
        if tuple(expected) != self.local_positions:
            raise ValueError("local positions are not the alignment complement")

    @classmethod
    def build(cls, reference_token_ids: Sequence[int], revision_token_ids: Sequence[int]) -> "SharedIndex":
        alignment = Alignment.from_tokens(reference_token_ids, revision_token_ids)
        covered = bytearray(len(revision_token_ids))
        for region in alignment.regions:
            covered[region.rev_start : region.rev_end] = b"\x01" * region.length
        positions = tuple(index for index, flag in enumerate(covered) if not flag)
        ids = tuple(revision_token_ids[index] for index in positions)
        index = cls(len(revision_token_ids), alignment, positions, ids)
        # Construct-time self check: every copied position must really match the
        # reference token it is mapped to.  A mismatch here is a builder bug and
        # must never reach persistence.
        for region in alignment.regions:
            for offset in range(region.length):
                if reference_token_ids[region.ref_start + offset] != revision_token_ids[region.rev_start + offset]:
                    raise AssertionError("alignment region is not token-identical")
        return index

    # ------------------------------------------------------------- query

    def candidate_starts(self, phrase_length: int) -> tuple[int, ...]:
        """Starts whose window is *not* fully inside one equal run."""
        if phrase_length <= 0:
            raise InvalidQuery("phrase length must be positive")
        last_valid = self.rev_len - phrase_length
        if last_valid < 0:
            return ()
        found: set[int] = set()
        for region in self.alignment.regions:
            low = max(region.rev_start, region.rev_end - phrase_length + 1)
            high = min(region.rev_end - 1, last_valid)
            if high >= low:
                found.update(range(low, high + 1))
        for start, end in self.alignment.local_regions(self.rev_len):
            high = min(end - 1, last_valid)
            if high >= start:
                found.update(range(start, high + 1))
        return tuple(sorted(found))

    def token_id_at(self, position: int, reference_token_ids: Sequence[int]) -> int:
        reference_position = self.alignment.rev_to_ref(position)
        if reference_position is not None:
            return reference_token_ids[reference_position]
        index = bisect_left(self.local_positions, position)
        if index >= len(self.local_positions) or self.local_positions[index] != position:
            raise CorruptionError(f"position {position} is covered by neither part")
        return self.local_token_ids[index]

    def local_postings(self) -> dict[int, tuple[int, ...]]:
        """Token-id -> local positions, excluding every copied equal region."""
        postings: dict[int, list[int]] = {}
        for position, token_id in zip(self.local_positions, self.local_token_ids):
            postings.setdefault(token_id, []).append(position)
        return {token_id: tuple(values) for token_id, values in postings.items()}

    def fully_copied(self, start: int, phrase_length: int) -> bool:
        index = bisect_right(self.alignment._rev_starts, start) - 1
        if index < 0:
            return False
        region = self.alignment.regions[index]
        return start >= region.rev_start and start + phrase_length <= region.rev_end

    def _copied_boundary_starts(
        self, anchor_occurrences: Sequence[int], anchor_offset: int, m: int,
        *, method: str = "adaptive",
    ) -> Iterable[int]:
        """Exact copied-anchor starts crossing at least one equal-region boundary.

        Given reference region [a,b) mapped to revision v, valid anchors p
        satisfy a <= p < b and 0 <= v+p-a-k <= rev_len-m.  Remove the
        interior interval [a+k,b-m+k+1), leaving at most two disjoint
        intervals.  Short regions may have no interior; clip and merge.
        Both arms require sorted anchor postings and monotone disjoint runs.
        """
        regions = self.alignment.regions
        k = anchor_offset
        last = self.rev_len - m
        if last < 0 or not regions or not anchor_occurrences:
            return
        if method == "adaptive":
            method = "seek" if len(anchor_occurrences) >= 16 * len(regions) else "scan"
        if method == "seek":
            for region in regions:
                a,b,v = region.ref_start,region.ref_end,region.rev_start
                lo = max(a,a+k-v)
                hi = min(b,a+k+last-v+1)
                if lo >= hi:
                    continue
                left_end = min(hi,a+k)
                right_start = max(lo,b-m+k+1,left_end)
                for l,h in ((lo,left_end),(right_start,hi)):
                    if l < h:
                        first = bisect_left(anchor_occurrences,l)
                        stop = bisect_left(anchor_occurrences,h,first)
                        for i in range(first,stop):
                            yield v+anchor_occurrences[i]-a-k
            return
        if method != "scan":
            raise ValueError("unknown boundary method")
        i = 0
        for p in anchor_occurrences:
            while i < len(regions) and regions[i].ref_end <= p:
                i += 1
            if i == len(regions):
                break
            region = regions[i]
            if p < region.ref_start:
                continue
            start = region.rev_start+p-region.ref_start-k
            if 0 <= start <= last and not (
                region.rev_start <= start and start+m <= region.rev_end
            ):
                yield start

    def match_starts(
        self,
        phrase_token_ids: Sequence[int],
        reference_occurrences: Sequence[int],
        reference_token_ids: Sequence[int],
        anchor_offset: int,
        anchor_occurrences: Sequence[int],
        local_postings: Mapping[int, Sequence[int]],
        *,
        revision_token_ids: tuple[int, ...] | None = None,
    ) -> tuple[int, ...]:
        """All exact revision start positions, copied and non-copied.

        Unlike :meth:`count_anchor`, this includes starts fully inside copied
        regions by translating each restricted reference occurrence.
        """
        m = len(phrase_token_ids)
        if m == 0:
            raise InvalidQuery("empty phrase has no defined occurrence count")
        if m > self.rev_len or not (0 <= anchor_offset < m):
            return ()
        # Copied interiors are already exact reference matches.  The alignment
        # invariant proves every token in the translated interval equals the
        # corresponding reference token; verifying them again is redundant.
        copied: list[int] = []
        for region in self.alignment.regions:
            if region.length < m:
                continue
            low = bisect_left(reference_occurrences, region.ref_start)
            high = bisect_right(reference_occurrences, region.ref_end - m)
            copied.extend(region.rev_start + p - region.ref_start
                          for p in reference_occurrences[low:high])
        last_valid = self.rev_len - m
        anchor_token = phrase_token_ids[anchor_offset]
        candidates = [p-anchor_offset for p in local_postings.get(anchor_token, ())
                      if 0 <= p-anchor_offset <= last_valid]
        candidates.extend(self._copied_boundary_starts(
            anchor_occurrences, anchor_offset, m
        ))
        # Anchor positions belong to one disjoint copied region or the local
        # complement. Only these non-interior windows require exact checking.
        if revision_token_ids is not None:
            if len(revision_token_ids) != self.rev_len:
                raise CorruptionError("cached revision length disagrees with shared index")
            phrase = tuple(phrase_token_ids)
            copied.extend(start for start in candidates
                          if revision_token_ids[start:start+m] == phrase)
        else:
            for start in candidates:
                for offset in range(m):
                    if self.token_id_at(start+offset, reference_token_ids) != phrase_token_ids[offset]:
                        break
                else:
                    copied.append(start)
        return tuple(sorted(copied))

    def count_anchor(
        self,
        phrase_token_ids: Sequence[int],
        reference_occurrences: Sequence[int],
        reference_token_ids: Sequence[int],
        anchor_offset: int,
        anchor_occurrences: Sequence[int],
        local_postings: Mapping[int, Sequence[int]],
        kernel_name: str = "hybrid",
        *,
        prepared: Prepared | None = None,
        revision_token_ids: Sequence[int] | None = None,
    ) -> int:
        """Exact count using one anchor token's postings for candidate starts.

        Completeness: a matching start that is not fully inside one equal run
        has a token at ``anchor_offset``.  That token occurrence is either a
        stored local position or a copied reference occurrence, and both are
        translated to a candidate start below.  Verification of the complete
        window then decides membership.  Fully copied windows are counted by
        the endpoint row and are deliberately excluded from the candidate set.
        """
        m = len(phrase_token_ids)
        if m == 0:
            raise InvalidQuery("empty phrase has no defined occurrence count")
        if m > self.rev_len or not (0 <= anchor_offset < m):
            return 0
        if m == 1:
            # Every revision position is either copied or local, so a single
            # token count is the sum of reference occurrences inside the
            # copied regions plus the local posting.  No candidate set or
            # window verification is needed; in particular this avoids a
            # per-occurrence ``fully_copied`` check for frequent tokens.
            token = phrase_token_ids[0]
            total = len(local_postings.get(token, ()))
            left = bisect_left
            right = bisect_right
            for region in self.alignment.regions:
                total += right(reference_occurrences, region.ref_end - 1) - left(
                    reference_occurrences, region.ref_start
                )
            return total
        # A fully copied window contributes exactly one count for each
        # reference occurrence in [ref_start, ref_end - m].  Counting that
        # interval directly is equivalent to the prepared endpoint kernel on
        # this single-region row and avoids constructing a slice/window per
        # region.  The general kernel remains the reference oracle for tests.
        copied = 0
        left = bisect_left
        right = bisect_right
        for region in self.alignment.regions:
            if region.length < m:
                continue
            copied += right(reference_occurrences, region.ref_end - m) - left(
                reference_occurrences, region.ref_start
            )
        last_valid = self.rev_len - m
        candidates: list[int] = []
        anchor_token = phrase_token_ids[anchor_offset]
        # A local anchor position is by construction outside every equal run,
        # so a window anchored there cannot be fully copied.  Copied anchor
        # occurrences still need the fully-copied check because their window
        # may cross into a local gap.
        for position in local_postings.get(anchor_token, ()):
            start = position - anchor_offset
            if 0 <= start <= last_valid:
                candidates.append(start)
        regions = self.alignment.regions
        region_index = 0
        region_count = len(regions)
        for reference_position in anchor_occurrences:
            while region_index < region_count and regions[region_index].ref_end <= reference_position:
                region_index += 1
            if region_index >= region_count:
                break
            region = regions[region_index]
            if reference_position < region.ref_start:
                continue
            start = region.rev_start + (reference_position - region.ref_start) - anchor_offset
            if (
                0 <= start <= last_valid
                and not (
                    start >= region.rev_start
                    and start + m <= region.rev_end
                )
            ):
                candidates.append(start)
        total = copied
        tokens = tuple(phrase_token_ids)
        if revision_token_ids is not None:
            # The caller materialised the revision's token ids once.  This is
            # the same exact candidate set; only the token lookup is cheaper
            # than two binary searches per candidate offset.
            if len(revision_token_ids) != self.rev_len:
                raise CorruptionError("materialised revision length disagrees with shared index")
            array = revision_token_ids
            for start in candidates:
                if array[start] != tokens[0]:
                    continue
                for offset in range(1, m):
                    if array[start + offset] != tokens[offset]:
                        break
                else:
                    total += 1
            return total
        for start in candidates:
            if self.token_id_at(start, reference_token_ids) != tokens[0]:
                continue
            for offset in range(1, m):
                if self.token_id_at(start + offset, reference_token_ids) != tokens[offset]:
                    break
            else:
                total += 1
        return total

    def count(
        self,
        phrase_token_ids: Sequence[int],
        reference_occurrences: Sequence[int],
        reference_token_ids: Sequence[int],
        kernel_name: str = "hybrid",
    ) -> int:
        """Exact occurrence count for one revision; independent of postings."""
        m = len(phrase_token_ids)
        if m == 0:
            raise InvalidQuery("empty phrase has no defined occurrence count")
        if m > self.rev_len:
            return 0
        row = self.alignment.endpoints_for(m)
        copied = 0
        if row.endpoints and reference_occurrences:
            kernel = get_kernel(kernel_name)
            prepared = kernel.prepare(row)
            # Evaluate the kernel only on reference occurrences that fall inside
            # a copied window.  The windows are disjoint and every counted
            # occurrence satisfies p in [a, b - m], so this is exactly the row
            # sum while avoiding a full scan for frequent tokens.
            for region in self.alignment.regions:
                if region.length < m:
                    continue
                low = bisect_left(reference_occurrences, region.ref_start)
                high = bisect_right(reference_occurrences, region.ref_end - m)
                if high > low:
                    copied += kernel.count(
                        prepared, _Window(reference_occurrences, low, high)
                    )
        total = copied
        tokens = tuple(phrase_token_ids)
        # Hot loop: most boundary candidates fail on their first token, so test
        # it once and only then walk the rest.  Region bounds are hoisted out of
        # the per-token lookup to keep the closure free of attribute lookups.
        regions = self.alignment.regions
        rev_starts = self.alignment._rev_starts
        rev_ends = tuple(region.rev_end for region in regions)
        ref_offsets = tuple(region.ref_start - region.rev_start for region in regions)
        local_positions = self.local_positions
        local_ids = self.local_token_ids
        local_size = len(local_positions)

        def token_at(position: int) -> int:
            index = bisect_right(rev_starts, position) - 1
            if index >= 0 and position < rev_ends[index]:
                return reference_token_ids[position + ref_offsets[index]]
            local = bisect_left(local_positions, position)
            if local >= local_size or local_positions[local] != position:
                raise CorruptionError(f"position {position} is covered by neither part")
            return local_ids[local]

        for start in self.candidate_starts(m):
            if token_at(start) != tokens[0]:
                continue
            for offset in range(1, m):
                if token_at(start + offset) != tokens[offset]:
                    break
            else:
                total += 1
        return total

    def storage_tokens(self) -> int:
        return len(self.local_positions)

    # ------------------------------------------------------------- codec

    def encode(self) -> bytes:
        out = bytearray(SHARED_MAGIC)
        out.append(FORMAT_VERSION)
        put_uvarint(out, self.rev_len)
        put_uvarint(out, len(self.alignment.regions))
        previous_ref_end = 0
        previous_rev_end = 0
        for region in self.alignment.regions:
            put_uvarint(out, region.ref_start - previous_ref_end)
            put_uvarint(out, region.length)
            put_uvarint(out, region.rev_start - previous_rev_end)
            previous_ref_end = region.ref_end
            previous_rev_end = region.rev_end
        put_uvarint(out, len(self.local_positions))
        previous_position = -1
        for position, token_id in zip(self.local_positions, self.local_token_ids):
            put_uvarint(out, position - previous_position - 1)
            put_uvarint(out, token_id)
            previous_position = position
        out += hashlib.sha256(bytes(out)).digest()
        return bytes(out)

    @classmethod
    def decode(cls, blob: bytes, *, vocab_size: int | None = None) -> "SharedIndex":
        data = bytes(blob)
        if len(data) < len(SHARED_MAGIC) + 1 + DIGEST_BYTES:
            raise CorruptionError("shared index: truncated header")
        if not data.startswith(SHARED_MAGIC):
            raise SchemaError("shared index magic mismatch")
        payload, digest = data[:-DIGEST_BYTES], data[-DIGEST_BYTES:]
        if hashlib.sha256(payload).digest() != digest:
            raise CorruptionError("shared index payload digest mismatch")
        version = payload[len(SHARED_MAGIC)]
        if version != FORMAT_VERSION:
            raise SchemaError(f"unsupported shared index version {version}")
        offset = len(SHARED_MAGIC) + 1
        rev_len, offset = read_uvarint(payload, offset)
        count, offset = read_uvarint(payload, offset)
        regions: list[EqualRegion] = []
        previous_ref_end = 0
        previous_rev_end = 0
        for _ in range(count):
            ref_delta, offset = read_uvarint(payload, offset)
            length, offset = read_uvarint(payload, offset)
            rev_delta, offset = read_uvarint(payload, offset)
            if length == 0:
                raise CorruptionError("shared index: empty region")
            ref_start = previous_ref_end + ref_delta
            rev_start = previous_rev_end + rev_delta
            region = EqualRegion(ref_start, ref_start + length, rev_start)
            if region.rev_end > rev_len:
                raise CorruptionError("shared index: region outside revision")
            regions.append(region)
            previous_ref_end = region.ref_end
            previous_rev_end = region.rev_end
        local_count, offset = read_uvarint(payload, offset)
        positions: list[int] = []
        ids: list[int] = []
        previous_position = -1
        for _ in range(local_count):
            delta, offset = read_uvarint(payload, offset)
            token_id, offset = read_uvarint(payload, offset)
            position = previous_position + delta + 1
            if position >= rev_len:
                raise CorruptionError("shared index: local position out of range")
            if vocab_size is not None and token_id >= vocab_size:
                raise CorruptionError("shared index: token id outside vocabulary")
            positions.append(position)
            ids.append(token_id)
            previous_position = position
        if offset != len(payload):
            raise CorruptionError("shared index: trailing bytes")
        return cls(rev_len, Alignment(tuple(regions)), tuple(positions), tuple(ids))


def build_shared(
    reference_token_ids: Sequence[int], revision_token_ids: Sequence[int]
) -> SharedIndex:
    return SharedIndex.build(reference_token_ids, revision_token_ids)


def local_token_count(index: SharedIndex) -> int:
    return len(index.local_positions)


def shared_storage_bytes(index: SharedIndex) -> int:
    return len(index.encode())


def count_bruteforce_revision(tokens: Iterable[str], phrase: Sequence[str]) -> int:
    """Local reference scan used by tests, not by the engine."""
    sequence = tuple(tokens)
    m = len(phrase)
    return sum(
        1
        for start in range(max(0, len(sequence) - m + 1))
        if all(sequence[start + offset] == phrase[offset] for offset in range(m))
    )
