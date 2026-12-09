"""The model must improve as it sees more JDs, and corrections must win."""
from __future__ import annotations

import csv

from jd2csv import learning
from jd2csv.pipeline import convert_text, get_learner

TEMPLATE = """{title}
{company}
Base: {city}
Tech Stack: Python, Temporal, PostgreSQL

## Your Mission
- {r1}
- Write well tested code and review pull requests from teammates

## Your Toolkit
- {q1}
- Strong experience with distributed systems and message queues

## Benefits
- Health insurance
"""
DOCS = [
    dict(title="Platform Engineer", company="Contoso Ltd", city="Kochi", r1="Build workflow services",
         q1="4+ years of backend development experience"),
    dict(title="Backend Developer", company="Fabrikam Inc", city="Kochi", r1="Design APIs for partner banks",
         q1="Experience with Go or Python in production"),
    dict(title="Software Engineer", company="Northwind Labs", city="Indore", r1="Own the billing service",
         q1="6+ years of software engineering experience"),
]


def test_learns_skills_headings_labels(tmp_path):
    lr = get_learner(tmp_path)
    try:
        convert_text(TEMPLATE.format(**DOCS[0]), "a.txt")
        assert lr.memory["skills"] == []  # one sighting is not enough
        convert_text(TEMPLATE.format(**DOCS[1]), "b.txt")
        assert "Temporal" in lr.memory["skills"]
        assert lr.memory["headings"].get("your toolkit") == "requirements"
        assert lr.memory["labels"].get("base") == "location"
        row, _ = convert_text(TEMPLATE.format(**DOCS[2]), "c.txt")
        assert row["location"] == "Indore"
        assert "Temporal" in row["required_skills"]
        assert "6+ years" in row["requirements"]
        # same document twice is not learned twice
        before = lr.memory["stats"]["auto_docs"]
        convert_text(TEMPLATE.format(**DOCS[2]), "c.txt")
        assert lr.memory["stats"]["auto_docs"] == before
    finally:
        learning.ACTIVE = None


def test_persists_between_runs(tmp_path):
    lr = get_learner(tmp_path)
    lr.teach("skill", "Zig")
    lr.teach("heading", "Stuff you'll touch", "skills")
    again = get_learner(tmp_path)
    assert "Zig" in again.skills and again.heading_section("Stuff you'll touch") == "skills"
    learning.ACTIVE = None


def test_corrections_override(tmp_path):
    lr = get_learner(tmp_path)
    text = "Weekly pizza with the founders"
    items = tmp_path / "items.csv"
    with open(items, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["section", "item_type", "text"])
        w.writeheader()
        for _ in range(3):
            w.writerow({"section": "benefits", "item_type": "list_item", "text": text})
        w.writerow({"section": "requirements", "item_type": "heading", "text": "What gets you hired"})
    lr.learn_items_csv(items)
    assert lr.predict([text])[0][0] == "benefits"
    assert lr.heading_section("What gets you hired") == "requirements"
    learning.ACTIVE = None
