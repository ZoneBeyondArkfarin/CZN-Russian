"""Publicly documented format behavior tested only on synthetic binary bytes."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from czn_localizer.catalog import read_jsonl
from czn_localizer.cli import main
from czn_localizer.formats import inspect_file, sha256
from czn_localizer.plpck import parse, text_entries


def u40(value: int) -> bytes:
    return bytes([value >> 32]) + (value & 0xFFFFFFFF).to_bytes(4, "little")


def synthetic_fixture() -> bytes:
    """Hand-assemble one valid bucket chain with two independent records."""
    header = bytearray(43)
    header[:5] = b"PLPcK"
    header[21:25] = (2).to_bytes(4, "little")
    first = 43 + 2 * 5
    key1, value1 = b"hello", "안녕하세요, {player}!".encode("utf-8")
    key2, value2 = b"binary", b"\xff\xfe\x00"
    length1 = 15 + len(key1) + len(value1)
    length2 = 15 + len(key2) + len(value2)
    second = first + length1
    record1 = length1.to_bytes(4, "little") + bytes([9, len(key1)]) + len(value1).to_bytes(4, "little") + u40(second) + key1 + value1
    record2 = length2.to_bytes(4, "little") + bytes([3, len(key2)]) + len(value2).to_bytes(4, "little") + u40(0) + key2 + value2
    header.extend(u40(first))
    header.extend(u40(0))
    return bytes(header) + record1 + record2 + b"SYNTHETIC-FOOTER"


class TestPLPcKReadOnly(unittest.TestCase):
    def test_parse_with_binary_skip_and_footer(self):
        fixture = synthetic_fixture()
        parsed = parse(fixture)
        self.assertEqual(parsed.buckets, 2)
        self.assertEqual(len(parsed.entries), 2)
        self.assertEqual(parsed.tail_bytes, len(b"SYNTHETIC-FOOTER"))
        self.assertEqual(parsed.entries[0].flags, 9)
        self.assertEqual(parsed.entries[0].key, b"hello")
        records = text_entries(parsed, locale="ko", resource_name="example.db")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["source"], "안녕하세요, {player}!")
        self.assertEqual(records[0]["source_sha256"], sha256("안녕하세요, {player}!"))
        self.assertEqual(records[0]["state"], "new")

    def test_bad_pointers_and_lengths_fail_closed(self):
        fixture = bytearray(synthetic_fixture())
        fixture[43:48] = u40(999999)
        with self.assertRaisesRegex(ValueError, "outside entry"):
            parse(bytes(fixture))
        fixture = bytearray(synthetic_fixture())
        fixture[53:57] = (1).to_bytes(4, "little")
        with self.assertRaisesRegex(ValueError, "lengths"):
            parse(bytes(fixture))
        fixture = bytearray(synthetic_fixture())
        fixture[:5] = b"SQLit"
        with self.assertRaisesRegex(ValueError, "PLPcK"):
            parse(bytes(fixture))

    def test_inspect_and_cli_extract_read_only(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            db = root / "text.db"
            db.write_bytes(synthetic_fixture())
            info = inspect_file(db)
            self.assertEqual(info["kind"], "plpck-v1-read-only")
            self.assertTrue(info["read_only_extractable"])
            catalog = root / "catalog.jsonl"
            index = root / "index.sqlite"
            self.assertEqual(main(["plpck-extract", str(db), "--locale", "ko", "--catalog", str(catalog), "--index", str(index)]), 0)
            records = read_jsonl(catalog)
            self.assertEqual(len(records), 1)
            self.assertIn("안녕하세요", records[0]["source"])
            self.assertEqual(main(["plpck-extract", str(db), "--locale", "ko", "--catalog", str(catalog), "--index", str(index)]), 1)


if __name__ == "__main__":
    unittest.main()
