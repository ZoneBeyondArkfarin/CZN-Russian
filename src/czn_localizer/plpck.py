"""Experimental, strictly READ-ONLY PLPcK v1 text-db reader.

Layout independently implemented from the public format description in
yporoc/ChaosZeroNightmare-Toolkit-Android (TextDb.kt, 68df36c8). No third-party
code, game data, or writer/repacker is bundled. SSRA extraction is NOT supported.

The reader makes no claim that every PLPcK value represents UTF-8 text, that
an installed Android build exposes PLPcK files, or that Cyrillic can be packed.
"""

from __future__ import annotations

import hashlib
import mmap
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .formats import sha256

MAGIC = b"PLPcK"
HEADER_BYTES = 43
BUCKET_BYTES = 5
ENTRY_BYTES = 15


@dataclass(frozen=True)
class Entry:
    key: bytes
    value: bytes
    flags: int
    offset: int
    bucket: int


@dataclass(frozen=True)
class Parsed:
    buckets: int
    entries: tuple[Entry, ...]
    body_end: int
    tail_bytes: int


def _u40(data: bytes | mmap.mmap, pos: int) -> int:
    # 1 most-significant byte followed by 4 low bytes in little-endian order.
    return (data[pos] << 32) | int.from_bytes(data[pos + 1 : pos + 5], "little")


def parse(data: bytes | mmap.mmap) -> Parsed:
    n = len(data)
    if n < HEADER_BYTES + BUCKET_BYTES or data[:5] != MAGIC:
        raise ValueError("Not a complete PLPcK v1 text database")
    buckets = int.from_bytes(data[21:25], "little")
    if buckets == 0 or buckets > (n - HEADER_BYTES) // BUCKET_BYTES:
        raise ValueError("Invalid PLPcK hash bucket count")
    first_entry = HEADER_BYTES + BUCKET_BYTES * buckets
    seen_offsets: set[int] = set()
    entries: list[Entry] = []
    ranges: list[tuple[int, int]] = []
    for bucket in range(buckets):
        off = _u40(data, HEADER_BYTES + bucket * BUCKET_BYTES)
        while off:
            if off in seen_offsets:
                raise ValueError("PLPcK bucket chain loop or duplicate entry")
            if off < first_entry or off + ENTRY_BYTES > n:
                raise ValueError("PLPcK entry pointer outside entry region")
            seen_offsets.add(off)
            record_length = int.from_bytes(data[off : off + 4], "little")
            flags = data[off + 4]
            key_size = data[off + 5]
            value_size = int.from_bytes(data[off + 6 : off + 10], "little")
            if record_length != ENTRY_BYTES + key_size + value_size or off + record_length > n:
                raise ValueError("PLPcK entry lengths are invalid")
            key_start = off + ENTRY_BYTES
            value_start = key_start + key_size
            entries.append(Entry(bytes(data[key_start:value_start]), bytes(data[value_start:value_start + value_size]), flags, off, bucket))
            ranges.append((off, off + record_length))
            off = _u40(data, off + 10)
    ordered = sorted(ranges)
    if any(left[1] > right[0] for left, right in zip(ordered, ordered[1:])):
        raise ValueError("PLPcK entry regions overlap")
    body_end = max((end for _, end in ordered), default=first_entry)
    if not entries and n > first_entry:
        # We have no format evidence about bytes after empty buckets.
        body_end = first_entry
    return Parsed(buckets, tuple(entries), body_end, n - body_end)


def read(path: Path) -> Parsed:
    with path.open("rb") as handle:
        if path.stat().st_size == 0:
            raise ValueError("Empty PLPcK input")
        with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as mapped:
            return parse(mapped)


def text_entries(parsed: Parsed, *, locale: str, resource_name: str) -> list[dict[str, Any]]:
    """Normalize only values that are plausibly human-readable UTF-8.

    Any binary and invalid UTF-8 entries are skipped rather than decoded with
    replacement characters. Original binary keys are retained as hex.
    """
    result: list[dict[str, Any]] = []
    for item in sorted(parsed.entries, key=lambda e: e.offset):
        try:
            value = item.value.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            continue
        if not value.strip() or any(ord(ch) < 32 and ch not in "\n\r\t" for ch in value):
            continue
        if "\ufffd" in value:
            continue
        key = item.key.hex()
        result.append({
            "id": sha256(f"{locale}\0{resource_name}\0PLPcK\0{key}")[:24],
            "locale": locale,
            "resource": resource_name,
            "pointer": "@plpck/" + key,
            "source": value,
            "source_sha256": sha256(value),
            "raw_value_sha256": hashlib.sha256(item.value).hexdigest(),
            "format": "plpck-v1-read-only",
            "flags": item.flags,
            "translation": "",
            "state": "new",
            "note": "Unverified resource: read-only extraction; game rebuild unavailable",
        })
    keys = [r["id"] for r in result]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate PLPcK key identity; manual investigation required")
    return result
