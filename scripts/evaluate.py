"""Measure accuracy on your own labelled JDs.

1. Convert a folder:         jd2csv convert my_jds/ -o predicted.csv --no-learn
2. Copy predicted.csv to truth.csv and fix every wrong cell by hand.
3. Score:                    python scripts/evaluate.py predicted.csv truth.csv

Text fields score as exact matches (case- and space-insensitive); list fields (' | ') score
precision / recall / F1 over their items.
"""
from __future__ import annotations

import csv
import re
import sys
from collections import defaultdict

LIST_FIELDS = {"required_skills", "preferred_skills", "responsibilities", "requirements",
               "preferred_qualifications", "benefits", "education"}
SKIP = {"source_file", "page_count", "ocr_used", "extraction_confidence", "warnings"}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def main(pred_path: str, truth_path: str) -> None:
    pred = {r["source_file"]: r for r in csv.DictReader(open(pred_path, encoding="utf-8-sig"))}
    truth = {r["source_file"]: r for r in csv.DictReader(open(truth_path, encoding="utf-8-sig"))}
    exact: dict[str, list[int]] = defaultdict(list)
    tp: dict[str, int] = defaultdict(int)
    fp: dict[str, int] = defaultdict(int)
    fn: dict[str, int] = defaultdict(int)
    for name, t in truth.items():
        p = pred.get(name, {})
        for field, tv in t.items():
            if field in SKIP:
                continue
            pv = p.get(field, "")
            if field in LIST_FIELDS:
                ts = {norm(x) for x in tv.split("|") if x.strip()}
                ps = {norm(x) for x in pv.split("|") if x.strip()}
                tp[field] += len(ts & ps)
                fp[field] += len(ps - ts)
                fn[field] += len(ts - ps)
            else:
                exact[field].append(int(norm(tv) == norm(pv)))
    print(f"{'field':28} score")
    for f, v in sorted(exact.items()):
        print(f"{f:28} {sum(v) / len(v):6.1%}  (exact, n={len(v)})")
    for f in sorted(tp.keys() | fn.keys()):
        prec = tp[f] / (tp[f] + fp[f]) if tp[f] + fp[f] else 1.0
        rec = tp[f] / (tp[f] + fn[f]) if tp[f] + fn[f] else 1.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        print(f"{f:28} {f1:6.1%}  (F1; P={prec:.0%} R={rec:.0%})")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
