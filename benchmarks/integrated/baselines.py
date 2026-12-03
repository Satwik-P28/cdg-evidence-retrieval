"""Independent baseline arms for the integrated comparison.

Each arm implements the same observable operation: exact active-set phrase
counts per revision, with overlapping occurrences, using the corpus's token
identity.  Feature differences are explicit rather than hidden:

* ``plain_positional``, ``fts5_native``, ``r300_gap``, ``git_pack``,
  ``zstd_archive`` and ``brute`` retrieve or retokenize source bytes for each
  query; only ``cdg_*`` has persisted token spans.
* ``fts5_native`` requires the native ``xInstCount`` extension.  Without it the
  arm refuses to build instead of substituting ``highlight()``.
* ``git_pack`` measures a real repository: one commit per revision, a full
  repack, and ``git cat-file blob`` per active revision per query.

No expected answer is taken from the candidate: every arm's output is checked
against :mod:`cdg.oracle` by the runner before a timing is recorded.
"""

from __future__ import annotations

import hashlib
import json
import lzma
import shutil
import sqlite3
import subprocess
from bisect import bisect_left
from pathlib import Path
from typing import Any, Sequence

from cdg import tokenizer
import cdg.oracle as oracle

try:  # optional; the arm records which codec was actually used
    import zstandard as _zstandard
except ImportError:  # pragma: no cover - environment dependent
    _zstandard = None

from gap_cursor import encode_body
from gap_cursor import GapCursor

FTS_TOKENIZE = "unicode61 tokenchars '_'"


class BaselineError(RuntimeError):
    """The arm cannot run in this environment; it is reported, never replaced."""


def _dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def _sqlite_bytes(path: Path) -> int:
    return sum(
        path.with_name(path.name + suffix).stat().st_size
        for suffix in ("", "-wal", "-shm")
        if path.with_name(path.name + suffix).exists()
    )


def _counts_from_positions(positions: dict[str, dict[tuple[str, str], list[int]]], tokens: Sequence[str]):
    keys = set(positions[tokens[0]])
    for token in tokens[1:]:
        keys &= set(positions[token])
        if not keys:
            return {}
    out: dict[tuple[str, str], int] = {}
    for key in keys:
        lists = [positions[token][key] for token in tokens]
        pivot = min(range(len(lists)), key=lambda index: len(lists[index]))
        others = [(index - pivot, lists[index]) for index in range(len(lists)) if index != pivot]
        count = 0
        for position in lists[pivot]:
            for shift, other in others:
                found = bisect_left(other, position + shift)
                if found == len(other) or other[found] != position + shift:
                    break
            else:
                count += 1
        if count:
            out[key] = count
    return out


class Arm:
    name = "arm"

    def __init__(self, corpus, root: Path):
        self.corpus = corpus
        self.root = Path(root) / self.name
        self.root.mkdir(parents=True, exist_ok=True)

    def build(self) -> None:
        raise NotImplementedError

    def count(self, phrase: str, tokens: Sequence[str]) -> dict[tuple[str, str], int]:
        raise NotImplementedError

    def storage(self) -> dict[str, Any]:
        raise NotImplementedError

    def close(self) -> None:
        pass


class CDGArm(Arm):
    name = "cdg_positional"
    shared = False
    frame_block_size = 0

    def build(self) -> None:
        from cdg import Engine

        self.engine = Engine(
            self.root / "engine",
            write=True,
            shared_index=self.shared,
            frame_block_size=self.frame_block_size,
        )
        for revision in self.corpus.revisions:
            self.engine.add_revision(revision.document_id, revision.revision_id, revision.source)
        self.engine.commit_generation()

    def count(self, phrase: str, tokens: Sequence[str]):
        from cdg import Scope

        result = self.engine.count_phrase(
            phrase, Scope.active(), strategy="shared" if self.shared else "positional"
        )
        return {(entry.document_id, entry.revision_id): entry.count for entry in result.entries}

    def storage(self):
        stats = self.engine.storage_stats()
        return {
            "components": dict(stats.components),
            "durable_bytes": stats.durable_bytes,
            "serialized_index_bytes": stats.serialized_index_bytes,
            "resident_bytes_estimate": stats.resident_bytes,
        }

    def close(self) -> None:
        self.engine.close()


class CDGSharedArm(CDGArm):
    name = "cdg_shared"
    shared = True


class CDGCheckpointArm(CDGArm):
    """Positional frames with 32-position block checkpoints."""

    name = "cdg_checkpoint"
    frame_block_size = 32


class SharedCompactArm(Arm):
    """Representation-level shared index: reference postings + exact corrections.

    Non-reference revisions persist only their alignment and local token ids;
    the reference persists one positional frame.  Counts are exact and are
    checked against the oracle, but this arm deliberately does not serve
    source-byte spans (``cdg_*`` engine arms do).  It exists to test the storage
    hypothesis without the engine's additive full-frame copy.
    """

    name = "cdg_shared_compact"

    def build(self) -> None:
        from collections import defaultdict

        from cdg.postings import encode_frame, encode_vocab
        from cdg.temporal import SharedIndex

        self.vocabulary: list[str] = []
        self.vocab_index: dict[str, int] = {}
        index = self.vocab_index

        def intern(tokens) -> list[int]:
            out = []
            for token in tokens:
                token_id = index.get(token)
                if token_id is None:
                    token_id = len(self.vocabulary)
                    self.vocabulary.append(token)
                    index[token] = token_id
                out.append(token_id)
            return out

        self.documents: dict[str, dict] = {}
        self.shared: dict[tuple[str, str], SharedIndex] = {}
        for document_id in dict.fromkeys(revision.document_id for revision in self.corpus.revisions):
            revisions = [revision for revision in self.corpus.revisions if revision.document_id == document_id]
            reference = revisions[0]
            reference_ids = intern(reference.tokens)
            positions: dict[int, list[int]] = defaultdict(list)
            for position, token_id in enumerate(reference_ids):
                positions[token_id].append(position)
            tokens = tokenizer.tokenize(reference.source)
            spans = [(token.start, token.end) for token in tokens]
            blob = encode_frame(
                {token_id: tuple(values) for token_id, values in positions.items()},
                spans,
                len(reference_ids),
            )
            path = self.root / f"ref-{hashlib.sha256(document_id.encode()).hexdigest()[:16]}.bin"
            path.write_bytes(blob)
            self.documents[document_id] = {
                "reference": reference.key,
                "reference_ids": tuple(reference_ids),
                "positions": {token_id: tuple(values) for token_id, values in positions.items()},
                "shared": [],
            }
            for revision in revisions[1:]:
                revision_ids = intern(revision.tokens)
                package = SharedIndex.build(reference_ids, revision_ids)
                payload = package.encode()
                (self.root / f"shared-{hashlib.sha256('/'.join(revision.key).encode()).hexdigest()[:16]}.bin").write_bytes(payload)
                self.shared[revision.key] = package
                self.documents[document_id]["shared"].append(revision.key)
        (self.root / "vocab.bin").write_bytes(encode_vocab(self.vocabulary))
        self.pack, self.manifest = _write_source_pack(self.root, self.corpus.revisions)
        self.filter_active = set(self.corpus.active)

    def _occurrences(self, positions, phrase_ids):
        lists = [positions.get(token_id) for token_id in phrase_ids]
        if any(not values for values in lists):
            return []
        if len(lists) == 1:
            return list(lists[0])
        pivot = min(range(len(lists)), key=lambda index: len(lists[index]))
        others = [(index - pivot, lists[index]) for index in range(len(lists)) if index != pivot]
        starts = []
        for position in lists[pivot]:
            for shift, other in others:
                found = bisect_left(other, position + shift)
                if found == len(other) or other[found] != position + shift:
                    break
            else:
                starts.append(position - pivot)
        return starts

    def count(self, phrase: str, tokens: Sequence[str]):
        phrase_ids = tuple(self.vocab_index.get(token, -1) for token in tokens)
        out: dict[tuple[str, str], int] = {}
        if any(token_id < 0 for token_id in phrase_ids):
            return out
        for document_id, state in self.documents.items():
            occurrences = self._occurrences(state["positions"], phrase_ids)
            reference_key = state["reference"]
            if reference_key in self.filter_active and occurrences:
                out[reference_key] = len(occurrences)
            for key in state["shared"]:
                if key not in self.filter_active:
                    continue
                count = self.shared[key].count(phrase_ids, occurrences, state["reference_ids"])
                if count:
                    out[key] = count
        return out

    def storage(self):
        components = {
            "reference_frames": sum(item.stat().st_size for item in self.root.glob("ref-*.bin")),
            "shared_indexes": sum(item.stat().st_size for item in self.root.glob("shared-*.bin")),
            "vocabulary": (self.root / "vocab.bin").stat().st_size,
            "source_pack": self.pack.stat().st_size,
            "manifest": (self.root / "manifest.json").stat().st_size,
        }
        return {
            "components": components,
            "durable_bytes": sum(components.values()),
            "serialized_index_bytes": components["reference_frames"]
            + components["shared_indexes"]
            + components["vocabulary"],
            "serves_spans": False,
        }


class PlainPositionalArm(Arm):
    name = "plain_positional"

    def build(self) -> None:
        self.path = self.root / "plain.sqlite"
        if self.path.exists():
            self.path.unlink()
        connection = sqlite3.connect(self.path)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute(
            "CREATE TABLE revisions(doc TEXT, rev TEXT, seq INT, source BLOB, PRIMARY KEY(doc, rev))"
        )
        connection.execute("CREATE TABLE active(doc TEXT, rev TEXT, PRIMARY KEY(doc, rev))")
        connection.execute("CREATE TABLE postings(token TEXT, doc TEXT, rev TEXT, pos INT)")
        for sequence, revision in enumerate(self.corpus.revisions):
            connection.execute(
                "INSERT INTO revisions VALUES (?,?,?,?)",
                (revision.document_id, revision.revision_id, sequence, revision.source),
            )
            connection.executemany(
                "INSERT INTO postings VALUES (?,?,?,?)",
                [
                    (token, revision.document_id, revision.revision_id, position)
                    for position, token in enumerate(revision.tokens)
                ],
            )
        connection.executemany("INSERT INTO active VALUES (?,?)", self.corpus.active)
        connection.execute("CREATE INDEX postings_key ON postings(token, doc, rev, pos)")
        connection.commit()
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.connection = connection

    def count(self, phrase: str, tokens: Sequence[str]):
        positions: dict[str, dict[tuple[str, str], list[int]]] = {}
        for token in set(tokens):
            rows = self.connection.execute(
                "SELECT p.doc, p.rev, p.pos FROM postings p JOIN active a ON p.doc = a.doc AND p.rev = a.rev "
                "WHERE p.token = ? ORDER BY p.doc, p.rev, p.pos",
                (token,),
            ).fetchall()
            per_key: dict[tuple[str, str], list[int]] = {}
            for document_id, revision_id, position in rows:
                per_key.setdefault((document_id, revision_id), []).append(position)
            if not per_key:
                return {}
            positions[token] = per_key
        return _counts_from_positions(positions, tokens)

    def storage(self):
        return {
            "components": {"sqlite": _sqlite_bytes(self.path)},
            "durable_bytes": _sqlite_bytes(self.path),
            "serialized_index_bytes": None,
        }

    def close(self) -> None:
        self.connection.close()


class Fts5Arm(Arm):
    name = "fts5_native"

    def __init__(self, corpus, root: Path, extension: Path | None):
        super().__init__(corpus, root)
        self.extension = extension

    def build(self) -> None:
        if self.extension is None or not Path(self.extension).exists():
            raise BaselineError(
                "native FTS5 xInstCount extension not built; set CDG_FTS_EXTENSION "
                "or SQLITE3EXT_INCLUDE to a header directory and rebuild"
            )
        self.path = self.root / "fts5.sqlite"
        if self.path.exists():
            self.path.unlink()
        connection = sqlite3.connect(self.path)
        connection.enable_load_extension(True)
        connection.load_extension(str(self.extension))
        connection.enable_load_extension(False)
        connection.execute(
            "CREATE VIRTUAL TABLE fts USING fts5(body, content='', detail=full, tokenize=\"%s\")"
            % FTS_TOKENIZE
        )
        connection.execute("CREATE TABLE sources(doc TEXT, rev TEXT, source BLOB, PRIMARY KEY(doc, rev))")
        connection.execute("CREATE TABLE active(doc TEXT, rev TEXT, PRIMARY KEY(doc, rev))")
        self.row_keys: list[tuple[str, str]] = []
        for rowid, revision in enumerate(self.corpus.revisions, 1):
            connection.execute(
                "INSERT INTO fts(rowid, body) VALUES (?,?)",
                (rowid, " ".join(revision.tokens)),
            )
            connection.execute(
                "INSERT INTO sources VALUES (?,?,?)",
                (revision.document_id, revision.revision_id, revision.source),
            )
            self.row_keys.append(revision.key)
        connection.executemany("INSERT INTO active VALUES (?,?)", self.corpus.active)
        connection.commit()
        connection.execute("INSERT INTO fts(fts) VALUES('optimize')")
        connection.commit()
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.active = set(self.corpus.active)
        self.connection = connection

    def count(self, phrase: str, tokens: Sequence[str]):
        expression = '"' + " ".join(tokens) + '"'
        rows = self.connection.execute(
            "SELECT rowid, phrase_count(fts) FROM fts WHERE fts MATCH ?", (expression,)
        ).fetchall()
        out: dict[tuple[str, str], int] = {}
        for rowid, count in rows:
            if not 1 <= rowid <= len(self.row_keys):
                raise BaselineError(f"FTS5 rowid {rowid} outside the declared domain")
            key = self.row_keys[rowid - 1]
            if key in self.active and count:
                out[key] = count
        return out

    def storage(self):
        return {
            "components": {"sqlite": _sqlite_bytes(self.path)},
            "durable_bytes": _sqlite_bytes(self.path),
            "serialized_index_bytes": None,
            "tokenizer": FTS_TOKENIZE,
        }

    def close(self) -> None:
        self.connection.close()


class R300GapArm(Arm):
    name = "r300_gap"

    def build(self) -> None:
        self.bodies: dict[str, GapCursor] = {}
        self.version_keys: dict[str, list[tuple[str, str]]] = {}
        for document_id in dict.fromkeys(revision.document_id for revision in self.corpus.revisions):
            revisions = [revision for revision in self.corpus.revisions if revision.document_id == document_id]
            body = encode_body([revision.tokens for revision in revisions])
            cursor = GapCursor(body, [len(revision.tokens) for revision in revisions])
            (self.root / f"{hashlib.sha256(document_id.encode()).hexdigest()[:16]}.gap").write_bytes(body)
            self.bodies[document_id] = cursor
            self.version_keys[document_id] = [revision.key for revision in revisions]
        self.pack, self.manifest = _write_source_pack(self.root, self.corpus.revisions)

    def count(self, phrase: str, tokens: Sequence[str]):
        active = set(self.corpus.active)
        out: dict[tuple[str, str], int] = {}
        for document_id, cursor in self.bodies.items():
            counts = cursor.counts(tuple(tokens))
            for index, count in enumerate(counts):
                key = self.version_keys[document_id][index]
                if count and key in active:
                    out[key] = count
        return out

    def storage(self):
        components = {
            "gap_bodies": sum(item.stat().st_size for item in self.root.glob("*.gap")),
            "source_pack": self.pack.stat().st_size,
            "manifest": (self.root / "manifest.json").stat().st_size,
        }
        return {"components": components, "durable_bytes": sum(components.values()), "serialized_index_bytes": None}


class GitPackArm(Arm):
    name = "git_pack"

    def build(self) -> None:
        repository = self.root / "repo"
        if repository.exists():
            shutil.rmtree(repository)
        subprocess.run(["git", "init", "-q", "-b", "main", str(repository)], check=True)
        for key, value in (("user.email", "cdg@example.invalid"), ("user.name", "CDG benchmark")):
            subprocess.run(["git", "-C", str(repository), "config", key, value], check=True)
        self.blobs: dict[tuple[str, str], str] = {}
        for sequence, revision in enumerate(self.corpus.revisions):
            name = f"{sequence:04d}.txt"
            (repository / name).write_bytes(revision.source)
            subprocess.run(["git", "-C", str(repository), "add", name], check=True)
            subprocess.run(
                ["git", "-C", str(repository), "commit", "-q", "-m", f"{revision.document_id}/{revision.revision_id}"],
                check=True,
            )
            blob = subprocess.run(
                ["git", "-C", str(repository), "rev-parse", f"HEAD:{name}"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            self.blobs[revision.key] = blob
        subprocess.run(["git", "-C", str(repository), "repack", "-adq"], check=True)
        subprocess.run(["git", "-C", str(repository), "prune"], check=True)
        for item in repository.iterdir():
            if item.name != ".git":
                item.unlink()
        self.repository = repository

    def count(self, phrase: str, tokens: Sequence[str]):
        out: dict[tuple[str, str], int] = {}
        for key in self.corpus.active:
            blob = subprocess.run(
                ["git", "-C", str(self.repository), "cat-file", "blob", self.blobs[key]],
                check=True,
                capture_output=True,
            ).stdout
            count = oracle.count_occurrences(tokenizer.token_texts(blob), tuple(tokens))
            if count:
                out[key] = count
        return out

    def storage(self):
        size = _dir_bytes(self.repository / ".git")
        return {"components": {"git_dir": size}, "durable_bytes": size, "serialized_index_bytes": None}


class ZstdArm(Arm):
    name = "zstd_archive"

    def build(self) -> None:
        self.codec = "zstandard" if _zstandard is not None else "lzma"
        self.entries = []
        archive = self.root / "archive"
        archive.mkdir(exist_ok=True)
        for sequence, revision in enumerate(self.corpus.revisions):
            name = f"{sequence:04d}.bin"
            if _zstandard is not None:
                payload = _zstandard.ZstdCompressor(level=19).compress(revision.source)
            else:
                payload = lzma.compress(revision.source, preset=6)
            (archive / name).write_bytes(payload)
            self.entries.append(
                {
                    "doc": revision.document_id,
                    "rev": revision.revision_id,
                    "file": name,
                    "sha256": revision.digest,
                    "source_bytes": len(revision.source),
                    "payload_bytes": len(payload),
                }
            )
        (self.root / "manifest.json").write_text(
            json.dumps({"codec": self.codec, "entries": self.entries}, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        self.archive = archive
        self.by_key = {(entry["doc"], entry["rev"]): entry for entry in self.entries}

    def count(self, phrase: str, tokens: Sequence[str]):
        out: dict[tuple[str, str], int] = {}
        for key in self.corpus.active:
            payload = (self.archive / self.by_key[key]["file"]).read_bytes()
            if _zstandard is not None:
                source = _zstandard.ZstdDecompressor().decompress(payload)
            else:
                source = lzma.decompress(payload)
            count = oracle.count_occurrences(tokenizer.token_texts(source), tuple(tokens))
            if count:
                out[key] = count
        return out

    def storage(self):
        components = {
            "archive": _dir_bytes(self.archive),
            "manifest": (self.root / "manifest.json").stat().st_size,
        }
        return {
            "components": components,
            "durable_bytes": sum(components.values()),
            "serialized_index_bytes": None,
            "codec": self.codec,
        }


class BruteArm(Arm):
    name = "brute"

    def build(self) -> None:
        self.pack, self.manifest = _write_source_pack(self.root, self.corpus.revisions)
        self.by_key = {(entry["doc"], entry["rev"]): entry for entry in self.manifest}

    def count(self, phrase: str, tokens: Sequence[str]):
        out: dict[tuple[str, str], int] = {}
        raw = self.pack.read_bytes()
        for key in self.corpus.active:
            entry = self.by_key[key]
            source = raw[entry["offset"] : entry["offset"] + entry["length"]]
            count = oracle.count_occurrences(tokenizer.token_texts(source), tuple(tokens))
            if count:
                out[key] = count
        return out

    def storage(self):
        components = {
            "source_pack": self.pack.stat().st_size,
            "manifest": (self.root / "manifest.json").stat().st_size,
        }
        return {"components": components, "durable_bytes": sum(components.values()), "serialized_index_bytes": None}


def _write_source_pack(root: Path, revisions) -> tuple[Path, list[dict]]:
    root.mkdir(parents=True, exist_ok=True)
    pack = root / "sources.pack"
    manifest = []
    with open(pack, "wb") as handle:
        offset = 0
        for revision in revisions:
            handle.write(revision.source)
            manifest.append(
                {
                    "doc": revision.document_id,
                    "rev": revision.revision_id,
                    "offset": offset,
                    "length": len(revision.source),
                    "sha256": revision.digest,
                }
            )
            offset += len(revision.source)
    (root / "manifest.json").write_text(
        json.dumps({"entries": manifest}, sort_keys=True) + "\n", encoding="utf-8"
    )
    return pack, manifest


def build_arm(name: str, corpus, root: Path, extension: Path | None = None) -> Arm:
    arms = {
        "cdg_positional": lambda: CDGArm(corpus, root),
        "cdg_shared": lambda: CDGSharedArm(corpus, root),
        "cdg_checkpoint": lambda: CDGCheckpointArm(corpus, root),
        "cdg_shared_compact": lambda: SharedCompactArm(corpus, root),
        "plain_positional": lambda: PlainPositionalArm(corpus, root),
        "fts5_native": lambda: Fts5Arm(corpus, root, extension),
        "r300_gap": lambda: R300GapArm(corpus, root),
        "git_pack": lambda: GitPackArm(corpus, root),
        "zstd_archive": lambda: ZstdArm(corpus, root),
        "brute": lambda: BruteArm(corpus, root),
    }
    try:
        factory = arms[name]
    except KeyError as exc:
        raise ValueError(f"unknown arm {name!r}") from exc
    return factory()


ARM_NAMES = (
    "cdg_positional",
    "cdg_shared",
    "cdg_checkpoint",
    "cdg_shared_compact",
    "plain_positional",
    "fts5_native",
    "r300_gap",
    "git_pack",
    "zstd_archive",
    "brute",
)
