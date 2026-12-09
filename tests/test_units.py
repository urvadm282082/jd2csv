"""Unit tests for the individual stages."""
from __future__ import annotations

from jd2csv.extract import find_skills, parse_experience, parse_salary
from jd2csv.layout import find_gutters, normalize_text, remove_hidden_layers
from jd2csv.models import Block, Page
from jd2csv.sections import canonical_section, classify_text
from jd2csv.writer import flatten_record


def test_salary_parsing():
    assert parse_salary("₹18 - 25 LPA") == {"salary_min": 1800000, "salary_max": 2500000,
                                            "salary_currency": "INR", "salary_period": "year"}
    s = parse_salary("$35 - $45 per hour")
    assert (s["salary_min"], s["salary_max"], s["salary_currency"], s["salary_period"]) == (35, 45, "USD", "hour")
    s = parse_salary("INR 3,00,000 - 4,20,000 per annum")
    assert (s["salary_min"], s["salary_max"]) == (300000, 420000)
    s = parse_salary("$120k - $150k")
    assert (s["salary_min"], s["salary_max"], s["salary_period"]) == (120000, 150000, "year")
    assert parse_salary("€60,000 annually")["salary_currency"] == "EUR"
    assert parse_salary("718 - 25 LPA")["salary_min"] == 1800000  # OCR read ₹ as 7


def test_experience_parsing():
    assert parse_experience("5-8 years of experience") == (5, 8)
    assert parse_experience("4 to 7 years") == (4, 7)
    assert parse_experience("minimum of three years") == (3, None)
    assert parse_experience("6+ yrs") == (6, None)
    assert parse_experience("Freshers welcome") == (0, 0)


def test_skills():
    s = find_skills("Strong knowledge of PostgreSQL, Redis and Kafka; C++ and C# a plus. Go beyond the call.")
    assert {"PostgreSQL", "Redis", "Kafka", "C++", "C#"} <= set(s)
    assert "Go" not in s  # 'Go beyond' is not the language
    assert "Go" in find_skills("Python, Go, Rust")
    assert "JavaScript" not in find_skills("Java developer")


def test_sections():
    assert canonical_section("Key Responsibilities:") == "responsibilities"
    assert canonical_section("WHAT YOU'LL DO") == "responsibilities"
    assert canonical_section("Preferred Qualifications") == "preferred"
    assert canonical_section("About Acme Technologies") == "about_company"
    assert canonical_section("Perks & Benefits") == "benefits"
    assert canonical_section("Senior Backend Engineer") is None
    assert classify_text("Design and build REST APIs") == "responsibilities"
    assert classify_text("Experience with Kubernetes is a plus") == "preferred"


def test_hidden_layers_removed():
    p = Page(1, 600, 800)
    p.blocks = [
        Block("Visible text here", bbox=(50, 50, 200, 62)),
        Block("Visible text here", bbox=(50, 50, 200, 62), alpha=0),  # invisible OCR layer
        Block("stuffed keywords", bbox=(50, 700, 200, 712), alpha=0),
        Block("white hidden", bbox=(50, 600, 200, 612), color=0xFFFFFF),
        Block("Visible text here", bbox=(50.4, 50, 200.4, 62)),  # fake bold duplicate
    ]
    remove_hidden_layers(p)
    assert [b.text for b in p.blocks] == ["Visible text here"]


def test_two_columns_detected():
    blocks = [Block(f"left {i}", bbox=(40, 100 + i * 20, 180, 112 + i * 20)) for i in range(8)]
    blocks += [Block(f"right {i}", bbox=(220, 100 + i * 20, 560, 112 + i * 20)) for i in range(8)]
    g = find_gutters(blocks, 600)
    assert len(g) == 1 and 180 < g[0] < 220


def test_flat_output():
    row = flatten_record({"job_title": "A\nB", "required_skills": ["x", "y | z"], "summary": None})
    assert row["job_title"] == "A B"
    assert row["required_skills"] == "x | y / z"
    assert row["summary"] == ""
    assert normalize_text("ﬁnance  team’s") == "finance team's"
