"""R219A: byte-bounded cross-query caches with explicit charges and eviction.

R217's `source_anchored` arm was bounded by 4,096 *dictionary entries*, not bytes, so it
could retain most of the corpus; the temporal arms kept their own unbounded decoded-event
dictionaries.  Comparing those two is not a comparison at equal memory.

This module gives every arm the same policy: one LRU keyed by an opaque cache key, capped
by a byte budget, with a charge supplied by the caller.  Charge functions estimate the
resident payload (decoded bytes, Python object overhead for token tuples, posting lists,
event vectors, cached position lists and cached statistics) -- they are estimates and are
reported as such, beside the process RSS that the harness measures in an isolated process.
"""
from collections import OrderedDict


class ByteCache:
    """LRU cache with a byte cap.  `max_bytes=None` means the unrestricted reference."""

    def __init__(self, max_bytes=None):
        self.max_bytes = max_bytes
        self.data = OrderedDict()
        self.bytes = 0
        self.peak = 0
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.refused = 0
        self.invalidated = 0

    # -- dict-like use for readers that only need membership -------
    def __contains__(self, key):
        return key in self.data

    def __len__(self):
        return len(self.data)

    def get(self, key):
        row = self.data.get(key)
        if row is None:
            self.misses += 1
            return None
        self.data.move_to_end(key)
        self.hits += 1
        return row[0]

    def put(self, key, value, cost):
        cost = int(cost)
        if self.max_bytes is not None and cost > self.max_bytes:
            # a single object larger than the whole budget is never retained; counting it
            # as a hit would overstate the cache's benefit
            self.refused += 1
            return value
        old = self.data.pop(key, None)
        if old is not None:
            self.bytes -= old[1]
        self.data[key] = (value, cost)
        self.bytes += cost
        while self.max_bytes is not None and self.bytes > self.max_bytes and self.data:
            _k, (_v, c) = self.data.popitem(last=False)
            self.bytes -= c
            self.evictions += 1
        # peak records the resident size *at rest*, after the eviction pass, so it can
        # never exceed the configured cap and the reported number matches RSS behaviour
        if self.bytes > self.peak:
            self.peak = self.bytes
        return value

    def memo(self, key, compute, charge):
        """Return the cached value or compute it, then charge and store it."""
        value = self.get(key)
        if value is not None:
            return value, True
        raw = compute()
        value = raw[0] if isinstance(raw, tuple) and len(raw) == 2 else raw
        info = raw[1] if isinstance(raw, tuple) and len(raw) == 2 else {}
        return self.put(key, value, charge(value, info)), False

    def invalidate(self, pred):
        """Drop every entry whose key satisfies `pred` (used after appending revisions)."""
        for key in [k for k in self.data if pred(k)]:
            self.bytes -= self.data.pop(key)[1]
            self.invalidated += 1

    def stats(self):
        return dict(max_bytes=self.max_bytes, entries=len(self.data),
                    bytes=self.bytes, peak_bytes=self.peak, hits=self.hits,
                    misses=self.misses, evictions=self.evictions, refused=self.refused,
                    invalidated=self.invalidated,
                    hit_rate=(self.hits / (self.hits + self.misses)
                              if (self.hits + self.misses) else 0.0))


# ---------------------------------------------------------------- charge models
# The constants are deliberate estimates of CPython residency, not measurements; the
# harness reports measured RSS beside them so the gap is visible.
TOKEN_OBJECT = 48          # a `bytes` token plus the tuple slot that holds it
ROW_OBJECT = 16            # one tuple in a decoded posting/event list
POSITION = 8               # a small int in a list slot (plus the list's amortised array)
DICT_ENTRY = 72            # a dict slot: key object pointer + hash + value pointer


def charge_tokens(value, info):
    return int(info.get("raw_bytes", 0)) + TOKEN_OBJECT * int(info.get("ntok", 0)) + 96


def charge_postings(value, info):
    return 64 + int(info.get("blob_bytes", 0)) + ROW_OBJECT * int(info.get("rows", 0))


def charge_positions(value, info):
    return 64 + POSITION * int(info.get("positions", 0)) + 32 * int(info.get("lists", 1))


def charge_vector(value, info):
    return 64 + DICT_ENTRY * int(info.get("terms", 0))


def charge_stats(value, info):
    return 64 + 8 * int(info.get("entries", 0))
