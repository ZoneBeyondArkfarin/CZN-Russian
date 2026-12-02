"""Synthetic fixtures only: no game assets, Android, ADB or emulators."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from czn_localizer.catalog import merge, read_jsonl, scan, write_index, write_jsonl
from czn_localizer.cli import main
from czn_localizer.formats import inspect_file, iterate_strings, load_resource, sha256
from czn_localizer.pipeline import MARKER, STATE, apply, build, restore
from czn_localizer.validation import check_record

SAMPLE = Path(__file__).parent / "fixtures" / "sample"


class TestLocalization(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.snapshot = self.root / "snapshot"
        shutil.copytree(SAMPLE, self.snapshot)

    def tearDown(self):
        self.tmp.cleanup()

    def test_extract_is_deterministic_and_indexed(self):
        first = scan(self.snapshot, "en")
        second = scan(self.snapshot, "en")
        self.assertEqual(first, second)
        self.assertTrue(all(len(r["id"]) == 24 and len(r["source_sha256"]) == 64 for r in first))
        self.assertIn("Hello, {player}!", [r["source"] for r in first])
        output, index = self.root / "catalog.jsonl", self.root / "index.sqlite"
        write_jsonl(output, first)
        write_index(index, first)
        self.assertEqual(len(read_jsonl(output)), len(first))
        import sqlite3
        with sqlite3.connect(index) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0], len(first))

    def test_roundtrip_multiple_formats_and_backup(self):
        entries = scan(self.snapshot, "en")
        mapping = {"Hello, {player}!": "Привет, {player}!", "Start": "Начать", "Small potion": "Малое зелье", "Are you ready?": "Ты готов?", "We have 3 items <b>today</b>.": "Сегодня 3 предмета <b>в наличии</b>."}
        for r in entries:
            if r["source"] in mapping:
                r["translation"] = mapping[r["source"]]
                r["state"] = "approved"
        stage = self.root / "stage"
        manifest = build(self.snapshot, entries, stage)
        self.assertEqual(sum(r["translations"] for r in manifest["files"]), 5)
        for key, value in mapping.items():
            texts = [text for path in stage.rglob("*") if path.is_file() and path.suffix in {".json", ".jsonl", ".csv", ".tsv"} for _, text in iterate_strings(load_resource(path))]
            self.assertIn(value, texts)
        target = self.root / "target"
        shutil.copytree(self.snapshot, target)
        (target / MARKER).touch()
        before = {p.relative_to(target): sha256(p.read_bytes()) for p in target.rglob("*") if p.is_file()}
        self.assertEqual(apply(stage, target)["applied"], 0)
        self.assertEqual(apply(stage, target, dry_run=False)["applied"], 4)
        self.assertTrue((target / STATE).exists())
        self.assertEqual(restore(target)["restored"], 0)
        self.assertEqual(restore(target, dry_run=False)["restored"], 4)
        for path, digest in before.items():
            self.assertEqual(sha256((target / path).read_bytes()), digest)

    def test_sync_preserves_approval_and_flags_changes(self):
        previous = scan(self.snapshot, "en")
        first = next(r for r in previous if r["source"] == "Hello, {player}!")
        first["state"] = "approved"
        first["translation"] = "Привет, {player}!"
        untouched, stats = merge(previous, scan(self.snapshot, "en"))
        self.assertGreater(stats["unchanged"], 0)
        self.assertEqual(next(r for r in untouched if r["id"] == first["id"])["state"], "approved")
        old = (self.snapshot / "dialogue.json").read_text(encoding="utf-8")
        (self.snapshot / "dialogue.json").write_text(old.replace("Hello, {player}!", "Good evening, {player}!"), encoding="utf-8")
        updated, counts = merge(untouched, scan(self.snapshot, "en"))
        self.assertEqual(counts["changed"], 1)
        rec = next(r for r in updated if r["id"] == first["id"])
        self.assertEqual(rec["translation"], "Привет, {player}!")
        self.assertEqual(rec["state"], "needs_review")
        self.assertEqual(rec["history"][-1]["source"], "Hello, {player}!")
        self.assertEqual(rec["history"][-1]["state"], "approved")
        index = self.root / "catalog.sqlite"
        write_index(index, updated)
        import sqlite3
        with sqlite3.connect(index) as conn:
            saved = conn.execute("SELECT translation FROM translation_memory WHERE source_sha256 = ?", (sha256("Hello, {player}!"),)).fetchone()
        self.assertEqual(saved[0], "Привет, {player}!")

    def test_id_change_is_not_autoapproved(self):
        previous = scan(self.snapshot, "en")
        rec = next(r for r in previous if r["source"] == "Start")
        rec["state"] = "approved"
        rec["translation"] = "Начать"
        (self.snapshot / "menu.csv").rename(self.snapshot / "renamed.csv")
        updated, counts = merge(previous, scan(self.snapshot, "en"))
        self.assertGreaterEqual(counts["candidate"], 1)
        new = next(r for r in updated if r["resource"] == "renamed.csv" and r["source"] == "Start")
        self.assertEqual(new["state"], "needs_review")
        self.assertEqual(new["suggestion"], "Начать")
        self.assertEqual(new["translation"], "")

    def test_validation_and_stale_build(self):
        record = next(r for r in scan(self.snapshot, "en") if "{player}" in r["source"])
        record["state"] = "approved"
        record["translation"] = "Привет, {other}!"
        self.assertIn("placeholder", [issue["code"] for issue in check_record(record)])
        record["translation"] = "Привет, {player}!"
        record["max_utf8_bytes"] = 8
        self.assertIn("byte_budget", [issue["code"] for issue in check_record(record)])
        record["translation"] = "Привет, {other}!"
        with self.assertRaises(ValueError):
            build(self.snapshot, [record], self.root / "invalid")
        entries = scan(self.snapshot, "en")
        entries[0]["source"] = "tampered"
        entries[0]["source_sha256"] = sha256("tampered")
        with self.assertRaises(ValueError):
            build(self.snapshot, entries, self.root / "stale")

    def test_unknown_db_is_inspected_not_interpreted(self):
        ambiguous = self.root / "resource.db"
        ambiguous.write_bytes(b"not-sqlite\x00a-db")
        self.assertEqual(inspect_file(ambiguous)["kind"], "opaque-binary")
        ambiguous.write_bytes(b"SQLite format 3\x00" + b"\0" * 80)
        self.assertEqual(inspect_file(ambiguous)["kind"], "sqlite-header")

    def test_malformed_csv_is_rejected(self):
        path = self.snapshot / "broken.csv"
        path.write_text("key,value\nmissing_only_key\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            scan(self.snapshot, "en")

    def test_transaction_refuses_changed_target(self):
        entries = scan(self.snapshot, "en")
        record = next(r for r in entries if r["source"] == "Start")
        record["state"] = "approved"
        record["translation"] = "Начать"
        stage = self.root / "stage"
        build(self.snapshot, entries, stage)
        target = self.root / "target"
        shutil.copytree(self.snapshot, target)
        (target / MARKER).touch()
        (target / "menu.csv").write_text("key,en\nbutton_start,Other\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Incompatible target"):
            apply(stage, target, dry_run=False)
        self.assertFalse((target / STATE).exists())

    def test_cli_smoke(self):
        catalog = self.root / "catalog.jsonl"
        index = self.root / "catalog.sqlite"
        self.assertEqual(main(["doctor"]), 0)
        self.assertEqual(main(["extract", str(self.snapshot), "--locale", "en", "--catalog", str(catalog), "--index", str(index)]), 0)
        self.assertEqual(main(["status", str(catalog)]), 0)
        self.assertEqual(main(["sync", str(self.snapshot), "--locale", "en", "--catalog", str(catalog), "--index", str(index), "--dry-run"]), 0)


if __name__ == "__main__":
    unittest.main()
