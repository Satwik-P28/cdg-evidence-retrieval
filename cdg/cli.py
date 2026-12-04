"""Command-line interface: build, query, matches, verify, stats, demo."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .engine import Engine
from .errors import CDGError, InvalidQuery
from .model import Scope
from . import tokenizer

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "demo.jsonl"


def _scope(args: argparse.Namespace) -> Scope:
    if args.scope == "active":
        return Scope.active(args.generation)
    if args.scope == "all-history":
        return Scope.all_history(args.generation)
    if args.scope == "range":
        if args.start is None or args.end is None:
            raise InvalidQuery("--scope range requires --start and --end")
        return Scope.revision_range(args.start, args.end)
    raise InvalidQuery(f"unknown scope {args.scope!r}")


def _require_existing_root(root: str) -> None:
    """Queries must not silently create an empty engine for a mistyped path."""
    if not Path(root).exists():
        raise InvalidQuery(f"engine directory not found: {root}")


def _ingest(engine: Engine, path: Path) -> int:
    if not path.exists():
        raise InvalidQuery(f"fixture not found: {path}")
    imported = 0
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise InvalidQuery(f"{path}:{number}: {exc}") from exc
        if not isinstance(record, dict) or set(record) - {"document_id", "revision_id", "source"}:
            raise InvalidQuery(f"{path}:{number}: expected document_id/revision_id/source only")
        try:
            document_id = record["document_id"]
            revision_id = record["revision_id"]
            source = record["source"]
        except KeyError as exc:
            raise InvalidQuery(f"{path}:{number}: missing field {exc}") from exc
        if not isinstance(source, str):
            raise InvalidQuery(f"{path}:{number}: source must be a JSON string")
        engine.add_revision(document_id, revision_id, source.encode("utf-8"))
        imported += 1
    return imported


def _result_json(result) -> dict[str, Any]:
    return {
        "phrase": result.phrase,
        "scope": dict(result.scope),
        "generation": result.generation,
        "total_count": result.total_count,
        "entries": [
            {
                "document_id": entry.document_id,
                "revision_id": entry.revision_id,
                "count": entry.count,
            }
            for entry in result.entries
        ],
        "receipt_id": result.receipt_id,
    }


def cmd_build(args: argparse.Namespace) -> int:
    root = Path(args.root)
    source = Path(args.fixture) if args.fixture else FIXTURE
    with Engine(
        root,
        write=True,
        shared_index=args.shared_index,
        compact_shared=args.compact_shared,
        compact_threshold=args.compact_threshold,
        source_mode=args.source_mode,
        source_frame_size=args.source_frame_size,
    ) as engine:
        imported = _ingest(engine, source)
        generation = engine.commit_generation()
        stats = engine.storage_stats()
    payload = {
        "root": str(root),
        "imported": imported,
        "generation": generation,
        "shared_index": args.shared_index,
        "compact_shared": args.compact_shared,
        "compact_threshold": args.compact_threshold,
        "source_mode": args.source_mode or "raw",
        "storage": stats.as_dict(),
    }
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def cmd_query(args: argparse.Namespace) -> int:
    scope = _scope(args)
    _require_existing_root(args.root)
    with Engine(args.root, write=args.receipt) as engine:
        result = engine.count_phrase(
            args.phrase, scope, strategy=args.strategy, receipt=args.receipt
        )
    if args.json:
        print(json.dumps(_result_json(result), indent=2, sort_keys=True))
    else:
        print(f"total={result.total_count} generation={result.generation} scope={result.scope}")
        for entry in result.entries:
            print(f"  {entry.document_id}/{entry.revision_id}: {entry.count}")
        if result.receipt_id:
            print(f"receipt={result.receipt_id}")
    return 0


def cmd_matches(args: argparse.Namespace) -> int:
    scope = _scope(args)
    _require_existing_root(args.root)
    with Engine(args.root, write=False) as engine:
        matches = engine.find_matches(args.phrase, scope)
    payload = [
        {
            "document_id": match.document_id,
            "revision_id": match.revision_id,
            "count": match.count,
            "source_sha256": match.source_sha256,
            "byte_spans": [list(span) for span in match.byte_spans],
        }
        for match in matches
    ]
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        for match in matches:
            print(f"{match.document_id}/{match.revision_id}: {match.count}")
            for start, end in match.byte_spans:
                print(f"  [{start},{end})")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    _require_existing_root(args.root)
    with Engine(args.root, write=False) as engine:
        if args.all:
            count = engine.verify_all_receipts()
            payload = {"receipts": count, "verified": True}
        elif args.receipt:
            payload = engine.verify_receipt(args.receipt)
        else:
            raise InvalidQuery("verify requires --receipt ID or --all")
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def cmd_migrate(args: argparse.Namespace) -> int:
    _require_existing_root(args.root)
    with Engine(args.root, write=True) as engine:
        payload = engine.migrate_legacy_source_mappings()
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    _require_existing_root(args.root)
    with Engine(args.root, write=False) as engine:
        stats = engine.storage_stats()
    if args.json:
        print(json.dumps(stats.as_dict(), indent=2, sort_keys=True))
    else:
        print(f"generations={stats.generations} revisions={stats.revisions} "
              f"live={stats.live_revisions} distinct_tokens={stats.distinct_tokens}")
        for name in sorted(stats.components):
            print(f"  {name:16s} {stats.components[name]:>12d}")
        print(f"  {'serialized':16s} {stats.serialized_index_bytes:>12d}")
        print(f"  {'durable':16s} {stats.durable_bytes:>12d}")
        print(f"  {'resident_est':16s} {stats.resident_bytes:>12d}")
    return 0


def run_demo(root: Path) -> dict[str, Any]:
    steps: list[dict[str, Any]] = []
    fixture_lines = FIXTURE.read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in fixture_lines if line.strip()]
    last = records[-1]
    with tempfile.TemporaryDirectory() as temporary:
        target = Path(temporary) / "demo-engine" if root is None else Path(root)
        engine = Engine(target, write=True)
        for record in records[:-1]:
            engine.add_revision(
                record["document_id"], record["revision_id"], record["source"].encode("utf-8")
            )
        steps.append({"step": 1, "action": "import revisions", "revisions": len(records) - 1})
        generation_one = engine.commit_generation()
        steps.append({"step": 2, "action": "commit generation", "generation": generation_one})

        result = engine.count_phrase("overlap overlap", Scope.active())
        steps.append({"step": 3, "action": "count active", "phrase": "overlap overlap",
                      "total": result.total_count, "generation": result.generation})
        matches = engine.find_matches("overlap overlap", Scope.active())
        steps.append({"step": 4, "action": "find matches",
                      "matches": [
                          {"document_id": m.document_id, "revision_id": m.revision_id,
                           "count": m.count, "spans": [list(s) for s in m.byte_spans]}
                          for m in matches
                      ]})
        receipt_result = engine.count_phrase(
            "overlap overlap", Scope.active(), receipt=True
        )
        evidence = engine.read_evidence(receipt_result.receipt_id)
        handbook = next(
            (bytes_value for (document_id, revision_id), bytes_value in evidence.items()
             if document_id == "handbook"),
            None,
        )
        expected = next(
            record["source"].encode("utf-8") for record in records
            if record["document_id"] == "handbook" and record["revision_id"] == "h3"
        )
        steps.append({"step": 5, "action": "read evidence",
                      "revisions": len(evidence),
                      "bytes_match_fixture": handbook == expected,
                      "receipt_id": receipt_result.receipt_id})
        verification = engine.verify_receipt(receipt_result.receipt_id)
        steps.append({"step": 6, "action": "verify receipt", **verification})

        engine.add_revision(
            last["document_id"], last["revision_id"], last["source"].encode("utf-8")
        )
        generation_two = engine.commit_generation()
        steps.append({"step": 7, "action": "add revision and commit",
                      "generation": generation_two})

        pinned = engine.open_generation(generation_one)
        old_active = pinned.count_phrase("cursor gap", "active")
        new_active = engine.count_phrase("cursor gap", Scope.active())
        new_history = engine.count_phrase("cursor gap", Scope.all_history())
        steps.append({
            "step": 8,
            "action": "query old and new generations",
            "pinned_generation": pinned.generation_id,
            "pinned_active_cursor_gap": old_active.total_count,
            "latest_active_cursor_gap": new_active.total_count,
            "latest_all_history_cursor_gap": new_history.total_count,
        })
        stats = engine.storage_stats()
        steps.append({"step": 9, "action": "storage accounting", **stats.as_dict()})
        engine.close()
    return {"fixture": str(FIXTURE), "steps": steps}


def cmd_demo(args: argparse.Namespace) -> int:
    payload = run_demo(Path(args.root) if args.root else None)
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        for step in payload["steps"]:
            number = step["step"]
            action = step["action"]
            detail = {key: value for key, value in step.items() if key not in ("step", "action")}
            print(f"[{number}] {action}: {json.dumps(detail, sort_keys=True)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cdg",
        description="Exact evidence-preserving temporal retrieval (experimental).",
    )
    parser.add_argument("--version", action="version", version=f"cdg {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="import a revision fixture and commit a generation")
    build.add_argument("--root", required=True, help="engine directory")
    build.add_argument("--fixture", help="JSONL fixture (default: fixtures/demo.jsonl)")
    build.add_argument("--shared-index", action="store_true", help="also build shared-reference indexes")
    build.add_argument(
        "--compact-shared",
        action="store_true",
        help="persist only reference frames plus shared corrections (requires --shared-index)",
    )
    build.add_argument(
        "--compact-threshold",
        type=float,
        default=None,
        help="adaptive compact rule: compact only when local-token fraction <= threshold",
    )
    build.add_argument(
        "--source-mode",
        choices=("raw", "whole", "fixed", "cdc"),
        default=None,
        help="source storage: raw pack, whole-source zstd, fixed zstd frames, or CDC zstd frames",
    )
    build.add_argument("--source-frame-size", type=int, default=4096, help="fixed/CDC target frame bytes")
    build.set_defaults(func=cmd_build)

    query = sub.add_parser("query", help="exact phrase count over an explicit scope")
    query.add_argument("--root", required=True)
    query.add_argument("--phrase", required=True)
    query.add_argument("--scope", choices=("active", "all-history", "range"), default="active")
    query.add_argument("--generation", type=int, default=None)
    query.add_argument("--start", type=int, default=None)
    query.add_argument("--end", type=int, default=None)
    query.add_argument("--strategy", choices=("positional", "shared"), default="positional")
    query.add_argument("--receipt", action="store_true", help="issue and persist an evidence receipt")
    query.add_argument("--json", action="store_true")
    query.set_defaults(func=cmd_query)

    matches = sub.add_parser("matches", help="exact matches with source-byte spans")
    matches.add_argument("--root", required=True)
    matches.add_argument("--phrase", required=True)
    matches.add_argument("--scope", choices=("active", "all-history", "range"), default="active")
    matches.add_argument("--generation", type=int, default=None)
    matches.add_argument("--start", type=int, default=None)
    matches.add_argument("--end", type=int, default=None)
    matches.add_argument("--json", action="store_true")
    matches.set_defaults(func=cmd_matches)

    verify = sub.add_parser("verify", help="verify one receipt or the whole receipt chain")
    verify.add_argument("--root", required=True)
    verify.add_argument("--receipt", default=None)
    verify.add_argument("--all", action="store_true")
    verify.set_defaults(func=cmd_verify)

    migrate = sub.add_parser(
        "migrate", help="bind legacy compressed source mappings into the manifest"
    )
    migrate.add_argument("--root", required=True)
    migrate.set_defaults(func=cmd_migrate)

    stats = sub.add_parser("stats", help="durable and resident storage accounting")
    stats.add_argument("--root", required=True)
    stats.add_argument("--json", action="store_true")
    stats.set_defaults(func=cmd_stats)

    demo = sub.add_parser("demo", help="run the documented nine-step demonstration")
    demo.add_argument("--root", default=None)
    demo.add_argument("--json", action="store_true")
    demo.set_defaults(func=cmd_demo)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except CDGError as exc:
        print(f"cdg: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"cdg: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


__all__ = ["build_parser", "main", "run_demo", "tokenizer"]
