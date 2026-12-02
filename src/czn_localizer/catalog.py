"""Deterministic normalized text catalog, incremental updates and local index."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .formats import EXTENSIONS, iterate_strings, load_resource, sha256


def enumerate_resources(root: Path) -> list[Path]:
    if not root.is_dir():
        raise ValueError(f"Snapshot folder does not exist: {root}")
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Symlink refused: {path}")
        if path.is_file() and path.suffix.lower() in EXTENSIONS:
            files.append(path)
    return files


def scan(root: Path, locale: str) -> list[dict[str, Any]]:
    if not locale or not locale.replace("-", "").replace("_", "").isalnum():
        raise ValueError("Use locale like ko, en, or ko-KR")
    result: list[dict[str, Any]] = []
    for path in enumerate_resources(root):
        relative = path.relative_to(root).as_posix()
        resource = load_resource(path)
        for ptr, source in iterate_strings(resource):
            identity = sha256(f"{locale}\0{relative}\0{ptr}")[:24]
            result.append({
                "id": identity,
                "locale": locale,
                "resource": relative,
                "pointer": ptr,
                "source": source,
                "source_sha256": sha256(source),
                "resource_sha256": resource.sha256,
                "translation": "",
                "state": "new",
                "note": "",
            })
    return sorted(result, key=lambda r: (r["locale"], r["resource"], r["pointer"]))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise ValueError(f"Catalog not found: {path}")
    records: list[dict[str, Any]] = []
    ids: set[str] = set()
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid catalog JSONL line {line_no}: {exc}") from exc
        for field in ("id", "locale", "resource", "pointer", "source", "source_sha256", "translation", "state"):
            if field not in record:
                raise ValueError(f"Missing {field!r} at {path}:{line_no}")
        if record["id"] in ids:
            raise ValueError(f"Duplicated record id: {record['id']}")
        if record["source_sha256"] != sha256(record["source"]):
            raise ValueError(f"Source checksum mismatch for {record['id']}")
        if record["state"] not in {"new", "draft", "needs_review", "approved", "archived"}:
            raise ValueError(f"Invalid state for {record['id']}")
        if not isinstance(record["translation"], str):
            raise ValueError(f"Translation is not text for {record['id']}")
        ids.add(record["id"])
        records.append(record)
    return records


def atomic_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError(f"Refusing to overwrite symlink: {path}")
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".czn-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def write_jsonl(path: Path, entries: list[dict[str, Any]]) -> None:
    lines = (json.dumps(rec, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n" for rec in sorted(entries, key=lambda r: (r["locale"], r["resource"], r["pointer"], r["id"])))
    atomic_bytes(path, "".join(lines).encode("utf-8"))


def merge(old: list[dict[str, Any]], fresh: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Counter]:
    previous = {r["id"]: r for r in old}
    by_hash: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for rec in old:
        if rec["translation"]:
            by_hash[(rec["locale"], rec["source_sha256"])].append(rec)
        for previous in rec.get("history", []):
            if previous.get("translation"):
                by_hash[(rec["locale"], previous["source_sha256"])].append(previous)
    seen: set[str] = set()
    stats: Counter = Counter()
    result: list[dict[str, Any]] = []
    for candidate in fresh:
        rec = candidate.copy()
        seen.add(rec["id"])
        prior = previous.get(rec["id"])
        if prior and prior["source_sha256"] == rec["source_sha256"]:
            rec["translation"] = prior["translation"]
            rec["state"] = "new" if prior["state"] == "archived" and not prior["translation"] else ("needs_review" if prior["state"] == "archived" else prior["state"])
            rec["note"] = prior.get("note", "")
            if prior.get("history"):
                rec["history"] = prior["history"]
            stats["unchanged"] += 1
        elif prior:
            rec["translation"] = prior["translation"]
            rec["state"] = "needs_review"
            rec["note"] = "source_changed: verify translation against new source"
            rec["previous_source_sha256"] = prior["source_sha256"]
            rec["history"] = [*prior.get("history", []), {
                "source": prior["source"],
                "source_sha256": prior["source_sha256"],
                "translation": prior["translation"],
                "state": prior["state"],
                "resource_sha256": prior.get("resource_sha256", ""),
            }]
            stats["changed"] += 1
        else:
            candidates = by_hash.get((rec["locale"], rec["source_sha256"]), [])
            if len(candidates) == 1:
                rec["suggestion"] = candidates[0]["translation"]
                rec["state"] = "needs_review"
                rec["note"] = "possible_id_migration: manually verify suggestion"
                stats["candidate"] += 1
            elif len(candidates) > 1:
                rec["state"] = "needs_review"
                rec["note"] = "ambiguous_id_migration: manual mapping needed"
                stats["ambiguous"] += 1
            else:
                stats["added"] += 1
        result.append(rec)
    for item in old:
        if item["id"] not in seen:
            archived = item.copy()
            if archived["state"] != "archived":
                archived["state"] = "archived"
                archived["note"] = "no longer in source snapshot"
                stats["archived"] += 1
            result.append(archived)
    return result, stats


def write_index(path: Path, entries: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # SQLite is an index/cache; JSONL is authoritative and can be regenerated.
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript("""
          CREATE TABLE IF NOT EXISTS entries (
            id TEXT PRIMARY KEY, locale TEXT NOT NULL, resource TEXT NOT NULL,
            pointer TEXT NOT NULL, source TEXT NOT NULL, source_sha256 TEXT NOT NULL,
            translation TEXT NOT NULL, state TEXT NOT NULL, note TEXT NOT NULL
          );
          CREATE INDEX IF NOT EXISTS idx_source_hash ON entries(locale, source_sha256);
          CREATE INDEX IF NOT EXISTS idx_state ON entries(state);
          CREATE TABLE IF NOT EXISTS translation_memory (
            locale TEXT NOT NULL, source_sha256 TEXT NOT NULL,
            source TEXT NOT NULL, translation TEXT NOT NULL, state TEXT NOT NULL,
            record_id TEXT NOT NULL, historical INTEGER NOT NULL,
            PRIMARY KEY (record_id, source_sha256, translation, historical)
          );
          CREATE INDEX IF NOT EXISTS idx_tm_hash ON translation_memory(locale, source_sha256);
        """)
        conn.execute("DELETE FROM entries")
        conn.execute("DELETE FROM translation_memory")
        conn.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?)", [(
            r["id"], r["locale"], r["resource"], r["pointer"], r["source"],
            r["source_sha256"], r["translation"], r["state"], r.get("note", "")) for r in entries])
        memory_rows = []
        for r in entries:
            if r["translation"]:
                memory_rows.append((r["locale"], r["source_sha256"], r["source"], r["translation"], r["state"], r["id"], 0))
            for history in r.get("history", []):
                if history.get("translation"):
                    memory_rows.append((r["locale"], history["source_sha256"], history["source"], history["translation"], history["state"], r["id"], 1))
        conn.executemany("INSERT OR IGNORE INTO translation_memory VALUES (?,?,?,?,?,?,?)", memory_rows)
        conn.commit()
    finally:
        conn.close()


def summary(entries: list[dict[str, Any]]) -> dict[str, int]:
    return dict(sorted(Counter(r["state"] for r in entries).items()))
