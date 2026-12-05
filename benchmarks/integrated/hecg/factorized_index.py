"""Exact factorized BM25 serialization: development, not a production index.

Store term frequencies and document lengths, derive float64 impacts on load.
No score quantization, dropped postings or approximate rank decisions.
All persisted bytes, including SHA-256 envelope and document identifiers,
are counted. Query latency excludes load/expansion; load is measured separately.
"""
from __future__ import annotations

import hashlib
import heapq
import math
import random
import statistics
import time

import zstandard as zstd

from common import BM25Index, document_bytes_map, tokens_of, bm25_index_bytes

MAGIC = b"BF01"
LIMIT = (1 << 63) - 1


def _put(out, n):
    if not 0 <= n <= LIMIT:
        raise ValueError("integer outside format")
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)


class Cursor:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, n):
        if n < 0 or n > len(self.data) - self.pos:
            raise ValueError("truncated field")
        result = self.data[self.pos:self.pos+n]
        self.pos += n
        return result

    def integer(self):
        value = 0
        for i in range(9):
            b = self.take(1)[0]
            value |= (b & 127) << (7*i)
            if not b & 128:
                if (i and b == 0) or value > LIMIT:
                    raise ValueError("noncanonical integer")
                return value
        raise ValueError("oversized integer")

    def done(self):
        if self.pos != len(self.data):
            raise ValueError("trailing bytes")


def _postings(index):
    postings = {}
    for i, doc in enumerate(index.doc_ids):
        for term, tf in index.counts[doc].items():
            postings.setdefault(term, []).append((i, tf))
    return postings


def _encode(index, postings, *, front, columns):
    out = bytearray(MAGIC + bytes([int(front) | (int(columns) << 1)]))
    _put(out, len(index.doc_ids))
    for doc in index.doc_ids:
        digest = bytes.fromhex(doc)
        if len(digest) != 32 or digest.hex() != doc:
            raise ValueError("noncanonical content identifier")
        out += digest
    for doc in index.doc_ids:
        _put(out, index.lengths[doc])
    _put(out, len(postings))
    prior = b""
    gaps, frequencies = bytearray(), bytearray()
    for term, entries in sorted(postings.items()):
        key = term.encode("utf-8")
        prefix = 0
        if front:
            while prefix < min(len(prior), len(key)) and prior[prefix] == key[prefix]:
                prefix += 1
            _put(out, prefix)
        _put(out, len(key)-prefix)
        out += key[prefix:]
        _put(out, len(entries))
        prev = -1
        for ordinal, tf in entries:
            if ordinal <= prev or tf <= 0:
                raise ValueError("invalid posting")
            if columns:
                _put(gaps, ordinal-prev-1)
                _put(frequencies, tf-1)
            else:
                _put(out, ordinal-prev-1)
                _put(out, tf-1)
            prev = ordinal
        prior = key
    if columns:
        _put(out, len(gaps))
        out += gaps
        out += frequencies
    return bytes(out)


def _decode(raw):
    inp = Cursor(raw)
    if inp.take(4) != MAGIC:
        raise ValueError("wrong format")
    flags = inp.take(1)[0]
    if flags & ~3:
        raise ValueError("unknown flags")
    front, columns = bool(flags & 1), bool(flags & 2)
    n = inp.integer()
    if n > len(raw)//32:
        raise ValueError("invalid document count")
    ids = [inp.take(32).hex() for _ in range(n)]
    if ids != sorted(set(ids)):
        raise ValueError("unsorted or repeated identifiers")
    lengths = [inp.integer() for _ in ids]
    term_count = inp.integer()
    if term_count > len(raw):
        raise ValueError("invalid term count")
    prior = b""
    terms, postings = [], {}
    observed_lengths = [0]*n
    def read_entries(term, count, gap_in, tf_in):
        entries = []
        prev = -1
        for _ in range(count):
            i = prev + 1 + gap_in.integer()
            tf = tf_in.integer()+1
            if i >= n or tf > lengths[i]:
                raise ValueError("invalid document ordinal or frequency")
            observed_lengths[i] += tf
            entries.append((i, tf))
            prev = i
        postings[term] = entries
    for _ in range(term_count):
        prefix = inp.integer() if front else 0
        if prefix > len(prior):
            raise ValueError("invalid term prefix")
        key = prior[:prefix] + inp.take(inp.integer())
        term = key.decode("utf-8")
        if not key or (terms and term <= terms[-1][0]):
            raise ValueError("invalid term order")
        count = inp.integer()
        if not 0 < count <= n:
            raise ValueError("invalid posting count")
        terms.append((term,count))
        prior = key
        if not columns:
            read_entries(term,count,inp,inp)
    if columns:
        gap_in = Cursor(inp.take(inp.integer()))
        for term,count in terms:
            read_entries(term,count,gap_in,inp)
        gap_in.done()
    inp.done()
    if observed_lengths != lengths:
        raise ValueError("document length / posting frequency mismatch")
    return ids, lengths, postings


def _seal(raw):
    payload = zstd.ZstdCompressor(level=19, write_checksum=True).compress(raw)
    return hashlib.sha256(payload).digest() + payload


def _open(blob):
    if len(blob) < 33 or hashlib.sha256(blob[32:]).digest() != blob[:32]:
        raise ValueError("index payload digest mismatch")
    return zstd.ZstdDecompressor().decompress(blob[32:], allow_extra_data=False)


def _expand(ids, lengths, postings):
    n = len(ids)
    avg = sum(lengths)/n if n else 1.0
    norm = [1.2*(0.25+0.75*length/avg) for length in lengths] if avg else [0.3]*n
    impacts = {}
    for term, entries in postings.items():
        df = len(entries)
        idf = math.log(1.0+(n-df+0.5)/(df+0.5))
        impacts[term] = [(i,idf*tf*2.2/(tf+norm[i])) for i,tf in entries]
    return impacts


def _search(ids, impacts, query, k, allowed=None):
    if k <= 0:
        return []
    scores = {}
    # Same term order, expression evaluation and tie ordering as BM25Index.
    for term in set(tokens_of(query)):
        for i, impact in impacts.get(term, ()):
            if allowed is None or ids[i] in allowed:
                scores[i] = scores.get(i, 0.0) + impact
    top = heapq.nsmallest(k, scores.items(), key=lambda item: (-item[1], item[0]))
    if len(top) < k:
        for i, doc in enumerate(ids):
            if i not in scores and (allowed is None or doc in allowed):
                top.append((i,0.0))
                if len(top) >= k:
                    break
    return [(ids[i],score) for i,score in top]


def run(corpus, *, quick=True):
    documents = document_bytes_map(corpus)
    index = BM25Index(documents)
    postings = _postings(index)
    expected_lengths = [index.lengths[doc] for doc in index.doc_ids]
    summaries = {}
    loaded = {}
    controls = 0
    for name, front, columns in (
        ("interleaved",False,False), ("front_coded",True,False),
        ("columnar",False,True), ("front_columnar",True,True)
    ):
        start = time.perf_counter_ns()
        raw = _encode(index,postings,front=front,columns=columns)
        blob = _seal(raw)
        encode_ns = time.perf_counter_ns()-start
        start = time.perf_counter_ns()
        ids,lengths,decoded = _decode(_open(blob))
        decode_ns = time.perf_counter_ns()-start
        if ids != index.doc_ids or lengths != expected_lengths or decoded != postings:
            raise ValueError("factorized posting roundtrip mismatch")
        start = time.perf_counter_ns()
        impacts = _expand(ids,lengths,decoded)
        expand_ns = time.perf_counter_ns()-start
        damaged = bytearray(blob)
        damaged[-1] ^= 1
        try:
            _open(bytes(damaged))
        except ValueError:
            controls += 1
        else:
            raise ValueError("corrupt factorized index accepted")
        for malformed in (raw[:-1], raw+b"\x00"):
            try:
                _decode(malformed)
            except (ValueError, UnicodeDecodeError):
                controls += 1
            else:
                raise ValueError("invalid factorized index accepted")
        # Independent comparison of each expanded impact to original arithmetic.
        for term, entries in impacts.items():
            for i, impact in entries:
                doc = ids[i]
                tf = index.counts[doc][term]
                norm = 1.2*(0.25+0.75*index.lengths[doc]/index.avg)
                if impact != index.idf[term]*tf*2.2/(tf+norm):
                    raise ValueError("factorization changed floating-point impact")
        loaded[name] = (ids,impacts)
        summaries[name] = {"raw_bytes":len(raw),"serialized_bytes":len(blob),
                           "encode_ns":encode_ns,"decode_ns":decode_ns,"expand_ns":expand_ns,
                           "sha256":hashlib.sha256(blob).hexdigest()}
    # Fixed primary variant, not chosen by observing development outcomes.
    ids, impacts = loaded["front_columnar"]
    queries = [q for q in corpus.queries if q.split=="dev"][:30 if quick else 120]
    fixed_controls = [("",10,None),("unlikelyzzzzzz",10,None),("the the and",1,None),
                      ("the",len(ids)+1,None),("the",0,None),
                      ("the and",10,set(ids[::3])),("",10,set()),("",10,set(ids[::7]))]
    for name,(doc_ids, impact_table) in loaded.items():
        for query,k,allowed in fixed_controls:
            if _search(doc_ids,impact_table,query,k,allowed) != index.search(query,k,allowed):
                raise ValueError("exact rank control failed")
            controls += 1
        for q in queries:
            for allowed in (None,set(ids[::3])):
                if _search(doc_ids,impact_table,q.question,10,allowed) != index.search(q.question,10,allowed):
                    raise ValueError("exact query scoring mismatch")
    schedule = [(q,rep) for q in queries for rep in range(3)]
    random.Random(241205).shuffle(schedule)
    rows = []
    for i,(q,rep) in enumerate(schedule):
        arms = [("reference",lambda: index.search(q.question,10)),
                ("factorized",lambda: _search(ids,impacts,q.question,10))]
        if i%2:
            arms.reverse()
        elapsed, output = {}, {}
        for label,method in arms:
            start = time.perf_counter_ns()
            output[label] = method()
            elapsed[label] = time.perf_counter_ns()-start
        if output["reference"] != output["factorized"]:
            raise ValueError("paired exact retrieval failed")
        rows.append({"qid":q.qid,"rep":rep,**elapsed})
    baseline = bm25_index_bytes(documents)
    for item in summaries.values():
        item["reduction_vs_json_zstd"] = 1-item["serialized_bytes"]/baseline["zstd_bytes"]
    return {"scope":"static exact BM25 count index; in-memory expanded scoring, no I/O or update claim",
            "documents":len(ids),"terms":len(postings),
            "postings":sum(len(v) for v in postings.values()),"controls":controls,
            "queries":len(queries),"paired_runs":len(rows),"baseline_json":baseline,
            "variants":summaries,"primary":"front_columnar",
            "median_reference_ns":statistics.median(r["reference"] for r in rows),
            "median_factorized_ns":statistics.median(r["factorized"] for r in rows),
            "rows":rows}
