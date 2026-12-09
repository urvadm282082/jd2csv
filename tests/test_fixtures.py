"""End-to-end checks: every fixture converts to the expected CSV row."""
from __future__ import annotations

import csv
import shutil
from pathlib import Path

import pytest

from jd2csv import JD_COLUMNS, convert
from expected import EXPECTED

FIX = Path(__file__).parent / "fixtures"
TESSERACT = shutil.which("tesseract") is not None


@pytest.fixture(scope="module")
def rows(tmp_path_factory):
    if not (FIX / "01_single_column.pdf").exists():
        import subprocess
        import sys

        subprocess.run([sys.executable, str(Path(__file__).parents[1] / "scripts" / "make_fixtures.py"), str(FIX)],
                       check=True)
    out = tmp_path_factory.mktemp("out")
    convert(FIX, out / "jobs.csv", out / "items.csv", learn=False, model_dir=out / "model")
    with open(out / "jobs.csv", encoding="utf-8-sig") as fh:
        data = {r["source_file"]: r for r in csv.DictReader(fh)}
    data["__items__"] = list(csv.DictReader(open(out / "items.csv", encoding="utf-8-sig")))
    data["__header__"] = open(out / "jobs.csv", encoding="utf-8-sig").readline().strip().split(",")
    return data


def test_columns_fixed_and_flat(rows):
    assert rows["__header__"] == JD_COLUMNS
    for name in EXPECTED:
        for v in rows[name].values():
            assert "\n" not in v and "\r" not in v
            assert v.lower() not in ("none", "nan")


@pytest.mark.parametrize("name", list(EXPECTED))
def test_fixture(rows, name):
    if name in ("03_scanned.pdf", "06_image_text.pdf") and not TESSERACT:
        pytest.skip("tesseract not installed")
    row = rows[name]
    for field, exp in EXPECTED[name].items():
        if field == "_absent":
            blob = " ".join(row.values()).lower()
            for bad in exp:
                assert bad.lower() not in blob, f"hidden text leaked: {bad}"
        elif field == "_absent_in":
            for f, bads in exp.items():
                for bad in bads:
                    assert bad not in row[f]
        elif isinstance(exp, int):  # number of list items
            items = [x for x in row[field].split(" | ") if x]
            assert len(items) >= exp, f"{field}: expected >= {exp} items, got {items}"
        elif isinstance(exp, list):
            got = {x.strip().lower() for x in row[field].split("|")}
            missing = [e for e in exp if e.lower() not in got]
            assert not missing, f"{field}: missing {missing} in {row[field]!r}"
        elif exp.startswith("~"):
            assert exp[1:].lower() in row[field].lower(), f"{field}: {row[field]!r}"
        else:
            assert row[field].lower() == exp.lower(), f"{field}: expected {exp!r}, got {row[field]!r}"


def test_items_csv(rows):
    items = rows["__items__"]
    assert {"source_file", "section", "text"} <= set(items[0])
    secs = {i["section"] for i in items if i["source_file"] == "01_single_column.pdf"}
    assert {"header", "responsibilities", "requirements", "preferred", "benefits"} <= secs
