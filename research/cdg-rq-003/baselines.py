"""Baseline arms A, B, C, D, E, E2 for CDG-RQ-003.

Every arm implements the same contract as ``sbc.SBC``: for a phrase
``P`` with ``1 <= |P| <= L`` return the exact ``C_new(P) - C_ref(P)`` of
overlapping occurrence counts.  Every arm is given the same pre-computed,
verified alignment and the same ``L``.

Arms
----
``A``  independent exact counting in both revisions (no representation).
``B``  existing CDG alignment-based temporal counting, using ``cdg.temporal``
       read-only: exact reference occurrences plus ``SharedIndex.count`` for
       the new revision.
``C``  direct affected-window signed correction: each query recomputes every
       affected window; no consolidation and no index.
``D``  materialized signed n-gram difference dictionary: one context per
       affected start, identical contexts combined, zero weights dropped,
       query by linear prefix scan.
``E``  conventional signed prefix trie: one symbol per node, one path per
       affected context, signed subtree aggregates.
``E2`` path-compressed radix signed trie over the same contexts (the stronger
       comparable control; labels are stored once, not once per context).

Metric conventions (frozen in ``protocol.json``)
------------------------------------------------
These counters are arm-specific and are NOT a common measure of construction
work (correction B5).  Read them as follows.

``materialized_tokens``: for D and E, the ``A * L`` per-context token copies;
for E2, the symbols compared plus the suffix labels copied during insertion;
for A and B, nothing is recorded (they build no correction state); for F, the
symbols of the surviving correction blocks after cancellation (see
``sbc.SBC``), which excludes verification, raw slice copies, hashing and
sorting.
``stored_tokens``: token symbols the serialized representation physically
retains.
``serialized_bytes``: length of the arm's own encoding of what it needs beyond
the two token arrays and the alignment.  Correction B3: no encoding here is
self-contained.  Every arm needs the pair's token vocabulary to interpret token
ids and phrase ids; arm B needs the reference sequence and alignment for
``cdg.SharedIndex``; arm C stores affected-start offsets and needs the source
sequence to read windows.  D, E, E2 and F store token ids and need the
vocabulary map, not the text.
"""

from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import cdg.temporal as ct  # noqa: E402  (read-only use of the production module)

import sbc as sbc_module  # noqa: E402


# ------------------------------------------------------------------- helpers


def to_str(tokens) -> str:
    """Token ids as a searchable string (one code point per token)."""
    return "".join(map(chr, tokens))


def overlap_count(haystack: str, needle: str) -> int:
    """Exact overlapping occurrence count by repeated C-level find."""
    if not needle:
        raise ValueError("an empty phrase has no defined occurrence count")
    total = 0
    start = 0
    find = haystack.find
    while True:
        index = find(needle, start)
        if index < 0:
            return total
        total += 1
        start = index + 1


def _sides(ref, new):
    return ((ref, -1, False), (new, +1, True))


# ---------------------------------------------------------------------- arm A


class ArmA:
    """Independent exact counting in both revisions."""

    name = "A"

    def __init__(self, ref, new, regions, L: int) -> None:
        self.ref = to_str(ref)
        self.new = to_str(new)
        self.L = L
        self.processed = 0

    def query(self, phrase) -> int:
        needle = to_str(phrase)
        self.processed += len(self.ref) + len(self.new)
        return overlap_count(self.new, needle) - overlap_count(self.ref, needle)

    def stats(self) -> dict:
        return {
            "materialized_tokens": 0,
            "stored_tokens": 0,
            "serialized_bytes": 0,
            "affected_starts": 0,
            "processed": self.processed,
            "cancellation_rate": 0.0,
            "nodes": 0,
        }


# ---------------------------------------------------------------------- arm B


class ArmB:
    """Existing CDG alignment-based temporal counting."""

    name = "B"

    def __init__(self, ref, new, regions, L: int) -> None:
        self.ref = tuple(ref)
        self.new = tuple(new)
        self.L = L
        self.processed = 0
        postings: dict[int, list[int]] = {}
        for position, token in enumerate(self.ref):
            postings.setdefault(token, []).append(position)
        self.postings = postings
        covered = bytearray(len(self.new))
        for region in regions:
            covered[region.rev_start : region.rev_end] = b"\x01" * region.length
        local_positions = tuple(index for index, flag in enumerate(covered) if not flag)
        local_ids = tuple(self.new[index] for index in local_positions)
        alignment = ct.Alignment(
            tuple(ct.EqualRegion(r.ref_start, r.ref_end, r.rev_start) for r in regions)
        )
        self.index = ct.SharedIndex(len(self.new), alignment, local_positions, local_ids)

    def _reference_occurrences(self, phrase) -> list[int]:
        m = len(phrase)
        if m > len(self.ref):
            return []
        # Anchor on the rarest phrase token to keep candidate lists short.
        best_token = None
        best_list = None
        for token in phrase:
            positions = self.postings.get(token, ())
            if best_list is None or len(positions) < len(best_list):
                best_token = token
                best_list = positions
                if not positions:
                    return []
        offset = phrase.index(best_token)
        target = tuple(phrase)
        found: list[int] = []
        limit = len(self.ref) - m
        for position in best_list:
            start = position - offset
            if start < 0 or start > limit:
                continue
            if self.ref[start : start + m] == target:
                found.append(start)
        return found

    def query(self, phrase) -> int:
        m = len(phrase)
        reference_occurrences = self._reference_occurrences(phrase)
        self.processed += len(reference_occurrences)
        new_count = self.index.count(list(phrase), reference_occurrences, self.ref)
        return new_count - len(reference_occurrences)

    def stats(self) -> dict:
        return {
            "materialized_tokens": 0,
            "stored_tokens": len(self.index.local_positions),
            "serialized_bytes": len(self.index.encode()),
            "affected_starts": len(self.index.local_positions),
            "processed": self.processed,
            "cancellation_rate": 0.0,
            "nodes": len(self.index.local_positions),
        }


# ---------------------------------------------------------------------- arm C


class ArmC:
    """Direct affected-window signed correction."""

    name = "C"

    def __init__(self, ref, new, regions, L: int) -> None:
        self.L = L
        self.sides = []
        affected = 0
        for sequence, sign, new_side in _sides(ref, new):
            text = to_str(sequence)
            starts = list(
                sbc_module.iter_affected_starts(
                    len(sequence),
                    sbc_module.region_ranges(regions, new_side=new_side),
                    L,
                )
            )
            self.sides.append((text, starts, sign))
            affected += len(starts)
        self.affected_starts = affected
        self.processed = 0

    def query(self, phrase) -> int:
        needle = to_str(phrase)
        m = len(needle)
        total = 0
        for text, starts, sign in self.sides:
            hits = 0
            for start in starts:
                if text[start : start + m] == needle:
                    hits += 1
            total += sign * hits
            self.processed += len(starts)
        return total

    def encode(self) -> bytes:
        out = bytearray(b"CFC1")
        sbc_module.put_uvarint(out, self.L)
        for _, starts, _ in self.sides:
            sbc_module.put_uvarint(out, len(starts))
            previous = 0
            for start in starts:
                sbc_module.put_uvarint(out, start - previous)
                previous = start
        return bytes(out)

    def stats(self) -> dict:
        return {
            "materialized_tokens": 0,
            "stored_tokens": 0,
            "serialized_bytes": len(self.encode()),
            "affected_starts": self.affected_starts,
            "processed": self.processed,
            "cancellation_rate": 0.0,
            "nodes": 0,
        }


# ---------------------------------------------------------------------- arm D


class ArmD:
    """Materialized signed n-gram difference dictionary."""

    name = "D"

    def __init__(self, ref, new, regions, L: int) -> None:
        self.L = L
        table: dict[tuple[int, ...], int] = {}
        materialized = 0
        affected = 0
        raw = 0
        for sequence, sign, new_side in _sides(ref, new):
            length = len(sequence)
            for start in sbc_module.iter_affected_starts(
                length, sbc_module.region_ranges(regions, new_side=new_side), L
            ):
                context = tuple(sequence[start : start + L])
                table[context] = table.get(context, 0) + sign
                materialized += len(context)
                affected += 1
                raw += 1
        items = [(context, weight) for context, weight in table.items() if weight]
        items.sort()
        self.items = items
        self.materialized_tokens = materialized
        self.affected_starts = affected
        self.cancelled_starts = affected - sum(abs(w) for _, w in items)
        self.cancellation_rate = (
            self.cancelled_starts / affected if affected else 0.0
        )
        self.processed = 0

    def query(self, phrase) -> int:
        target = tuple(phrase)
        m = len(target)
        total = 0
        for context, weight in self.items:
            if len(context) >= m and context[:m] == target:
                total += weight
        self.processed += len(self.items)
        return total

    def encode(self) -> bytes:
        out = bytearray(b"DNG1")
        sbc_module.put_uvarint(out, self.L)
        sbc_module.put_uvarint(out, len(self.items))
        for context, weight in self.items:
            sbc_module.put_uvarint(out, len(context))
            for token in context:
                sbc_module.put_uvarint(out, token)
            sbc_module.put_svarint(out, weight)
        return bytes(out)

    def stats(self) -> dict:
        return {
            "materialized_tokens": self.materialized_tokens,
            "stored_tokens": sum(len(context) for context, _ in self.items),
            "serialized_bytes": len(self.encode()),
            "affected_starts": self.affected_starts,
            "processed": self.processed,
            "cancellation_rate": self.cancellation_rate,
            "nodes": len(self.items),
        }


# ---------------------------------------------------------------------- arm E


class ArmE:
    """Conventional signed prefix trie, one symbol per node."""

    name = "E"

    def __init__(self, ref, new, regions, L: int) -> None:
        self.L = L
        children: list[dict[int, int]] = [{}]
        weight: list[int] = [0]
        materialized = 0
        affected = 0
        for sequence, sign, new_side in _sides(ref, new):
            length = len(sequence)
            for start in sbc_module.iter_affected_starts(
                length, sbc_module.region_ranges(regions, new_side=new_side), L
            ):
                context = sequence[start : start + L]
                materialized += len(context)
                affected += 1
                node = 0
                for token in context:
                    child = children[node].get(token)
                    if child is None:
                        child = len(children)
                        children[node][token] = child
                        children.append({})
                        weight.append(0)
                    node = child
                weight[node] += sign
        # Parents are always created before children in a plain trie and node 0
        # is the root, so one reverse sweep over the parent array aggregates the
        # signed subtree sums.
        aggregate = list(weight)
        parent_index = [0] * len(children)
        for node, edges in enumerate(children):
            for child in edges.values():
                parent_index[child] = node
        for node in range(len(children) - 1, 0, -1):
            aggregate[parent_index[node]] += aggregate[node]
        self.children = children
        self.aggregate = aggregate
        self.terminal = weight
        self.materialized_tokens = materialized
        self.affected_starts = affected
        self.processed = 0

    def query(self, phrase) -> int:
        node = 0
        for token in phrase:
            node = self.children[node].get(token, -1)
            if node < 0:
                return 0
        return self.aggregate[node]

    def encode(self) -> bytes:
        out = bytearray(b"TRI1")
        sbc_module.put_uvarint(out, self.L)
        sbc_module.put_uvarint(out, len(self.children))
        for node in range(len(self.children)):
            sbc_module.put_svarint(out, self.terminal[node])
            edges = self.children[node]
            sbc_module.put_uvarint(out, len(edges))
            for token in sorted(edges):
                sbc_module.put_uvarint(out, token)
                sbc_module.put_uvarint(out, edges[token])
        return bytes(out)

    def stats(self) -> dict:
        return {
            "materialized_tokens": self.materialized_tokens,
            "stored_tokens": sum(1 for node in range(1, len(self.children))),
            "serialized_bytes": len(self.encode()),
            "affected_starts": self.affected_starts,
            "processed": self.processed,
            "cancellation_rate": 0.0,
            "nodes": len(self.children),
        }



# --------------------------------------------------------------------- arm E2


class ArmE2:
    """Path-compressed radix signed trie over the same affected contexts."""

    name = "E2"

    def __init__(self, ref, new, regions, L: int) -> None:
        self.L = L
        self.label: list[tuple[int, ...]] = [()]
        self.weight: list[int] = [0]
        self.children: list[dict[int, int]] = [{}]
        materialized = 0
        affected = 0
        for sequence, sign, new_side in _sides(ref, new):
            length = len(sequence)
            for start in sbc_module.iter_affected_starts(
                length, sbc_module.region_ranges(regions, new_side=new_side), L
            ):
                context = tuple(sequence[start : start + L])
                affected += 1
                # Correction B5: this counts symbols compared against existing
                # labels plus symbols copied into new labels.  It is a work-like
                # counter, not the stored label total (``stored_tokens``), and it
                # is not comparable with F's surviving-symbol counter.
                materialized += self._insert(context, sign)
        aggregate = list(self.weight)
        order: list[int] = []
        stack = [0]
        while stack:
            node = stack.pop()
            order.append(node)
            stack.extend(self.children[node].values())
        for node in reversed(order):
            for child in self.children[node].values():
                aggregate[node] += aggregate[child]
        self.aggregate = aggregate
        self.materialized_tokens = materialized
        self.affected_starts = affected
        self.processed = 0

    def _insert(self, context, sign: int) -> int:
        """Insert one context; return the number of symbols compared."""
        compared = 0
        node = 0
        index = 0
        size = len(context)
        while index < size:
            first = context[index]
            child = self.children[node].get(first)
            if child is None:
                new = len(self.label)
                self.label.append(context[index:])
                self.weight.append(sign)
                self.children.append({})
                self.children[node][first] = new
                compared += size - index
                return compared
            label = self.label[child]
            shared = 0
            limit = min(len(label), size - index)
            while shared < limit and label[shared] == context[index + shared]:
                shared += 1
            compared += shared
            if shared == len(label):
                node = child
                index += shared
                continue
            middle = len(self.label)
            self.label.append(label[:shared])
            self.weight.append(0)
            self.children.append({})
            remainder = label[shared:]
            self.label[child] = remainder
            self.children[middle][remainder[0]] = child
            self.children[node][first] = middle
            if index + shared == size:
                self.weight[middle] += sign
                return compared
            new = len(self.label)
            self.label.append(context[index + shared :])
            self.weight.append(sign)
            self.children.append({})
            self.children[middle][context[index + shared]] = new
            compared += size - index - shared
            return compared
        self.weight[node] += sign
        return compared

    def query(self, phrase) -> int:
        node = 0
        index = 0
        size = len(phrase)
        while index < size:
            child = self.children[node].get(phrase[index])
            if child is None:
                return 0
            label = self.label[child]
            limit = min(len(label), size - index)
            if tuple(phrase[index : index + limit]) != label[:limit]:
                return 0
            index += limit
            node = child
        return self.aggregate[node]

    def encode(self) -> bytes:
        out = bytearray(b"RDX1")
        sbc_module.put_uvarint(out, self.L)
        sbc_module.put_uvarint(out, len(self.label))
        for node in range(len(self.label)):
            sbc_module.put_uvarint(out, len(self.label[node]))
            for token in self.label[node]:
                sbc_module.put_uvarint(out, token)
            sbc_module.put_svarint(out, self.weight[node])
            edges = self.children[node]
            sbc_module.put_uvarint(out, len(edges))
            for token in sorted(edges):
                sbc_module.put_uvarint(out, token)
                sbc_module.put_uvarint(out, edges[token])
        return bytes(out)

    def stats(self) -> dict:
        return {
            "materialized_tokens": self.materialized_tokens,
            "stored_tokens": sum(len(label) for label in self.label),
            "serialized_bytes": len(self.encode()),
            "affected_starts": self.affected_starts,
            "processed": self.processed,
            "cancellation_rate": 0.0,
            "nodes": len(self.label),
        }


# ---------------------------------------------------------------------- arm F


class ArmF:
    """The proposed alignment-aware signed boundary cancellation."""

    name = "F"

    def __init__(self, ref, new, regions, L: int) -> None:
        self.sbc = sbc_module.SBC(ref, new, regions, L)
        self.processed = 0

    def query(self, phrase) -> int:
        self.processed += len(phrase)
        return self.sbc.query(phrase)

    def stats(self) -> dict:
        return {
            "materialized_tokens": self.sbc.materialized_tokens,
            "stored_tokens": self.sbc.stored_symbols,
            "serialized_bytes": self.sbc.serialized_bytes,
            "affected_starts": self.sbc.affected_starts,
            "processed": self.processed,
            "cancellation_rate": self.sbc.cancellation_rate,
            "nodes": len(self.sbc.automaton.next),
        }


ARM_CLASSES = {"A": ArmA, "B": ArmB, "C": ArmC, "D": ArmD, "E": ArmE, "E2": ArmE2, "F": ArmF}


def build_arm(name: str, ref, new, regions, L: int):
    return ARM_CLASSES[name](ref, new, regions, L)
