"""Portable offline command-line API used by desktop and Termux wrappers."""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
from collections import Counter
from pathlib import Path

from . import __version__
from .catalog import enumerate_resources, merge, read_jsonl, scan, summary, write_index, write_jsonl
from .formats import inspect_file
from .pipeline import apply, build, restore
from .plpck import read as read_plpck, text_entries
from .validation import validate


def _print(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2))


def _arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="czn-core", description="CZN localization: offline source snapshot and translation catalog")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Local environment diagnostics (read-only)")
    p = sub.add_parser("pull", help="Copy already-accessible text resources into a local snapshot; no ADB")
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)

    p = sub.add_parser("inspect", help="Probe a file or folder by contents and supported text extensions")
    p.add_argument("path", type=Path)

    p = sub.add_parser("extract", help="Normalize supported source strings into JSONL and a local SQLite index")
    p.add_argument("snapshot", type=Path)
    p.add_argument("--locale", required=True)
    p.add_argument("--catalog", type=Path, required=True)
    p.add_argument("--index", type=Path, required=True)

    p = sub.add_parser("plpck-extract", help="Experimental read-only PLPcK v1 extraction from a local file")
    p.add_argument("file", type=Path)
    p.add_argument("--locale", required=True)
    p.add_argument("--catalog", type=Path, required=True)
    p.add_argument("--index", type=Path, required=True)

    p = sub.add_parser("diff", help="Compare two normalized catalogs without changing them")
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)

    p = sub.add_parser("sync", help="Incrementally sync a new snapshot while retaining old editorial work")
    p.add_argument("snapshot", type=Path)
    p.add_argument("--locale", required=True)
    p.add_argument("--catalog", type=Path, required=True)
    p.add_argument("--index", type=Path, required=True)
    p.add_argument("--dry-run", action="store_true")

    p = sub.add_parser("validate", help="Technical translation checks; editorial/device QA is separate")
    p.add_argument("catalog", type=Path)
    p.add_argument("--glossary", type=Path)
    p.add_argument("--max-length", type=int, default=180)
    p.add_argument("--strict", action="store_true", help="Treat warnings as failure")

    p = sub.add_parser("build", help="Build a new plain-text fixture snapshot using approved translations")
    p.add_argument("snapshot", type=Path)
    p.add_argument("--catalog", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)

    p = sub.add_parser("apply", help="Apply to a marked LOCAL TEST fixture only")
    p.add_argument("stage", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("--execute", action="store_true", help="Apply after checksum/backup checks; default dry-run")

    p = sub.add_parser("restore", help="Restore a marked local test fixture from backup")
    p.add_argument("target", type=Path)
    p.add_argument("--execute", action="store_true", help="Actually restore; default dry-run")

    p = sub.add_parser("status", help="Count translation states in JSONL")
    p.add_argument("catalog", type=Path)

    return parser


def _diagnostics() -> dict:
    return {
        "version": __version__,
        "python": platform.python_version(),
        "architecture": platform.machine(),
        "platform": platform.system(),
        "rish_found": bool(shutil.which("rish")),
        "adb_executed": False,
        "game_adapter": "unverified / disabled",
        "formats": ["json", "jsonl", "csv", "tsv", "plpck-v1 (read-only experiment)"],
    }


def execute(args: argparse.Namespace) -> int:
    command = args.command
    if command == "doctor":
        _print(_diagnostics())
    elif command == "inspect":
        if args.path.is_file():
            _print(inspect_file(args.path))
        else:
            if not args.path.is_dir():
                raise ValueError(f"No file or folder: {args.path}")
            _print([inspect_file(p) | {"path": p.relative_to(args.path).as_posix()} for p in sorted(args.path.rglob("*")) if p.is_file() and not p.is_symlink()])
    elif command == "pull":
        if args.source.resolve() == args.output.resolve() or args.source.resolve() in args.output.resolve().parents:
            raise ValueError("Snapshot output cannot be within the source")
        if args.output.exists() and any(args.output.iterdir()):
            raise ValueError("Output must be empty/new")
        count = 0
        for item in enumerate_resources(args.source):
            target = args.output / item.relative_to(args.source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(item, target)
            count += 1
        _print({"copied_files": count, "source": str(args.source), "snapshot": str(args.output), "adb_executed": False})
    elif command == "extract":
        records = scan(args.snapshot, args.locale)
        if args.catalog.exists() or args.index.exists():
            raise ValueError("Catalog/index already exist; use sync to preserve translations")
        write_jsonl(args.catalog, records)
        write_index(args.index, records)
        _print({"entries": len(records), "catalog": str(args.catalog), "index": str(args.index), "states": summary(records)})
    elif command == "plpck-extract":
        if args.catalog.exists() or args.index.exists():
            raise ValueError("Catalog/index already exist; use fresh output paths")
        parsed = read_plpck(args.file)
        records = text_entries(parsed, locale=args.locale, resource_name=args.file.name)
        write_jsonl(args.catalog, records)
        write_index(args.index, records)
        _print({"entries": len(records), "binary_entries": len(parsed.entries), "skipped_non_utf8": len(parsed.entries) - len(records), "buckets": parsed.buckets, "tail_bytes": parsed.tail_bytes, "adapter": "read-only; game resource rebuilding unsupported"})
    elif command == "sync":
        previous = read_jsonl(args.catalog)
        others = [r for r in previous if r["locale"] != args.locale]
        existing = [r for r in previous if r["locale"] == args.locale]
        reconciled, stats = merge(existing, scan(args.snapshot, args.locale))
        combined = [*others, *reconciled]
        if not args.dry_run:
            write_jsonl(args.catalog, combined)
            write_index(args.index, combined)
        _print({"dry_run": args.dry_run, "stats": dict(stats), "states": summary(combined)})
    elif command == "diff":
        before, after = read_jsonl(args.old), read_jsonl(args.new)
        _, changes = merge(before, [r for r in after if r["state"] != "archived"])
        _print({"changes": dict(changes), "before": len(before), "after": len(after)})
    elif command == "validate":
        glossary = None
        if args.glossary:
            glossary = json.loads(args.glossary.read_text(encoding="utf-8"))
            if not isinstance(glossary, list):
                raise ValueError("Glossary must be a JSON array")
        issues = validate(read_jsonl(args.catalog), max_length=args.max_length, glossary=glossary)
        severity = dict(Counter(issue["level"] for issue in issues))
        _print({"issues": issues, "counts": severity})
        return 2 if severity.get("error", 0) or (args.strict and severity.get("warning", 0)) else 0
    elif command == "build":
        manifest = build(args.snapshot, read_jsonl(args.catalog), args.output)
        _print({"manifest": manifest, "output": str(args.output)})
    elif command == "apply":
        _print(apply(args.stage, args.target, dry_run=not args.execute))
    elif command == "restore":
        _print(restore(args.target, dry_run=not args.execute))
    elif command == "status":
        records = read_jsonl(args.catalog)
        _print({"entries": len(records), "states": summary(records), "approved": sum(r["state"] == "approved" for r in records)})
    else:
        raise ValueError(f"Unsupported command: {command}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _arguments()
    args = parser.parse_args(argv)
    try:
        return execute(args)
    except (ValueError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"czn-core: {exc}", file=sys.stderr)
        return 1
