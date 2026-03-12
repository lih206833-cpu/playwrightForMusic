from __future__ import annotations

import csv
from pathlib import Path


def load_keywords(keyword: str | None, keywords_file: Path | None) -> list[str]:
    if keyword and keywords_file:
        raise ValueError("keyword and keywords_file are mutually exclusive")
    if not keyword and keywords_file is None:
        raise ValueError("keyword or keywords_file must be provided")

    if keywords_file is None:
        return _dedupe_preserve_order([keyword or ""])

    if not keywords_file.exists():
        raise ValueError(f"keywords file does not exist: {keywords_file}")

    suffix = keywords_file.suffix.lower()
    if suffix == ".csv":
        raw_items = _read_csv_keywords(keywords_file)
    else:
        raw_items = _read_txt_keywords(keywords_file)

    keywords = _dedupe_preserve_order(raw_items)
    if not keywords:
        raise ValueError("no valid keywords found in keywords file")
    return keywords


def _read_txt_keywords(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8-sig")
    return text.splitlines()


def _read_csv_keywords(path: Path) -> list[str]:
    rows: list[str] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        for index, row in enumerate(reader):
            if not row:
                continue
            first_col = row[0].strip()
            if index == 0 and first_col.casefold() == "keyword":
                continue
            rows.append(first_col)
    return rows


def _dedupe_preserve_order(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for item in values:
        normalized = item.strip()
        if not normalized or normalized.startswith("#"):
            continue
        key = normalized.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(normalized)
    return result
