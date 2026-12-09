"""Glue: file -> Document -> clean layout -> sections -> fields -> flat rows (-> learn)."""
from __future__ import annotations

from pathlib import Path

from . import ingest, layout, learning, sections
from .extract import extract
from .models import Document
from .writer import ITEM_COLUMNS, JD_COLUMNS, flatten_record, write_csv

CORE_FIELDS = ["job_title", "company_name", "location", "employment_type", "required_skills",
               "responsibilities", "requirements"]


def get_learner(model_dir: str | Path | None = None, use_model: bool = True) -> learning.Learner | None:
    """Activate the learning model (or switch it off with ``use_model=False``)."""
    learning.ACTIVE = learning.Learner(model_dir) if use_model else None
    return learning.ACTIVE


def process_document(doc: Document, learn: bool = True) -> tuple[dict[str, str], list[dict[str, str]]]:
    layout.process(doc)
    sections.assign_sections(doc)
    ex = extract(doc)

    rec: dict = {"source_file": doc.source_file, "page_count": len(doc.pages), "ocr_used": doc.ocr_used}
    rec.update(ex.values)
    filled = [ex.conf[f] for f in CORE_FIELDS if f in ex.values]
    rec["extraction_confidence"] = round(sum(filled) / len(CORE_FIELDS), 2) if filled else 0.0
    rec["warnings"] = list(dict.fromkeys(doc.warnings + ex.warnings))
    row = flatten_record(rec)

    if learn and learning.ACTIVE is not None:
        learning.ACTIVE.learn_from_document(doc, row, ex.kv, ex.unknown_labels)

    items = []
    for i, b in enumerate(doc.all_blocks(), 1):
        items.append({
            "source_file": doc.source_file, "item_no": i, "page": b.page, "section": b.section,
            "heading": b.heading, "item_type": b.block_type, "source": b.source, "text": b.text,
        })
    return row, items


def convert_file(path: str | Path, ocr: str = "auto", learn: bool = True) -> tuple[dict[str, str], list[dict[str, str]]]:
    return process_document(ingest.load(path, ocr), learn)


def convert_text(text: str, name: str = "pasted_text", learn: bool = True) -> tuple[dict[str, str], list[dict[str, str]]]:
    return process_document(ingest.load_text(text, name), learn)


def iter_inputs(path: str | Path) -> list[Path]:
    p = Path(path)
    if p.is_dir():
        return sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in ingest.SUPPORTED_EXTS
                      and not f.name.upper().startswith("README") and not f.name.startswith("."))
    return [p]


def convert(path: str | Path, out_csv: str | Path | None = None, items_csv: str | Path | None = None,
            ocr: str = "auto", learn: bool = True, model_dir: str | Path | None = None,
            use_model: bool = True) -> tuple[list[dict], list[dict]]:
    """Convert a file or a folder. Optionally write the main CSV and the per-item CSV."""
    if use_model and (learning.ACTIVE is None or (model_dir and Path(model_dir) != learning.ACTIVE.dir)):
        get_learner(model_dir)
    elif not use_model:
        learning.ACTIVE = None
    rows, items = [], []
    for f in iter_inputs(path):
        try:
            r, it = convert_file(f, ocr, learn)
            rows.append(r)
            items += it
        except Exception as e:  # keep going on bad files, report them in the CSV
            rows.append({"source_file": f.name, "warnings": f"failed: {type(e).__name__}: {e}"})
    if out_csv:
        write_csv(rows, out_csv, JD_COLUMNS)
    if items_csv:
        write_csv(items, items_csv, ITEM_COLUMNS)
    return rows, items
