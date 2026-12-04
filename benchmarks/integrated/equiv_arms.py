"""Feature-equivalent arms for CDG-FB-002.

CDG, native FTS5 and the R300 gap cursor all share the *same* compressed
source-store implementation and all expose counts, exact match starts and
original source-byte spans.  FTS5 positions come from ``xInst`` offsets over
pre-tokenized text, so token identity is the corpus tokenizer's, not a second
tokenizer's.  Byte spans are persisted in a side table for the non-CDG arms so
the comparison is durable rather than relying on a hidden in-memory cache.

Historical generations and evidence receipts remain CDG-only; those capability
differences are reported instead of being imitated approximately.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Sequence

from cdg import Engine, Scope, tokenizer
from cdg.compressed_store import FrameSourceStore
from cdg import span_codec
from gap_cursor import GapCursor, encode_body

SOURCE_CONFIG = "source-config.json"


def _sqlite_bytes(path: Path) -> int:
    return sum(
        path.with_name(path.name + suffix).stat().st_size
        for suffix in ("", "-wal", "-shm")
        if path.with_name(path.name + suffix).exists()
    )


class SourceArchive:
    """One compressed source-store implementation shared by every arm."""

    def __init__(self, root: Path, *, build: bool, mode: str = "cdc", frame_size: int = 4096):
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        config_path = root / SOURCE_CONFIG
        if config_path.exists():
            config = json.loads(config_path.read_text(encoding="utf-8"))
            mode = config["mode"]
            frame_size = config["frame_size"]
        else:
            config = {"mode": mode, "frame_size": frame_size}
            config_path.write_text(json.dumps(config, sort_keys=True) + "\n", encoding="utf-8")
        self.store = FrameSourceStore(
            root / "frames", mode=mode, frame_size=frame_size, writable=build
        )
        self.root = root

    def put(self, source: bytes) -> str:
        return self.store.put(source)

    def span(self, digest: str, start: int, end: int) -> bytes:
        return self.store.get_span(digest, start, end)

    def bytes(self) -> int:
        return self.store.bytes + (self.root / SOURCE_CONFIG).stat().st_size


class SpanTable:
    """Persisted token-index to source-byte mapping for non-CDG arms."""

    def __init__(self, path: Path, *, build: bool, codec: str = span_codec.DEFAULT):
        self.path = Path(path)
        self.build = build
        config_path = self.path.with_name(self.path.name + ".codec.json")
        if config_path.exists():
            import json as _json

            codec = _json.loads(config_path.read_text(encoding="utf-8"))["codec"]
        elif build:
            import json as _json

            config_path.write_text(_json.dumps({"codec": codec}) + "\n", encoding="utf-8")
        else:
            # A table built before codec configuration existed used the
            # original varint format; never reinterpret its bytes as bitpacked.
            codec = "varint"
        if codec not in span_codec.CODECS:
            raise ValueError(f"unknown span codec {codec!r}")
        self.codec = codec
        self.config_path = config_path
        self.connection = sqlite3.connect(self.path) if self.path.exists() or build else None
        if build:
            self.connection.execute("PRAGMA journal_mode=WAL")
            self.connection.execute("CREATE TABLE spans(doc TEXT, rev TEXT, blob BLOB, PRIMARY KEY(doc,rev))")
        self._cache: dict[tuple[str, str], list[tuple[int, int]]] = {}

    def _encode(self, spans: Sequence[tuple[int, int]]) -> bytes:
        return span_codec.encode(spans, self.codec)

    def _decode(self, blob: bytes) -> list[tuple[int, int]]:
        return span_codec.decode(blob, self.codec)

    def add(self, key: tuple[str, str], source: bytes) -> None:
        spans = [(token.start, token.end) for token in tokenizer.tokenize(source)]
        self.connection.execute(
            "INSERT INTO spans VALUES (?,?,?)", (key[0], key[1], self._encode(spans))
        )

    def finish(self) -> None:
        self.connection.commit()
        self.connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def spans(self, key: tuple[str, str]) -> list[tuple[int, int]]:
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        row = self.connection.execute(
            "SELECT blob FROM spans WHERE doc=? AND rev=?", key
        ).fetchone()
        if row is None:
            raise KeyError(key)
        self._cache[key] = self._decode(bytes(row[0]))
        return self._cache[key]

    def bytes(self) -> int:
        return _sqlite_bytes(self.path) + self.config_path.stat().st_size

    def close(self) -> None:
        if self.connection is not None:
            self.connection.close()


class EquivArm:
    name = "equiv"

    def __init__(self, corpus, root: Path, *, build: bool):
        self.corpus = corpus
        self.root = Path(root) / self.name
        self.root.mkdir(parents=True, exist_ok=True)
        self.build = build
        self.by_key = {revision.key: revision for revision in corpus.revisions}
        self.active = set(corpus.active)

    def count(self, phrase: str, tokens: Sequence[str]) -> dict[tuple[str, str], int]:
        raise NotImplementedError

    def matches(self, phrase: str, tokens: Sequence[str]) -> dict[tuple[str, str], tuple[tuple[int, int], ...]]:
        raise NotImplementedError

    def read_span(self, digest: str, start: int, end: int) -> bytes:
        raise NotImplementedError

    def source_digest(self, key: tuple[str, str]) -> str:
        raise NotImplementedError

    def reset_read_stats(self) -> None:
        return None

    def read_stats(self) -> dict[str, int]:
        return {}

    def storage(self) -> dict:
        raise NotImplementedError

    def close(self) -> None:
        pass


class CDGEquivArm(EquivArm):
    name = "cdg_positional_compressed"

    def __init__(self, corpus, root: Path, *, build: bool):
        super().__init__(corpus, root, build=build)
        if build:
            self.engine = Engine(
                self.root / "engine",
                write=True,
                source_mode="cdc",
                source_frame_size=4096,
            )
            for revision in corpus.revisions:
                self.engine.add_revision(revision.document_id, revision.revision_id, revision.source)
            self.engine.commit_generation()
        else:
            self.engine = Engine(self.root / "engine", write=False)

    def count(self, phrase, tokens):
        result = self.engine.count_phrase(phrase, Scope.active())
        return {(entry.document_id, entry.revision_id): entry.count for entry in result.entries}

    def matches(self, phrase, tokens):
        out = {}
        for match in self.engine.find_matches(phrase, Scope.active()):
            out[(match.document_id, match.revision_id)] = tuple(match.byte_spans)
        return out

    def read_span(self, digest, start, end):
        return self.engine.source_span(digest, start, end)

    def source_digest(self, key):
        return self.engine.revision(*key).source_sha256

    def reset_read_stats(self):
        self.engine.reset_source_read_stats()

    def read_stats(self):
        return self.engine.source_read_stats()

    def storage(self):
        stats = self.engine.storage_stats()
        return {
            "components": dict(stats.components),
            "durable_bytes": stats.durable_bytes,
            "serialized_index_bytes": stats.serialized_index_bytes,
            "serves_spans": True,
            "historical": True,
            "receipts": True,
        }

    def close(self):
        self.engine.close()


class FTS5EquivArm(EquivArm):
    name = "fts5_spans_compressed"

    def __init__(self, corpus, root: Path, *, build: bool, span_codec_name: str = span_codec.DEFAULT):
        super().__init__(corpus, root, build=build)
        self.database = self.root / "fts.sqlite"
        self.archive = SourceArchive(self.root / "sources", build=build)
        self.spans = SpanTable(self.root / "spans.sqlite", build=build, codec=span_codec_name)
        if build:
            if self.database.exists():
                self.database.unlink()
            connection = sqlite3.connect(self.database)
            connection.enable_load_extension(True)
            connection.load_extension(str(self.extension_path()))
            connection.enable_load_extension(False)
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                "CREATE VIRTUAL TABLE fts USING fts5(body, content='', detail=full, tokenize=\"unicode61 remove_diacritics 0 tokenchars '_'\")"
            )
            connection.execute("CREATE TABLE revisions(doc TEXT, rev TEXT, digest TEXT, PRIMARY KEY(doc,rev))")
            connection.execute("CREATE TABLE active(doc TEXT, rev TEXT, PRIMARY KEY(doc,rev))")
            self.row_keys: list[tuple[str, str]] = []
            for rowid, revision in enumerate(corpus.revisions, 1):
                connection.execute(
                    "INSERT INTO fts(rowid, body) VALUES (?,?)",
                    (rowid, " ".join(revision.tokens)),
                )
                digest = self.archive.put(revision.source)
                connection.execute(
                    "INSERT INTO revisions VALUES (?,?,?)",
                    (revision.document_id, revision.revision_id, digest),
                )
                self.spans.add(revision.key, revision.source)
                self.row_keys.append(revision.key)
            connection.executemany("INSERT INTO active VALUES (?,?)", corpus.active)
            connection.commit()
            connection.execute("INSERT INTO fts(fts) VALUES('optimize')")
            connection.commit()
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.connection = connection
            self.spans.finish()
            self.by_key_rows = dict(zip(self.row_keys, range(len(self.row_keys))))
        else:
            self.connection = sqlite3.connect(self.database)
            self.connection.enable_load_extension(True)
            self.connection.load_extension(str(self.extension_path()))
            self.connection.enable_load_extension(False)
            self.row_keys = [
                (doc, rev)
                for doc, rev in self.connection.execute(
                    "SELECT doc, rev FROM revisions ORDER BY rowid"
                ).fetchall()
            ]
            self.by_key_rows = dict(zip(self.row_keys, range(len(self.row_keys))))
        self.digests = {
            (doc, rev): digest
            for doc, rev, digest in self.connection.execute("SELECT doc, rev, digest FROM revisions")
        }

    @staticmethod
    def extension_path() -> Path:
        extension = __import__("os").environ.get("CDG_FTS_EXTENSION")
        if not extension or not Path(extension).exists():
            raise RuntimeError(
                "CDG_FTS_EXTENSION is required for the native FTS5 baseline; "
                "the arm is never replaced by highlight() or a stale local build"
            )
        return Path(extension)

    def count(self, phrase, tokens):
        expression = '"' + " ".join(tokens) + '"'
        rows = self.connection.execute(
            "SELECT rowid, phrase_count(fts) FROM fts WHERE fts MATCH ?", (expression,)
        ).fetchall()
        out = {}
        for rowid, count in rows:
            if not 1 <= rowid <= len(self.row_keys):
                raise RuntimeError(f"FTS5 rowid {rowid} outside declared domain")
            key = self.row_keys[rowid - 1]
            if key in self.active and count:
                out[key] = count
        return out

    def matches(self, phrase, tokens):
        expression = '"' + " ".join(tokens) + '"'
        rows = self.connection.execute(
            "SELECT rowid, phrase_offsets(fts) FROM fts WHERE fts MATCH ?", (expression,)
        ).fetchall()
        out = {}
        for rowid, raw in rows:
            key = self.row_keys[rowid - 1]
            if key not in self.active:
                continue
            offsets = json.loads(raw)
            spans = self.spans.spans(key)
            found = []
            for _column, offset in offsets:
                end = offset + len(tokens)
                if end > len(spans):
                    raise RuntimeError("FTS5 offset outside the token mapping")
                found.append((spans[offset][0], spans[end - 1][1]))
            if found:
                out[key] = tuple(sorted(found))
        return out

    def read_span(self, digest, start, end):
        return self.archive.span(digest, start, end)

    def source_digest(self, key):
        return self.digests[key]

    def reset_read_stats(self):
        self.archive.store.reset_read_stats()

    def read_stats(self):
        store = self.archive.store
        return {
            "last_bytes_read": store.last_bytes_read,
            "last_bytes_decompressed": store.last_bytes_decompressed,
            "last_frames_read": store.last_frames_read,
            "total_bytes_read": store.total_bytes_read,
            "total_bytes_decompressed": store.total_bytes_decompressed,
            "total_frames_read": store.total_frames_read,
        }

    def storage(self):
        components = {
            "sqlite": _sqlite_bytes(self.database),
            "spans_sqlite": self.spans.bytes(),
            "sources": self.archive.bytes(),
        }
        return {
            "components": components,
            "durable_bytes": sum(components.values()),
            "serialized_index_bytes": components["sqlite"] + components["spans_sqlite"],
            "serves_spans": True,
            "historical": False,
            "receipts": False,
        }

    def close(self):
        self.connection.close()
        self.spans.close()


class GapEquivArm(EquivArm):
    name = "r300_gap_compressed"

    def __init__(self, corpus, root: Path, *, build: bool, span_codec_name: str = span_codec.DEFAULT):
        super().__init__(corpus, root, build=build)
        self.database = self.root / "spans.sqlite"
        self.archive = SourceArchive(self.root / "sources", build=build)
        self.spans = SpanTable(self.database, build=build, codec=span_codec_name)
        if build:
            self.bodies = {}
            self.version_keys = {}
            self.digests = {}
            for document_id in dict.fromkeys(revision.document_id for revision in corpus.revisions):
                revisions = [revision for revision in corpus.revisions if revision.document_id == document_id]
                body = encode_body([revision.tokens for revision in revisions])
                path = self.root / f"{hashlib.sha256(document_id.encode()).hexdigest()[:16]}.gap"
                path.write_bytes(body)
                self.bodies[document_id] = GapCursor(body, [len(revision.tokens) for revision in revisions])
                self.version_keys[document_id] = [revision.key for revision in revisions]
                for revision in revisions:
                    self.digests[revision.key] = self.archive.put(revision.source)
                    self.spans.add(revision.key, revision.source)
            self.spans.finish()
            self.by_key = {revision.key: revision for revision in corpus.revisions}
        else:
            self.bodies = {}
            self.version_keys = {}
            self.digests = {}
            manifest_path = self.root / "gap-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            for entry in manifest["documents"]:
                body = (self.root / entry["file"]).read_bytes()
                self.bodies[entry["document"]] = GapCursor(body, entry["lengths"])
                self.version_keys[entry["document"]] = [tuple(key) for key in entry["keys"]]
            self.digests = {(doc, rev): digest for doc, rev, digest in manifest["digests"]}

    def finish(self) -> None:
        documents = []
        for document_id, cursor in self.bodies.items():
            path = self.root / f"{hashlib.sha256(document_id.encode()).hexdigest()[:16]}.gap"
            documents.append(
                {
                    "document": document_id,
                    "file": path.name,
                    "lengths": list(cursor.lengths),
                    "keys": [list(key) for key in self.version_keys[document_id]],
                }
            )
        payload = {
            "documents": documents,
            "digests": [[doc, rev, digest] for (doc, rev), digest in sorted(self.digests.items())],
        }
        (self.root / "gap-manifest.json").write_text(
            json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8"
        )

    def count(self, phrase, tokens):
        out = {}
        for document_id, cursor in self.bodies.items():
            counts = cursor.counts(tuple(tokens))
            for index, count in enumerate(counts):
                key = self.version_keys[document_id][index]
                if count and key in self.active:
                    out[key] = count
        return out

    def matches(self, phrase, tokens):
        out = {}
        for document_id, cursor in self.bodies.items():
            starts = cursor.starts(tuple(tokens))
            for index, positions in enumerate(starts):
                key = self.version_keys[document_id][index]
                if key not in self.active or not positions:
                    continue
                spans = self.spans.spans(key)
                found = []
                for start in positions:
                    end = start + len(tokens)
                    found.append((spans[start][0], spans[end - 1][1]))
                out[key] = tuple(sorted(found))
        return out

    def read_span(self, digest, start, end):
        return self.archive.span(digest, start, end)

    def source_digest(self, key):
        return self.digests[key]

    def reset_read_stats(self):
        self.archive.store.reset_read_stats()

    def read_stats(self):
        store = self.archive.store
        return {
            "last_bytes_read": store.last_bytes_read,
            "last_bytes_decompressed": store.last_bytes_decompressed,
            "last_frames_read": store.last_frames_read,
            "total_bytes_read": store.total_bytes_read,
            "total_bytes_decompressed": store.total_bytes_decompressed,
            "total_frames_read": store.total_frames_read,
        }

    def storage(self):
        components = {
            "gap_bodies": sum(path.stat().st_size for path in self.root.glob("*.gap")),
            "spans_sqlite": self.spans.bytes(),
            "sources": self.archive.bytes(),
            "manifest": (self.root / "gap-manifest.json").stat().st_size,
        }
        return {
            "components": components,
            "durable_bytes": sum(components.values()),
            "serialized_index_bytes": components["gap_bodies"] + components["spans_sqlite"],
            "serves_spans": True,
            "historical": False,
            "receipts": False,
        }

    def close(self):
        self.spans.close()


ARM_CLASSES = {
    "cdg": CDGEquivArm,
    "fts5": FTS5EquivArm,
    "gap": GapEquivArm,
}


def open_arm(name: str, corpus, root: Path, *, build: bool, span_codec_name: str = span_codec.DEFAULT):
    if name == "cdg":
        arm = ARM_CLASSES[name](corpus, root, build=build)
    else:
        arm = ARM_CLASSES[name](corpus, root, build=build, span_codec_name=span_codec_name)
    if isinstance(arm, GapEquivArm) and build:
        arm.finish()
    return arm
