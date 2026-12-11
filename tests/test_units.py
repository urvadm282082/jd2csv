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


def test_regressions_from_real_jd():
    """Patterns seen in a real corporate JD (ADP Business Analyst)."""
    from jd2csv.extract import CURRENCY_RE
    from jd2csv.pipeline import convert_text

    assert CURRENCY_RE.search("an inclusive workplace") is None  # 'lac' inside 'place'
    assert parse_salary("DiversityInc Top 50 Company") is None
    text = """Let's build what's next.
Globex is hiring a Business Analyst within the Process Excellence team (PEX)
In this role, you would own process improvement projects for the Majors US & Canada business unit and work
with partners across regions to deliver them on time with a strong focus on quality.
Graduate/ Post Graduate degree would certainly be the best fit.

WHAT YOU'LL DO:
- Map processes and apply Lean Six Sigma and Kaizen techniques
- Ensure activities align with US/Canada & India

Key Skill Sets/Experience:
- Minimum 2-3 years of experience in process improvement
- Must have good communication skills – both written and verbal.

YOU'LL LOVE WORKING HERE BECAUSE YOU CAN:
- Team collaboration. We respect each other.

Equal Employment Opportunity at Globex: Globex is committed to equal employment opportunities for everyone.
"""
    row, _ = convert_text(text, "regression.txt", learn=False)
    assert row["job_title"] == "Business Analyst"
    assert row["company_name"] == "Globex"
    assert row["department"] == "Process Excellence"
    assert row["location"] == ""  # 'US & Canada business unit' is not the job location
    assert row["education"] == "Graduate/ Post Graduate degree"
    assert (row["exp_min_years"], row["exp_max_years"]) == ("2", "3")
    assert "Lean Six Sigma" in row["required_skills"] and "Kaizen" in row["required_skills"]
    assert "| Lean |" not in f"| {row['required_skills']} |"
    assert "Must have good communication skills – both written and verbal." in row["requirements"]
    assert "Team collaboration" in row["benefits"]
    assert "equal employment" in row["other_text"]
    assert row["salary_min"] == ""
