"""Conservative plain-text resource adapters.

Never guess that a .db or another opaque game file is SQLite. Byte-level game
archives are intentionally unsupported until verified from an actual sample.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

EXTENSIONS = {".json", ".jsonl", ".csv", ".tsv"}
SQLITE_MAGIC = b"SQLite format 3\x00"


def sha256(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def hash_file(path: Path) -> str:
    """SHA-256 from a stream; large opaque resource probes stay bounded in RAM."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def pointer(parts: list[str | int]) -> str:
    return "" if not parts else "/" + "/".join(str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def decode_pointer(ptr: str) -> list[str]:
    if not ptr:
        return []
    if not ptr.startswith("/"):
        raise ValueError(f"Invalid JSON pointer: {ptr!r}")
    return [p.replace("~1", "/").replace("~0", "~") for p in ptr[1:].split("/")]


@dataclass(frozen=True)
class Resource:
    kind: str
    value: Any
    sha256: str


def inspect_file(path: Path) -> dict[str, str | int | bool]:
    with path.open("rb") as f:
        prefix = f.read(64)
    kind = "opaque-binary"
    if prefix.startswith(b"PLPcK"):
        from .plpck import read

        try:
            read(path)
            kind = "plpck-v1-read-only"
        except ValueError:
            kind = "unrecognized-plpck"
    elif prefix.startswith(SQLITE_MAGIC):
        kind = "sqlite-header"  # NEVER interpret .db extension as proof
    elif path.suffix.lower() in EXTENSIONS:
        try:
            load_resource(path)
            kind = path.suffix.lower()[1:]
        except (UnicodeError, ValueError, json.JSONDecodeError, csv.Error):
            kind = "unrecognized-text"
    return {"name": path.name, "bytes": path.stat().st_size, "kind": kind, "sha256": hash_file(path), "extractable": kind in ("json", "jsonl", "csv", "tsv"), "read_only_extractable": kind == "plpck-v1-read-only"}


def _safe_text(raw: bytes) -> str:
    if b"\x00" in raw:
        raise ValueError("NUL bytes are not a supported text format")
    return raw.decode("utf-8-sig")


def load_resource(path: Path) -> Resource:
    kind = path.suffix.lower().lstrip(".")
    if kind not in {"json", "jsonl", "csv", "tsv"}:
        raise ValueError(f"Unsupported resource: {path.name}; inspect first")
    raw = path.read_bytes()
    text = _safe_text(raw)
    if kind == "json":
        value = json.loads(text)
    elif kind == "jsonl":
        value = [json.loads(line) for line in text.splitlines() if line.strip()]
    else:
        dialect = "excel-tab" if kind == "tsv" else "excel"
        reader = csv.DictReader(io.StringIO(text, newline=""), dialect=dialect)
        columns = reader.fieldnames
        if not columns or len(columns) != len(set(columns)) or any(not x for x in columns):
            raise ValueError(f"Missing or duplicated CSV header in {path}")
        value = {"columns": columns, "rows": list(reader)}
        if any(None in row or any(cell is None for cell in row.values()) for row in value["rows"]):
            raise ValueError(f"Malformed delimiter count in {path}")
    return Resource(kind, value, sha256(raw))


def iterate_strings(resource: Resource) -> Iterator[tuple[str, str]]:
    if resource.kind in {"csv", "tsv"}:
        for index, row in enumerate(resource.value["rows"]):
            for key in resource.value["columns"]:
                if isinstance(row[key], str) and row[key].strip():
                    yield pointer([index, key]), row[key]
        return

    def walk(obj: Any, parts: list[str | int]) -> Iterator[tuple[str, str]]:
        if isinstance(obj, str) and obj.strip():
            yield pointer(parts), obj
        elif isinstance(obj, list):
            for i, value in enumerate(obj):
                yield from walk(value, [*parts, i])
        elif isinstance(obj, dict):
            for key, value in sorted(obj.items()):
                yield from walk(value, [*parts, key])

    yield from walk(resource.value, [])


def replace_strings(resource: Resource, replacements: dict[str, str]) -> bytes:
    """Replace by exact pointer, refusing stale pointers or non-string leaves."""
    if not replacements:
        raise ValueError("No approved replacements to build")
    import copy

    value = copy.deepcopy(resource.value)
    for ptr, replacement in sorted(replacements.items()):
        if not isinstance(replacement, str):
            raise ValueError(f"Replacement for {ptr} must be text")
        parts = decode_pointer(ptr)
        if not parts:
            if not isinstance(value, str):
                raise ValueError(f"Pointer {ptr} is not a string")
            value = replacement
            continue
        if resource.kind in {"csv", "tsv"}:
            parent = value["rows"]
        else:
            parent = value
        for key in parts[:-1]:
            parent = parent[int(key)] if isinstance(parent, list) else parent[key]
        last = parts[-1]
        if isinstance(parent, list):
            idx = int(last)
            if not isinstance(parent[idx], str):
                raise ValueError(f"Pointer {ptr} is not a string")
            parent[idx] = replacement
        else:
            if last not in parent or not isinstance(parent[last], str):
                raise ValueError(f"Pointer {ptr} is not a string")
            parent[last] = replacement
    if resource.kind == "json":
        return json_bytes(value)
    if resource.kind == "jsonl":
        return b"".join(json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n" for item in value)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=value["columns"], dialect="excel-tab" if resource.kind == "tsv" else "excel", lineterminator="\n")
    writer.writeheader()
    writer.writerows(value["rows"])
    return output.getvalue().encode("utf-8")
