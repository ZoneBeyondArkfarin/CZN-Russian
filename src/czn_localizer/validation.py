"""Technical validation; literary review and on-device testing remain separate."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

# Conservative checks that do not pretend to parse every engine's full syntax.
PLACEHOLDERS = re.compile(r"\{\{[^{}]+\}\}|\{(?:\d+|[A-Za-z_][\w.]*)(?:![rsa])?(?::[^{}]+)?\}|%(?:\d+\$)?[-+0 #]*\d*(?:\.\d+)?[sdifuxX]|%\d+|\\[nrt]")
TAG = re.compile(r"</?[A-Za-z][^<>]*?>")
NUMBER = re.compile(r"(?<![\w])[-+]?\d+(?:[.,]\d+)?%?(?![\w])")
BAD_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u202a-\u202e\u2066-\u2069\ufffd]")
CYRILLIC = re.compile(r"[А-Яа-яЁё]")


def check_record(record: dict[str, Any], max_length: int = 180, glossary: list[dict[str, str]] | None = None) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    if record["state"] == "archived":
        return issues
    source = record["source"]
    translation = record["translation"]
    rid = record["id"]

    def issue(level: str, code: str, message: str) -> None:
        issues.append({"id": rid, "level": level, "code": code, "message": message})

    if record["state"] != "approved":
        issue("warning", "review_pending", f"Translation not approved (state: {record['state']})")
    if not translation:
        issue("warning", "missing", "Translation is empty")
        return issues
    if Counter(PLACEHOLDERS.findall(source)) != Counter(PLACEHOLDERS.findall(translation)):
        issue("error", "placeholder", "Variable or escape sequence mismatch")
    if Counter(TAG.findall(source)) != Counter(TAG.findall(translation)):
        issue("error", "format_tag", "Formatting tag mismatch")
    if Counter(NUMBER.findall(source)) != Counter(NUMBER.findall(translation)):
        issue("warning", "number", "Numbers changed: game mechanics or context need manual review")
    if BAD_CONTROL.search(translation):
        issue("error", "unicode", "Replacement character or illegal control character")
    if not CYRILLIC.search(translation):
        issue("warning", "cyrillic", "No Cyrillic in translation; check names and expected language")
    if len(translation) > max_length:
        issue("warning", "length", f"UI text exceeds configured limit ({len(translation)} > {max_length})")
    byte_budget = record.get("max_utf8_bytes")
    if byte_budget is not None:
        if not isinstance(byte_budget, int) or isinstance(byte_budget, bool) or byte_budget < 0:
            issue("error", "byte_budget", "Invalid UTF-8 byte budget")
        elif len(translation.encode("utf-8")) > byte_budget:
            issue("error", "byte_budget", f"Translation exceeds byte budget: {len(translation.encode('utf-8'))} > {byte_budget}")
    for term in glossary or []:
        source_term, target_term = term.get("source", ""), term.get("target", "")
        if source_term and target_term and source_term.casefold() in source.casefold() and target_term.casefold() not in translation.casefold():
            issue("warning", "term", f"Expected glossary equivalent of {source_term!r}: {target_term!r}")
    return issues


def validate(entries: list[dict[str, Any]], max_length: int = 180, glossary: list[dict[str, str]] | None = None) -> list[dict[str, str]]:
    return [issue for rec in entries for issue in check_record(rec, max_length, glossary)]
