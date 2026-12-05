"""Bounded, independently decodable codec portfolio; development only.

Same source-only archive format and integrity checks for all arms. This is
not the complete HECG store, and excludes the common retrieval index, titles,
versions and other application metadata. No trained dictionaries or queries
are used to choose codecs. Every record is charged in storage and acquisition.
"""
from __future__ import annotations

import bz2
import hashlib
import lzma
import statistics
import struct
import time
import zlib

import zstandard as zstd

from common import BM25Index, document_bytes_map

MAGIC = b"CP01"
HEADER = struct.Struct(">4sI")
RECORD = struct.Struct(">32s32sQIIB")
NAMES = ("zstd3", "zstd19", "zstd22", "zlib9", "bz2_9", "xz0", "xz3")
ZSTD_ENCODERS = {name: zstd.ZstdCompressor(level=level, write_checksum=True,
                                         write_content_size=True)
                 for name, level in (("zstd3", 3), ("zstd19", 19), ("zstd22", 22))}
ZSTD_DECODER = zstd.ZstdDecompressor()


def _encode(name, source):
    if name in ZSTD_ENCODERS:
        return ZSTD_ENCODERS[name].compress(source)
    if name == "zlib9":
        return zlib.compress(source, 9)
    if name == "bz2_9":
        return bz2.compress(source, compresslevel=9)
    if name in ("xz0", "xz3"):
        return lzma.compress(source, format=lzma.FORMAT_XZ, preset=int(name[-1]),
                             check=lzma.CHECK_CRC64)
    raise ValueError("unknown codec")


def _decode(name, payload, raw_length):
    if name in ZSTD_ENCODERS:
        return ZSTD_DECODER.decompress(payload, max_output_size=raw_length,
                                       allow_extra_data=False)
    if name == "zlib9":
        decoder = zlib.decompressobj()
        raw = decoder.decompress(payload, raw_length+1)
        if not decoder.eof or decoder.unconsumed_tail or decoder.unused_data:
            raise ValueError("incomplete or trailing deflate data")
        return raw
    if name == "bz2_9":
        decoder = bz2.BZ2Decompressor()
        raw = decoder.decompress(payload, max_length=raw_length+1)
        if not decoder.eof or decoder.unused_data:
            raise ValueError("incomplete or trailing bzip2 data")
        return raw
    if name in ("xz0", "xz3"):
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=128*1024*1024)
        raw = decoder.decompress(payload, max_length=raw_length+1)
        if not decoder.eof or decoder.unused_data:
            raise ValueError("incomplete or trailing XZ data")
        return raw
    raise ValueError("unknown codec")


def _pack(documents, payloads):
    out = bytearray(HEADER.pack(MAGIC, len(documents)))
    offset = HEADER.size + len(documents)*RECORD.size
    body = bytearray()
    for key in sorted(documents):
        name, payload = payloads[key]
        raw = documents[key]
        if hashlib.sha256(raw).hexdigest() != key:
            raise ValueError("source digest mismatch")
        out += RECORD.pack(bytes.fromhex(key), hashlib.sha256(payload).digest(),
                           offset, len(raw), len(payload), NAMES.index(name))
        body += payload
        offset += len(payload)
    return bytes(out + body)


class Archive:
    def __init__(self, blob):
        self.blob = blob
        magic, count = HEADER.unpack_from(blob)
        if magic != MAGIC or HEADER.size + count*RECORD.size > len(blob):
            raise ValueError("invalid archive header")
        offset = HEADER.size + count*RECORD.size
        self.records = {}
        previous = b""
        for i in range(count):
            digest, packed_hash, start, raw_length, size, codec = RECORD.unpack_from(
                blob, HEADER.size+i*RECORD.size)
            if (digest <= previous or start != offset or start+size > len(blob)
                    or codec >= len(NAMES)):
                raise ValueError("invalid record ordering or bounds")
            previous = digest
            self.records[digest.hex()] = (packed_hash, start, raw_length, size, codec)
            offset += size
        if offset != len(blob):
            raise ValueError("trailing archive data")

    def get(self, key):
        packed_hash, start, raw_length, size, codec = self.records[key]
        payload = self.blob[start:start+size]
        if hashlib.sha256(payload).digest() != packed_hash:
            raise ValueError("payload hash mismatch")
        raw = _decode(NAMES[codec], payload, raw_length)
        if len(raw) != raw_length or hashlib.sha256(raw).hexdigest() != key:
            raise ValueError("source hash mismatch")
        return raw

    def cost(self, ids):
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate requested sources")
        return sum(RECORD.size + self.records[key][3] for key in ids)


def run(corpus, *, quick=True):
    documents = document_bytes_map(corpus)
    if not documents:
        raise ValueError("empty codec corpus")
    encoded = {name: {} for name in NAMES}
    encoding_ns = {}
    for name in NAMES:
        start = time.perf_counter_ns()
        encoded[name] = {key: _encode(name, raw) for key, raw in sorted(documents.items())}
        encoding_ns[name] = time.perf_counter_ns()-start
    chosen = {}
    for key in documents:
        # Exact per-record storage optimum for the fixed-size common directory.
        # Prefer zstd19 on ties. No query-derived fitting or tuning.
        name = min(NAMES, key=lambda name: (len(encoded[name][key]), name != "zstd19", name))
        chosen[key] = (name, encoded[name][key])
    options = {name: {key: (name, payload) for key, payload in values.items()}
               for name, values in encoded.items()}
    options["portfolio"] = chosen
    archives = {}
    summary = {}
    for name, values in options.items():
        start = time.perf_counter_ns()
        blob = _pack(documents, values)
        archive = Archive(blob)
        build_ns = time.perf_counter_ns()-start
        start = time.perf_counter_ns()
        for key, raw in documents.items():
            if archive.get(key) != raw:
                raise ValueError("archive reconstruction mismatch")
        verify_ns = time.perf_counter_ns()-start
        key = min(documents)
        _, pos, _, size, _ = archive.records[key]
        if size < 1:
            raise ValueError("unexpected empty codec frame")
        damaged = bytearray(blob)
        damaged[pos+size//2] ^= 1
        try:
            Archive(bytes(damaged)).get(key)
        except (ValueError, zstd.ZstdError, zlib.error, OSError, EOFError, lzma.LZMAError):
            pass
        else:
            raise ValueError("corrupted payload accepted")
        archives[name] = archive
        summary[name] = {
            "serialized_bytes": len(blob), "directory_bytes": HEADER.size+len(documents)*RECORD.size,
            "payload_bytes": sum(len(payload) for _,payload in values.values()),
            "encoding_ns": sum(encoding_ns.values()) if name=="portfolio" else encoding_ns[name],
            "pack_and_parse_ns": build_ns, "verify_all_ns": verify_ns,
            "sha256": hashlib.sha256(blob).hexdigest(),
            "verified_documents": len(documents), "corruption_controls": 1,
            "codec_counts": {codec: sum(n==codec for n,_ in values.values()) for codec in NAMES},
        }
    if summary["portfolio"]["serialized_bytes"] > min(summary[name]["serialized_bytes"] for name in NAMES):
        raise ValueError("portfolio violates fixed-format storage optimum")
    index = BM25Index(documents)
    queries = [q for q in corpus.queries if q.split=="dev"]
    if quick:
        queries = queries[:30]
    if not queries:
        raise ValueError("missing development queries")
    rows = []
    arm_names = list(archives)
    for qi,q in enumerate(queries):
        ids = [key for key,_ in index.search(q.question,k=10)]
        costs = {name: archive.cost(ids) for name,archive in archives.items()}
        if costs["portfolio"] > min(costs[name] for name in NAMES):
            raise ValueError("portfolio acquisition dominance failed")
        timing = {name: [] for name in arm_names}
        for rep in range(3):
            shift = (qi+rep)%len(arm_names)
            order = arm_names[shift:]+arm_names[:shift]
            for name in order:
                start = time.perf_counter_ns()
                actual = [archives[name].get(key) for key in ids]
                elapsed = time.perf_counter_ns()-start
                if actual != [documents[key] for key in ids]:
                    raise ValueError("fixed-query reconstruction mismatch")
                timing[name].append(elapsed)
        rows.append({"qid":q.qid,"selected":ids,"logical_bytes":costs,
                     "verified_decode_ns":timing})
    for name, item in summary.items():
        item["mean_acquisition_bytes"] = statistics.mean(r["logical_bytes"][name] for r in rows)
        item["median_acquisition_bytes"] = statistics.median(r["logical_bytes"][name] for r in rows)
        item["median_verified_decode_ns"] = statistics.median(t for r in rows for t in r["verified_decode_ns"][name])
        item["worse_acquisition_queries_vs_zstd19"] = sum(
            r["logical_bytes"][name]>r["logical_bytes"]["zstd19"] for r in rows)
        item["storage_reduction_vs_zstd19"] = 1-item["serialized_bytes"]/summary["zstd19"]["serialized_bytes"]
        item["acquisition_reduction_vs_zstd19"] = 1-item["mean_acquisition_bytes"]/summary["zstd19"]["mean_acquisition_bytes"] if name!="zstd19" and "mean_acquisition_bytes" in summary["zstd19"] else 0
    # Compute after all means exist (including preceding zstd3).
    for item in summary.values():
        item["acquisition_reduction_vs_zstd19"] = 1-item["mean_acquisition_bytes"]/summary["zstd19"]["mean_acquisition_bytes"]
    return {"scope":"source-only common format, no common retrieval index; exact fixed top-10 development requests; in-memory verified decode, not device I/O",
            "documents":len(documents),"queries":len(rows),"paired_repetitions":3,
            "summary":summary,"rows":rows}
