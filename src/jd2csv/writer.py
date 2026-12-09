"""Stage 6: flatten records and write the two CSV files."""
from __future__ import annotations

import csv
import re
from pathlib import Path

LIST_SEP = " | "

JD_COLUMNS = [
    "source_file", "page_count", "ocr_used", "job_title", "company_name", "location", "work_mode",
    "employment_type", "department", "seniority_level", "exp_min_years", "exp_max_years", "education",
    "salary_min", "salary_max", "salary_currency", "salary_period", "required_skills", "preferred_skills",
    "responsibilities", "requirements", "preferred_qualifications", "benefits", "summary", "about_company",
    "application", "contact_email", "contact_phone", "apply_url", "posting_date", "deadline", "openings",
    "other_text", "extraction_confidence", "warnings",
]

ITEM_COLUMNS = ["source_file", "item_no", "page", "section", "heading", "item_type", "source", "text"]


def flat(value) -> str:
    """One clean single-line cell: lists joined with ' | ', no newlines, no 'None'."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple)):
        value = LIST_SEP.join(flat(v) for v in value if flat(v))
    s = str(value)
    if s.lower() in ("none", "nan"):
        return ""
    return re.sub(r"\s+", " ", s).strip()


def _flat_list_item(v) -> str:
    # a ' | ' inside an item would look like a separator: soften it
    return re.sub(r"\s+", " ", str(v)).replace(" | ", " / ").strip()


def flatten_record(rec: dict) -> dict[str, str]:
    out = {}
    for col in JD_COLUMNS:
        v = rec.get(col, "")
        if isinstance(v, (list, tuple)):
            v = LIST_SEP.join(_flat_list_item(x) for x in v if str(x).strip())
        out[col] = flat(v)
    return out


def write_csv(rows: list[dict], path: str | Path, columns: list[str]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:  # BOM so Excel shows ₹/€ correctly
        w = csv.DictWriter(fh, fieldnames=columns, quoting=csv.QUOTE_MINIMAL, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({c: flat(r.get(c, "")) for c in columns})
    return path
