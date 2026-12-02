"""Build and reversible application to explicitly marked local test fixtures.

The game-specific adapter is intentionally absent. Repacking proprietary mobile
resources without samples, permission and byte-level validation is unsafe.
"""

from __future__ import annotations

import json
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Any

from .catalog import atomic_bytes, enumerate_resources
from .formats import iterate_strings, json_bytes, load_resource, replace_strings, sha256
from .validation import check_record

MARKER = ".czn-test-target"
STATE = ".czn-state.json"
BACKUPS = ".czn-backups"
MANIFEST = "czn-build-manifest.json"


def _safe_relative(value: str) -> Path:
    path = Path(value)
    if not value or path.is_absolute() or ".." in path.parts or path.parts[0].startswith("."):
        raise ValueError(f"Unsafe relative path: {value!r}")
    return path


def _write_destination(root: Path, relative: Path, contents: bytes) -> None:
    destination = root / relative
    if any(p.is_symlink() for p in (destination, *destination.parents) if p != root.parent):
        raise ValueError(f"Refusing path with symlinks: {destination}")
    atomic_bytes(destination, contents)


def build(snapshot: Path, entries: list[dict[str, Any]], output: Path) -> dict[str, Any]:
    if output.resolve() == snapshot.resolve() or snapshot.resolve() in output.resolve().parents:
        raise ValueError("Output must be outside the snapshot")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Build output must be an empty/new folder")
    output.mkdir(parents=True, exist_ok=True)
    indexed: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in entries:
        if rec["state"] != "archived":
            indexed[rec["resource"]].append(rec)
    files: list[dict[str, Any]] = []
    built_ids: set[str] = set()
    for path in enumerate_resources(snapshot):
        rel = path.relative_to(snapshot).as_posix()
        resource = load_resource(path)
        originals = dict(iterate_strings(resource))
        replacements: dict[str, str] = {}
        for rec in indexed.get(rel, []):
            ptr = rec["pointer"]
            if ptr not in originals or originals[ptr] != rec["source"] or sha256(originals[ptr]) != rec["source_sha256"]:
                raise ValueError(f"Stale source (refusing to build): {rec['id']}")
            built_ids.add(rec["id"])
            if rec["state"] != "approved":
                continue
            if not rec["translation"]:
                raise ValueError(f"Approved translation is empty: {rec['id']}")
            failures = [x for x in check_record(rec) if x["level"] == "error"]
            if failures:
                raise ValueError(f"Technical QA failed for {rec['id']}: {failures}")
            replacements[ptr] = rec["translation"]
        original = path.read_bytes()
        contents = replace_strings(resource, replacements) if replacements else original
        if replacements:
            result = load_resource_from_bytes(path, contents)
            values = dict(iterate_strings(result))
            for ptr, text in originals.items():
                if values.get(ptr) != replacements.get(ptr, text):
                    raise ValueError(f"Roundtrip failure: {rel}:{ptr}")
        _write_destination(output, _safe_relative(rel), contents)
        files.append({"path": rel, "before_sha256": sha256(original), "after_sha256": sha256(contents), "changed": bool(replacements), "translations": len(replacements)})
    missing = {r["id"] for r in entries if r["state"] != "archived"} - built_ids
    if missing:
        raise ValueError(f"Catalog refers to missing source entries: {sorted(missing)[:5]}")
    manifest: dict[str, Any] = {"schema": 1, "adapter": "plain-text-fixture", "files": files, "resource_version": sha256(json_bytes(files))}
    atomic_bytes(output / MANIFEST, json_bytes(manifest))
    return manifest


def load_resource_from_bytes(source_path: Path, content: bytes):
    # Adapters currently accept filesystem input only. Use a private temporary
    # location with the same suffix, without creating any untrusted game file.
    import tempfile
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory) / ("resource" + source_path.suffix)
        tmp.write_bytes(content)
        return load_resource(tmp)


def read_manifest(stage: Path) -> dict[str, Any]:
    path = stage / MANIFEST
    value = json.loads(path.read_text(encoding="utf-8"))
    if value.get("schema") != 1 or value.get("adapter") != "plain-text-fixture" or not isinstance(value.get("files"), list):
        raise ValueError("Unsupported build manifest")
    unique: set[str] = set()
    for entry in value["files"]:
        rel = str(_safe_relative(entry["path"]))
        if rel in unique:
            raise ValueError("Duplicate target file")
        unique.add(rel)
        if sha256((stage / rel).read_bytes()) != entry["after_sha256"]:
            raise ValueError(f"Corrupt staged file: {rel}")
    return value


def plan_apply(stage: Path, target: Path) -> dict[str, Any]:
    if not (target / MARKER).is_file():
        raise ValueError(f"Target is not a marked local fixture: add {MARKER}; real game installs are disabled")
    if target.is_symlink() or (target / STATE).is_symlink():
        raise ValueError("Symlink target refused")
    if (target / STATE).exists():
        raise ValueError("Existing transaction: restore first")
    manifest = read_manifest(stage)
    changed = []
    bytes_to_reserve = 0
    for entry in manifest["files"]:
        if entry["changed"] is False:
            continue
        rel = _safe_relative(entry["path"])
        destination = target / rel
        if destination.is_symlink() or not destination.is_file():
            raise ValueError(f"Missing target or symlink: {rel}")
        if sha256(destination.read_bytes()) != entry["before_sha256"]:
            raise ValueError(f"Incompatible target source checksum: {rel}")
        changed.append(entry)
        bytes_to_reserve += destination.stat().st_size + (stage / rel).stat().st_size
    if shutil.disk_usage(target).free < bytes_to_reserve + 4 * 1024 * 1024:
        raise ValueError(f"Insufficient free space for backup and patch: need at least {bytes_to_reserve + 4 * 1024 * 1024} bytes")
    return {"resource_version": manifest["resource_version"], "changes": changed, "minimum_free_bytes": bytes_to_reserve + 4 * 1024 * 1024}


def apply(stage: Path, target: Path, dry_run: bool = True) -> dict[str, Any]:
    plan = plan_apply(stage, target)
    if dry_run or not plan["changes"]:
        return {**plan, "dry_run": dry_run, "applied": 0}
    backups = target / BACKUPS / plan["resource_version"]
    for entry in plan["changes"]:
        rel = _safe_relative(entry["path"])
        _write_destination(backups, rel, (target / rel).read_bytes())
    # Write an on-disk transaction intent before changing the first file.
    record = {"schema": 1, "resource_version": plan["resource_version"], "changes": plan["changes"], "phase": "pending"}
    atomic_bytes(target / STATE, json_bytes(record))
    try:
        for entry in plan["changes"]:
            rel = _safe_relative(entry["path"])
            _write_destination(target, rel, (stage / rel).read_bytes())
        record["phase"] = "applied"
        atomic_bytes(target / STATE, json_bytes(record))
    except BaseException:
        # On crashes/power loss, the pending journal permits manual restore.
        restore(target)
        raise
    return {**plan, "dry_run": False, "applied": len(plan["changes"])}


def restore(target: Path, dry_run: bool = True) -> dict[str, Any]:
    if not (target / MARKER).is_file():
        raise ValueError("Target is not a marked test fixture")
    path = target / STATE
    if not path.is_file() or path.is_symlink():
        raise ValueError("No transaction to restore")
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("schema") != 1 or state.get("phase") not in {"pending", "applied"}:
        raise ValueError("Invalid transaction journal")
    backup = target / BACKUPS / state["resource_version"]
    for item in state["changes"]:
        rel = _safe_relative(item["path"])
        original = backup / rel
        current = target / rel
        if not original.is_file() or original.is_symlink() or current.is_symlink() or not current.is_file():
            raise ValueError(f"Missing original / unsafe file: {rel}")
        if sha256(original.read_bytes()) != item["before_sha256"]:
            raise ValueError(f"Corrupted backup: {rel}")
        if sha256(current.read_bytes()) not in (item["before_sha256"], item["after_sha256"]):
            raise ValueError(f"User-modified target; refusing overwrite: {rel}")
    if not dry_run:
        for item in state["changes"]:
            rel = _safe_relative(item["path"])
            _write_destination(target, rel, (backup / rel).read_bytes())
        path.unlink()
        shutil.rmtree(backup)
    return {"dry_run": dry_run, "restored": 0 if dry_run else len(state["changes"]), "would_restore": len(state["changes"])}
