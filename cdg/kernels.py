"""Typed exact temporal counting kernels.

Mathematical object
-------------------
For a sorted endpoint row ``e_1 < ... < e_E`` with integer coefficients
``c_j`` and a sorted occurrence list ``p_1 <= ... <= p_O`` of reference phrase
start positions, the query value is

    C = sum_j c_j * #{ p : p < e_j } = sum_p sum_{j : e_j > p} c_j .

The identity is a summation interchange (known; it is the prepared-endpoint
observation recorded in PR #109), not a new theorem.  The row representation is
exact for *copied-region* contributions in the temporal index: a region
``[a, b)`` of the reference that can host a phrase of length ``m`` contributes
``1{p < b - m + 1} - 1{p < a}`` for each reference start ``p``.

Kernels and complexity (E endpoints, O occurrences)
--------------------------------------------------
``endpoint_major``    prepare: sort row.  query: O(E log(O+1)).
``prepared_endpoint`` prepare: sort row into parallel arrays.  query: same
                      asymptotics, lower per-endpoint overhead.
``sweep``             prepare: sort row.  query: O(E + O) after a merge walk.
``occurrence_major``  prepare: sort row + suffix sums.  query: O(O log(E+1)).
``hybrid``            prepare: both.  deterministic cardinality dispatch;
                      query cost O(min(O log E, E log O)).
``hybrid_weighted``   as ``hybrid`` but dispatches on ``n log(n)`` products.

Empty inputs are handled before any binary search: an empty occurrence list
means no start exists, and an empty row means no contribution.  Precondition:
occurrence lists are ascending (the positional index guarantees it).  The
public engine entry point validates ordering once before dispatch so each
kernel does not pay for a redundant O(O) scan.

All kernels must agree exactly with :func:`reference_count`, which is a literal
double loop over (occurrence, endpoint) pairs and shares no code with the
optimised arms.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from typing import Iterable, Protocol, Sequence


@dataclass(frozen=True, slots=True)
class EndpointRow:
    """Sorted endpoints with one integer coefficient each.

    Duplicate endpoints are combined by summing coefficients, so membership in
    a union of intervals is represented exactly even when regions touch.  Zero
    coefficients are retained: they are a documented control case and dropping
    them would hide errors in coefficient construction.
    """

    endpoints: tuple[int, ...]
    coefficients: tuple[int, ...]

    def __post_init__(self) -> None:
        if len(self.endpoints) != len(self.coefficients):
            raise ValueError("endpoint and coefficient counts differ")
        for index in range(1, len(self.endpoints)):
            if self.endpoints[index] <= self.endpoints[index - 1]:
                raise ValueError("endpoints must be strictly increasing")
        for value in self.endpoints:
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError("endpoints must be ints")
        for value in self.coefficients:
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError("coefficients must be ints")

    @classmethod
    def from_pairs(cls, pairs: Iterable[tuple[int, int]]) -> "EndpointRow":
        """Combine duplicate endpoints exactly, then sort."""
        combined: dict[int, int] = {}
        for endpoint, coefficient in pairs:
            if isinstance(endpoint, bool) or not isinstance(endpoint, int):
                raise TypeError("endpoint must be int")
            if isinstance(coefficient, bool) or not isinstance(coefficient, int):
                raise TypeError("coefficient must be int")
            combined[endpoint] = combined.get(endpoint, 0) + coefficient
        endpoints = tuple(sorted(combined))
        return cls(endpoints, tuple(combined[endpoint] for endpoint in endpoints))

    def pairs(self) -> tuple[tuple[int, int], ...]:
        return tuple(zip(self.endpoints, self.coefficients))

    def __len__(self) -> int:
        return len(self.endpoints)


@dataclass(frozen=True, slots=True)
class Prepared:
    """Prepared row; ``suffix`` is present only when the kernel needs it."""

    kernel: str
    endpoints: tuple[int, ...]
    coefficients: tuple[int, ...]
    suffix: tuple[int, ...] | None = None

    @property
    def n_endpoints(self) -> int:
        return len(self.endpoints)


class Kernel(Protocol):
    name: str

    def prepare(self, row: EndpointRow) -> Prepared: ...

    def count(self, prepared: Prepared, occurrences: Sequence[int]) -> int: ...

    def units(self, prepared: Prepared, occurrences: Sequence[int]) -> int: ...


def _suffix(coefficients: Sequence[int]) -> tuple[int, ...]:
    out = [0] * (len(coefficients) + 1)
    running = 0
    for index in range(len(coefficients) - 1, -1, -1):
        running += coefficients[index]
        out[index] = running
    return tuple(out)


def _endpoint_scan(prepared: Prepared, occurrences: Sequence[int]) -> int:
    total = 0
    left = bisect_left
    endpoints = prepared.endpoints
    coefficients = prepared.coefficients
    for index in range(len(endpoints)):
        total += coefficients[index] * left(occurrences, endpoints[index])
    return total


def _occurrence_scan(prepared: Prepared, occurrences: Sequence[int]) -> int:
    endpoints = prepared.endpoints
    suffix = prepared.suffix
    assert suffix is not None
    right = bisect_right
    total = 0
    for occurrence in occurrences:
        total += suffix[right(endpoints, occurrence)]
    return total


class EndpointMajor:
    name = "endpoint_major"

    def prepare(self, row: EndpointRow) -> Prepared:
        return Prepared(self.name, row.endpoints, row.coefficients)

    def count(self, prepared: Prepared, occurrences: Sequence[int]) -> int:
        if not occurrences or not prepared.endpoints:
            return 0
        total = 0
        left = bisect_left
        for endpoint, coefficient in zip(prepared.endpoints, prepared.coefficients):
            total += coefficient * left(occurrences, endpoint)
        return total

    def units(self, prepared: Prepared, occurrences: Sequence[int]) -> int:
        return len(prepared.endpoints)


class PreparedEndpoint:
    name = "prepared_endpoint"

    def prepare(self, row: EndpointRow) -> Prepared:
        return Prepared(self.name, row.endpoints, row.coefficients)

    def count(self, prepared: Prepared, occurrences: Sequence[int]) -> int:
        if not occurrences or not prepared.endpoints:
            return 0
        return _endpoint_scan(prepared, occurrences)

    def units(self, prepared: Prepared, occurrences: Sequence[int]) -> int:
        return len(prepared.endpoints)


class Sweep:
    name = "sweep"

    def prepare(self, row: EndpointRow) -> Prepared:
        return Prepared(self.name, row.endpoints, row.coefficients)

    def count(self, prepared: Prepared, occurrences: Sequence[int]) -> int:
        if not occurrences or not prepared.endpoints:
            return 0
        position = 0
        total = 0
        n_occ = len(occurrences)
        for endpoint, coefficient in zip(prepared.endpoints, prepared.coefficients):
            while position < n_occ and occurrences[position] < endpoint:
                position += 1
            total += coefficient * position
        return total

    def units(self, prepared: Prepared, occurrences: Sequence[int]) -> int:
        return len(prepared.endpoints) + len(occurrences)


class OccurrenceMajor:
    name = "occurrence_major"

    def prepare(self, row: EndpointRow) -> Prepared:
        return Prepared(self.name, row.endpoints, row.coefficients, _suffix(row.coefficients))

    def count(self, prepared: Prepared, occurrences: Sequence[int]) -> int:
        if not occurrences or not prepared.endpoints:
            return 0
        return _occurrence_scan(prepared, occurrences)

    def units(self, prepared: Prepared, occurrences: Sequence[int]) -> int:
        return len(occurrences)


class Hybrid:
    name = "hybrid"

    def prepare(self, row: EndpointRow) -> Prepared:
        return Prepared(self.name, row.endpoints, row.coefficients, _suffix(row.coefficients))

    def count(self, prepared: Prepared, occurrences: Sequence[int]) -> int:
        # Deterministic cardinality rule frozen before measurement, matching
        # PR #109's pre-registered dispatch: prefer the smaller cardinality.
        if not occurrences or not prepared.endpoints:
            return 0
        if len(occurrences) < len(prepared.endpoints):
            return _occurrence_scan(prepared, occurrences)
        return _endpoint_scan(prepared, occurrences)

    def units(self, prepared: Prepared, occurrences: Sequence[int]) -> int:
        if not occurrences or not prepared.endpoints:
            return 0
        return min(len(occurrences), len(prepared.endpoints))


class HybridWeighted:
    name = "hybrid_weighted"

    def prepare(self, row: EndpointRow) -> Prepared:
        return Prepared(self.name, row.endpoints, row.coefficients, _suffix(row.coefficients))

    def count(self, prepared: Prepared, occurrences: Sequence[int]) -> int:
        if not occurrences or not prepared.endpoints:
            return 0
        occurrence_work = len(occurrences) * (len(prepared.endpoints) + 1).bit_length()
        endpoint_work = len(prepared.endpoints) * (len(occurrences) + 1).bit_length()
        if occurrence_work <= endpoint_work:
            return _occurrence_scan(prepared, occurrences)
        return _endpoint_scan(prepared, occurrences)

    def units(self, prepared: Prepared, occurrences: Sequence[int]) -> int:
        if not occurrences or not prepared.endpoints:
            return 0
        return min(len(occurrences), len(prepared.endpoints))


KERNELS: dict[str, Kernel] = {
    EndpointMajor.name: EndpointMajor(),
    PreparedEndpoint.name: PreparedEndpoint(),
    Sweep.name: Sweep(),
    OccurrenceMajor.name: OccurrenceMajor(),
    Hybrid.name: Hybrid(),
    HybridWeighted.name: HybridWeighted(),
}


def reference_count(row: EndpointRow, occurrences: Sequence[int]) -> int:
    """Oracle for rows: literal pair sum, no binary search, no suffix sums."""
    total = 0
    for occurrence in occurrences:
        for endpoint, coefficient in zip(row.endpoints, row.coefficients):
            if occurrence < endpoint:
                total += coefficient
    return total


def get_kernel(name: str) -> Kernel:
    try:
        return KERNELS[name]
    except KeyError as exc:
        raise ValueError(f"unknown kernel {name!r}") from exc


def kernel_names() -> tuple[str, ...]:
    return tuple(KERNELS)


def count_with(name: str, row: EndpointRow, occurrences: Sequence[int]) -> int:
    kernel = get_kernel(name)
    return kernel.count(kernel.prepare(row), occurrences)
