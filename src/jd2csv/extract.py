"""Stage 5: hybrid field extraction (key/value labels + regex rules + spaCy NER + skills gazetteer)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources

from rapidfuzz import fuzz

from .models import Block, Document

# --------------------------------------------------------------------------- label synonyms
LABELS: dict[str, list[str]] = {
    "job_title": ["job title", "title", "position", "role", "designation", "job role", "position title",
                  "opening", "job position", "post", "vacancy", "job description", "jd", "job name"],
    "company_name": ["company", "organization", "organisation", "employer", "company name", "client",
                     "hiring company", "firm"],
    "location": ["location", "job location", "work location", "city", "based in", "office location",
                 "place of work", "locations", "base location", "office"],
    "work_mode": ["work mode", "workplace type", "work type", "workplace", "work model", "mode of work",
                  "remote", "work arrangement", "work setup", "mode"],
    "employment_type": ["employment type", "job type", "type", "employment", "contract type", "engagement",
                        "position type", "type of employment", "nature of job", "job category"],
    "department": ["department", "team", "function", "division", "business unit", "functional area", "dept"],
    "experience": ["experience", "experience required", "work experience", "exp", "years of experience",
                   "experience level", "total experience", "relevant experience", "min experience", "experience range"],
    "education": ["education", "qualification", "educational qualification", "degree", "qualifications",
                  "education required", "minimum qualification"],
    "salary": ["salary", "compensation", "ctc", "pay", "salary range", "package", "remuneration", "pay range",
               "stipend", "base salary", "annual salary", "salary package", "budget", "pay scale", "rate"],
    "seniority_level": ["seniority", "level", "seniority level", "career level", "job level", "grade", "band"],
    "posting_date": ["posted", "posted on", "date posted", "posting date", "published", "date", "published on"],
    "deadline": ["deadline", "apply by", "last date", "closing date", "application deadline",
                 "last date to apply", "apply before", "closes"],
    "skills": ["skills", "key skills", "required skills", "tech stack", "technologies", "skill set",
               "primary skills", "mandatory skills", "must have skills", "technical skills", "tools"],
    "preferred_skills": ["preferred skills", "nice to have", "good to have", "secondary skills", "desired skills"],
    "apply_url": ["apply", "apply at", "apply here", "application link", "how to apply", "apply online", "link"],
    "contact_email": ["email", "contact email", "e-mail", "mail", "send your cv to", "send resume to"],
    "contact_phone": ["phone", "contact number", "mobile", "tel", "telephone", "contact no", "phone number"],
    "openings": ["openings", "no of openings", "number of openings", "vacancies", "positions", "no. of positions"],
}
LABEL_LOOKUP = [(syn, f) for f, syns in LABELS.items() for syn in syns]

TITLE_WORDS = (
    "engineer", "developer", "manager", "analyst", "scientist", "designer", "architect", "consultant",
    "specialist", "lead", "director", "head", "intern", "associate", "executive", "officer", "administrator",
    "coordinator", "representative", "technician", "accountant", "writer", "editor", "strategist", "programmer",
    "tester", "qa", "sre", "devops", "recruiter", "assistant", "advisor", "partner", "owner", "president",
    "vp", "chief", "supervisor", "operator", "agent", "trainee", "fellow", "researcher", "marketer", "nurse",
    "teacher", "instructor", "counsel", "attorney", "auditor", "controller", "planner", "buyer", "clerk",
    "producer", "artist", "full stack", "backend", "frontend", "product", "data", "software",
)
CASE_SENSITIVE = {"Go", "R", "C", "Swift", "Rust", "Dart", "Julia", "Ruby", "Sketch", "Spring", "Express",
                  "Node", "Shell", "Lambda", "Oracle", "Spark", "AI", "ML", "TS", "JS", "SAP", "SEO", "SEM",
                  "Excel", "Lua", "Hive", "Helm", "Git", "Sales", "LLM", "LLMs", "NLP", "OOP", "OOPs", "DSA", "SRE",
                  "Lean", "BPI", "BPM", "RPA"}
NEEDS_LIST_CONTEXT = {"Go", "R", "C", "Swift", "Rust", "Dart", "Julia", "Ruby", "Sketch", "Spring", "Express",
                      "Node", "Shell", "Lambda", "Oracle", "Spark", "Lua", "Hive", "Helm", "Sales"}
SKILL_SECTIONS = {"header", "requirements", "responsibilities", "summary", "other", "skills", ""}
NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20}

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+", re.I)
PHONE_RE = re.compile(r"(?<![\w])(\+?\d[\d\s().-]{8,}\d)(?![\w])")
DATE_RE = re.compile(
    r"\b(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|"
    r"\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\.?,?\s+\d{4}|[A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4})\b"
)
WORK_MODE_RE = re.compile(
    r"\b(fully[- ]remote|remote[- ]first|100% remote|remote|hybrid|on[- ]?site|in[- ]office|work from home|wfh|"
    r"work from office|wfo|office[- ]based)\b", re.I
)
EMP_TYPE_RE = re.compile(
    r"\b(full[- ]?time|part[- ]?time|contract(?:ual)?|contract[- ]to[- ]hire|internship|intern|temporary|"
    r"temp|freelance|permanent|fixed[- ]term|apprenticeship)\b", re.I
)
_FRAG = r"(?:[^.;|\n]|\.(?=\w))"  # allow dots inside abbreviations such as B.Sc
EDU_LONG_RE = re.compile(
    r"\b(bachelor'?s?|master'?s?|doctorate|ph\.?\s?d\.?|graduate degree|undergraduate degree|diploma|"
    r"associate'?s? degree|any graduate|graduate\s*/\s*post[- ]?graduate(?: degree)?|post[- ]?graduate(?: degree)?|"
    r"(?:university|college|engineering|computer science) degree|degree (?:in|from))\b" + _FRAG + r"{0,90}", re.I
)
EDU_SHORT_RE = re.compile(
    r"\b(B\.\s?Tech|BTech|B\.E\.?|BE|M\.E\.?|M\.\s?Tech|MTech|B\.\s?Sc|BSc|M\.\s?Sc|MSc|BCA|MCA|MBA|PGDM|"
    r"B\.\s?Com|BCom|M\.\s?Com|MCom|BBA|B\.A\.|M\.A\.|CA|CFA|CPA|Ph\.?D)\b" + _FRAG + r"{0,60}"
)
CORP_RE = re.compile(r"\b(Inc\.?|Ltd\.?|LLC|LLP|Limited|Corporation|Corp\.?|Technologies|Technology|Labs|"
                     r"Solutions|Pvt\.?|GmbH|Software|Systems|Group|Health|Enterprises|Industries|Bank|"
                     r"Consulting|Services|Studios|AG|SA|PLC|Co\.)(?![\w])")
CURRENCY_RE = re.compile(r"(₹|\$|€|£|\b(?:rs\.?(?=\s?\d)|inr|usd|us\$|eur|gbp|aed|sgd|cad|aud|lpa|lakhs?|lacs?|crores?)\b)", re.I)
SALARY_KW_RE = re.compile(r"\b(salary|compensation|ctc|pay|stipend|package|remuneration|lpa|per annum|"
                          r"per hour|/hr|per month|base)\b", re.I)


@dataclass
class Extracted:
    values: dict[str, object] = field(default_factory=dict)
    conf: dict[str, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    kv: dict[str, str] = field(default_factory=dict)
    unknown_labels: dict[str, str] = field(default_factory=dict)

    def set(self, key: str, value, conf: float, overwrite: bool = False) -> None:
        if value in (None, "", []) :
            return
        if key in self.values and not overwrite and self.conf.get(key, 0) >= conf:
            return
        self.values[key] = value
        self.conf[key] = conf


# --------------------------------------------------------------------------- resources
@lru_cache(maxsize=1)
def load_skills() -> list[tuple[str, re.Pattern, bool]]:
    text = resources.files("jd2csv.data").joinpath("skills.txt").read_text(encoding="utf-8")
    patterns: list[tuple[str, re.Pattern, bool]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        names = [n.strip() for n in line.split("|") if n.strip()]
        canonical = names[0]
        for alias in names:
            flags = 0 if (alias in CASE_SENSITIVE or len(alias) <= 2) else re.I
            pat = re.compile(rf"(?<![\w+#.]){re.escape(alias)}(?![\w+#]|\.\w)", flags)
            patterns.append((canonical, pat, alias in NEEDS_LIST_CONTEXT))
    return patterns


@lru_cache(maxsize=1)
def load_locations() -> list[str]:
    text = resources.files("jd2csv.data").joinpath("locations.txt").read_text(encoding="utf-8")
    locs = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith("#")]
    return sorted(locs, key=len, reverse=True)


@lru_cache(maxsize=1)
def load_nlp():
    try:
        import spacy

        return spacy.load("en_core_web_sm", disable=["lemmatizer"])
    except Exception:
        return None


# --------------------------------------------------------------------------- small parsers
def match_label(label: str) -> str | None:
    from . import learning

    if learning.ACTIVE is not None and learning.ACTIVE.label_field(label):
        return learning.ACTIVE.label_field(label)
    l = re.sub(r"[^a-z0-9 ./]+", " ", label.lower()).strip()
    l = re.sub(r"\s+", " ", l)
    if not l or len(l.split()) > 6:
        return None
    for syn, f in LABEL_LOOKUP:
        if l == syn:
            return f
    best = max(LABEL_LOOKUP, key=lambda x: fuzz.ratio(l, x[0]))
    return best[1] if fuzz.ratio(l, best[0]) >= 90 else None


def key_values(blocks: list[Block], unknown: dict[str, str] | None = None) -> dict[str, str]:
    """Collect 'Label: value' pairs. Labels that map to no field go into ``unknown`` (for learning)."""
    kv: dict[str, str] = {}
    for b in blocks:
        pairs: list[tuple[str, str]] = []
        if b.style == "inline_heading":
            pairs.append((b.heading, b.text))
        elif b.block_type == "table_row" and ";" in b.text and ":" in b.text:
            for part in b.text.split(";"):
                if ":" in part:
                    k, v = part.split(":", 1)
                    pairs.append((k, v))
        else:
            for part in re.split(r"\s+[|·•]\s+|\s{3,}", b.text):
                m = re.match(r"^\s*([A-Za-z][A-Za-z0-9 /&().'-]{0,35}?)\s*:\s*(.+)$", part)
                if m:
                    pairs.append((m.group(1), m.group(2)))
        for k, v in pairs:
            f = match_label(k)
            v = v.strip().strip("|").strip()
            if f and v and f not in kv and len(v) < 250:
                kv[f] = v
            elif f is None and unknown is not None and v and len(k.split()) <= 4 and len(v) < 120:
                unknown.setdefault(k.strip(), v)
    return kv


def parse_experience(text: str) -> tuple[float | None, float | None]:
    t = text.lower()
    for w, n in NUM_WORDS.items():
        t = re.sub(rf"\b{w}\b", str(n), t)
    yrs = r"(?:years?|yrs?)"
    m = re.search(rf"(\d{{1,2}}(?:\.\d)?)\s*\+?\s*(?:-|–|—|to)\s*(\d{{1,2}}(?:\.\d)?)\s*\+?\s*{yrs}", t)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(rf"(?:minimum|min\.?|at least|over|more than|above)\s*(?:of\s*)?(\d{{1,2}}(?:\.\d)?)\s*\+?\s*{yrs}", t)
    if m:
        return float(m.group(1)), None
    m = re.search(rf"(\d{{1,2}}(?:\.\d)?)\s*\+\s*{yrs}", t)
    if m:
        return float(m.group(1)), None
    m = re.search(rf"(\d{{1,2}}(?:\.\d)?)\s*{yrs}", t)
    if m:
        return float(m.group(1)), None
    if re.search(r"\b(fresher|freshers|no experience|entry[- ]level|0 years)\b", t):
        return 0.0, 0.0
    return None, None


_MULT = {"k": 1e3, "lpa": 1e5, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "l": 1e5,
         "cr": 1e7, "crore": 1e7, "crores": 1e7, "m": 1e6, "mn": 1e6, "million": 1e6}


def parse_salary(text: str) -> dict[str, object] | None:
    t = text.replace("–", "-").replace("—", "-")
    low = t.lower()
    currency = ""
    if re.search(r"₹|\brs\.?\s?\d|\binr\b|\blpa\b|\blakhs?\b|\blacs?\b|\bcrores?\b", low):
        currency = "INR"
    elif re.search(r"€|\beur\b", low):
        currency = "EUR"
    elif re.search(r"£|\bgbp\b", low):
        currency = "GBP"
    elif re.search(r"\baed\b", low):
        currency = "AED"
    elif re.search(r"\bsgd\b|s\$", low):
        currency = "SGD"
    elif re.search(r"\bcad\b|c\$", low):
        currency = "CAD"
    elif re.search(r"\baud\b|a\$", low):
        currency = "AUD"
    elif re.search(r"\$|\busd\b", low):
        currency = "USD"

    num = r"(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    mult = r"\s*(k|lpa|lakhs?|lacs?|l|cr|crores?|mn|million|m)?\b"
    rng = re.search(rf"{num}{mult}\s*(?:-|to)\s*(?:₹|rs\.?|inr|\$|usd|€|£)?\s*{num}{mult}", low)
    single = re.search(rf"{num}{mult}", low)
    if rng:
        a, ma, b, mb = rng.group(1), rng.group(2), rng.group(3), rng.group(4)
    elif single:
        a, ma, b, mb = single.group(1), single.group(2), None, None
    else:
        return None

    def val(x: str | None, m: str | None) -> float | None:
        if x is None:
            return None
        v = float(x.replace(",", ""))
        return v * _MULT.get(m or "", 1)

    ma = ma or mb
    mb = mb or ma
    lo, hi = val(a, ma), val(b, mb)
    if lo and hi and lo > hi:
        # OCR often reads the rupee sign as a leading 7 or 2 ("₹18" -> "718")
        fixed = val(a[1:], ma) if len(a) > 1 else None
        lo = fixed if fixed and fixed <= hi else min(lo, hi)
    if lo is None or lo == 0:
        return None
    period = ""
    if re.search(r"per annum|annual|annually|/\s?yr|/\s?year|a year|per year|\bp\.?a\.?\b|\blpa\b|\bctc\b", low):
        period = "year"
    elif re.search(r"per month|/\s?month|monthly|/\s?mo\b|\bp\.?m\.?\b", low):
        period = "month"
    elif re.search(r"per hour|/\s?hr|/\s?hour|hourly|an hour", low):
        period = "hour"
    elif re.search(r"per day|/\s?day|daily", low):
        period = "day"
    elif re.search(r"per week|/\s?week|weekly", low):
        period = "week"
    elif currency == "INR" and re.search(r"lakh|lac|lpa|crore", low):
        period = "year"
    elif lo >= 20000:
        period = "year"
    elif currency in ("USD", "EUR", "GBP") and lo < 500:
        period = "hour"
    if lo < 10 and not (ma or mb):
        return None  # a bare small number is not a salary
    if not currency and not (ma or mb) and not SALARY_KW_RE.search(low):
        return None
    return {
        "salary_min": int(round(lo)),
        "salary_max": int(round(hi)) if hi else "",
        "salary_currency": currency,
        "salary_period": period,
    }


def parse_date(text: str) -> str:
    import dateparser

    m = DATE_RE.search(text)
    if not m:
        return ""
    d = dateparser.parse(m.group(1), settings={"DATE_ORDER": "DMY", "PREFER_DAY_OF_MONTH": "first"})
    return d.date().isoformat() if d else ""


@lru_cache(maxsize=8)
def _learned_skill_patterns(skills: tuple[str, ...]) -> list[tuple[str, re.Pattern, bool]]:
    return [(s, re.compile(rf"(?<![\w+#.]){re.escape(s)}(?![\w+#]|\.\w)", re.I), False) for s in skills]


def all_skill_patterns() -> list[tuple[str, re.Pattern, bool]]:
    from . import learning

    pats = load_skills()
    if learning.ACTIVE is not None and learning.ACTIVE.skills:
        pats = pats + _learned_skill_patterns(tuple(learning.ACTIVE.skills))
    return pats


def all_locations() -> list[str]:
    from . import learning

    locs = load_locations()
    if learning.ACTIVE is not None and learning.ACTIVE.locations:
        locs = sorted(set(locs) | set(learning.ACTIVE.locations), key=len, reverse=True)
    return locs


def find_skills(text: str) -> list[str]:
    found: list[tuple[int, str]] = []
    seen: set[str] = set()
    for canonical, pat, needs_ctx in all_skill_patterns():
        for m in pat.finditer(text):
            if needs_ctx:
                before = text[max(0, m.start() - 6):m.start()]
                after = text[m.end():m.end() + 6]
                if not (re.search(r"[,/(&]\s*$|\band\s*$|\bor\s*$|:\s*$", before)
                        or re.match(r"^\s*[,/)&]|^\s+(and|or)\b", after)):
                    continue
            if canonical.lower() not in seen:
                seen.add(canonical.lower())
                found.append((m.start(), canonical))
            break
    return [s for _, s in sorted(found)]


def split_list(value: str) -> list[str]:
    parts = re.split(r"\s*(?:,|;|\||/(?!\w{1,3}\b)|\band\b|•)\s*", value)
    return [p.strip(" .") for p in parts if p.strip(" .") and len(p.split()) <= 5]


def norm_work_mode(s: str) -> str:
    s = s.lower()
    if "hybrid" in s:
        return "Hybrid"
    if any(w in s for w in ("remote", "home", "wfh")):
        return "Remote"
    if any(w in s for w in ("site", "office", "wfo")):
        return "On-site"
    return ""


def norm_emp_type(s: str) -> str:
    s = s.lower().replace(" ", "-")
    mapping = [("contract-to-hire", "Contract-to-hire"), ("full", "Full-time"), ("permanent", "Full-time"),
               ("part", "Part-time"), ("intern", "Internship"), ("apprentice", "Internship"),
               ("contract", "Contract"), ("fixed-term", "Contract"), ("temp", "Temporary"),
               ("freelance", "Freelance")]
    for k, v in mapping:
        if k in s:
            return v
    return ""


def seniority_from(title: str, exp_min: float | None) -> tuple[str, float]:
    t = title.lower()
    rules = [
        (r"\bintern(ship)?\b|\btrainee\b|\bapprentice\b", "Intern"),
        (r"\b(chief|cxo|cto|ceo|cfo|vp|vice president|svp|evp)\b", "Executive"),
        (r"\b(director|head of|head)\b", "Director"),
        (r"\b(principal|staff|distinguished)\b", "Principal"),
        (r"\b(lead|team lead|tech lead)\b", "Lead"),
        (r"\b(manager|mgr)\b", "Manager"),
        (r"\b(senior|sr\.?|snr)\b", "Senior"),
        (r"\b(junior|jr\.?|entry|graduate|associate|fresher)\b", "Entry"),
        (r"\b(mid|intermediate|ii)\b", "Mid"),
    ]
    for pat, lvl in rules:
        if re.search(pat, t):
            return lvl, 0.8
    if exp_min is not None:
        if exp_min < 2:
            return "Entry", 0.5
        if exp_min < 5:
            return "Mid", 0.5
        if exp_min < 9:
            return "Senior", 0.5
        return "Lead", 0.5
    return "", 0.0


def clean_title(t: str) -> str:
    t = re.sub(r"^(we('re| are) hiring|hiring|now hiring|job opening|job opportunity|opening|vacancy|"
               r"job description|jd|position|role)\s*[:\-–|]\s*", "", t.strip(), flags=re.I)
    t = re.sub(r"\s*\((?:m/f/d|f/m/d|m/w/d|all genders)\)", "", t, flags=re.I)
    return t.strip(" -–|:")


def looks_like_title(t: str) -> bool:
    low = t.lower()
    return 1 <= len(t.split()) <= 10 and any(re.search(rf"\b{w}", low) for w in TITLE_WORDS)


# --------------------------------------------------------------------------- main
def extract(doc: Document) -> Extracted:
    ex = Extracted()
    blocks = [b for b in doc.all_blocks() if b.text.strip()]
    content = [b for b in blocks if b.block_type != "heading"]
    by_sec: dict[str, list[Block]] = {}
    for b in content:
        by_sec.setdefault(b.section or "other", []).append(b)
    header = by_sec.get("header", [])
    full_text = "\n".join(b.text for b in blocks)
    unknown: dict[str, str] = {}
    kv = key_values(blocks, unknown)
    ex.kv, ex.unknown_labels = kv, unknown

    # ---- simple key/value fields
    for f in ("department", "openings"):
        if f in kv:
            ex.set(f, kv[f], 0.95)

    # ---- job title
    title = ""
    title_block: Block | None = None
    if "job_title" in kv and len(kv["job_title"].split()) <= 12:
        title, c = clean_title(kv["job_title"]), 0.95
    else:
        from .sections import canonical_section

        cands = [b for b in blocks[:40] if b.page == 1 and b.section in ("header", "")
                 and not re.search(r":\s*\S", b.text) and len(b.text.split()) <= 12 and b.block_type != "list_item"
                 and not canonical_section(b.text)]
        if cands:
            if doc.has_layout and any(b.font_size for b in cands):
                ranked = sorted(cands, key=lambda b: (-(b.font_size + (3 if looks_like_title(b.text) else 0)
                                                        + (1 if b.column == "main" else 0)), blocks.index(b)))
            else:
                ranked = sorted(cands, key=lambda b: (not looks_like_title(b.text), blocks.index(b)))
            title = clean_title(ranked[0].text)
            title_block = ranked[0]
            c = 0.85 if looks_like_title(title) else 0.5
    m = re.search(r"\b([A-Z][\w&.'-]*(?:[ \t]+[A-Z][\w&.'-]*){0,3})[ \t]+is[ \t]+(?:now[ \t]+)?hiring[ \t]+"
                  r"(?:an?|for an?|for the|for)?[ \t]*([A-Z][\w/&+.' -]{2,60}?)(?=[ \t]+(?:within|for|in|at|to|with|who|"
                  r"based|on)\b|[ \t]*[–,.(]|[ \t]*$)", "\n".join(b.text for b in header[:12]), re.M)
    if m and looks_like_title(m.group(2)) and (not title or c < 0.85 or not looks_like_title(title)):
        title, c = clean_title(m.group(2)), 0.9
        title_block = None
        ex.set("company_name", m.group(1).strip(), 0.85)
    m = re.search(r"\b(?:within|in|join|joining|part of)[ \t]+(?:the|our)[ \t]+([A-Z][\w&/,' -]{2,60}?)[ \t]+team\b",
                  "\n".join(b.text for b in header[:12]))
    if m and "department" not in kv:
        ex.set("department", m.group(1).strip(), 0.7)
    if title:
        m = re.match(r"^(.*?)\s+(?:at|@)\s+([A-Z][\w&.,' -]{1,50})$", title)
        if m and looks_like_title(m.group(1)):
            title = m.group(1).strip()
            ex.set("company_name", m.group(2).strip(), 0.85)
        m = re.match(r"^(.*?)\s+[-–|]\s+(.*)$", title)
        if m and looks_like_title(m.group(1)) and not looks_like_title(m.group(2)):
            # "Data Engineer - Pune" / "Backend Engineer | Acme"
            rest = m.group(2).strip()
            if any(rest.lower() == l.lower() for l in all_locations()):
                ex.set("location", rest, 0.8)
            title = m.group(1).strip()
        ex.set("job_title", title, c)

    # ---- company
    if "company_name" in kv:
        ex.set("company_name", kv["company_name"], 0.95, overwrite=True)
    if title_block is not None:
        i = blocks.index(title_block)
        nxt = [b for b in blocks[i + 1:i + 4] if b.column == title_block.column][:2]
        for b in nxt:
            piece = re.split(r"\s+[|·•]\s+|\s{3,}", b.text)[0].strip(" ,")
            if (1 <= len(piece.split()) <= 7 and ":" not in piece and (CORP_RE.search(piece) or not looks_like_title(piece))
                    and not WORK_MODE_RE.fullmatch(piece) and not any(piece.lower() == l.lower() for l in all_locations())
                    and piece[:1].isupper() and (CORP_RE.search(piece) or not re.search(r"[.!?]$", piece))):
                ex.set("company_name", piece, 0.9 if CORP_RE.search(piece) else 0.8)
                break
    for b in blocks:
        if b.block_type == "heading" and b.section == "about_company":
            m = re.match(r"^about\s+(?!us\b|the company\b|the team\b)(.+)$", b.text.rstrip(":"), re.I)
            if m:
                ex.set("company_name", m.group(1).strip(), 0.85)
                break
    from . import learning

    if learning.ACTIVE is not None:
        head_text = "\n".join(b.text for b in header + by_sec.get("about_company", []))
        for comp in sorted(learning.ACTIVE.companies, key=len, reverse=True):
            if re.search(rf"(?<![\w]){re.escape(comp)}(?![\w])", head_text):
                ex.set("company_name", comp, 0.85)
                break
    m = re.search(r"\b([A-Z][\w&.'-]*(?:[ \t]+[A-Z][\w&.'-]*){0,4})[ \t]+is[ \t]+(?:hiring|looking for|seeking)", full_text)
    if m:
        ex.set("company_name", m.group(1), 0.75)
    m = re.search(r"\b(?:at|join)[ \t]+([A-Z][\w&.'-]*(?:[ \t]+(?:[A-Z][\w&.'-]*|&)){0,4}),?[ \t]+(?:we|you|our)\b", full_text)
    if m and m.group(1).lower() not in ("we", "you"):
        ex.set("company_name", m.group(1), 0.65)

    nlp = load_nlp()
    ents: list[tuple[str, str, str]] = []  # (label, text, section)
    if nlp is not None:
        for sec in ("header", "about_company", "summary"):
            for b in by_sec.get(sec, [])[:40]:
                short = len(b.text.split()) <= 12
                ents += [(e.label_, e.text.strip(), sec if short else sec + "_long") for e in nlp(b.text).ents]
    else:
        ex.warnings.append("spaCy model not available: NER skipped")
    skill_names = {c.lower() for c, _, _ in all_skill_patterns()}
    if "company_name" not in ex.values:
        locs_lower = {l.lower() for l in load_locations()}
        orgs = [t for l, t, s in ents if l == "ORG" and len(t) > 2 and t.lower() not in skill_names
                and t.lower() not in locs_lower and not looks_like_title(t) and (not t.isupper() or CORP_RE.search(t))]
        if orgs:
            ex.set("company_name", max(set(orgs), key=orgs.count), 0.6)

    # ---- location
    if "location" in kv:
        loc = re.sub(r"\(?\b(remote|hybrid|on[- ]?site|wfh|work from home|in[- ]office)\b\)?", "", kv["location"], flags=re.I)
        loc = re.sub(r"\s{2,}", " ", loc).strip(" ,/|-()")
        if loc:
            ex.set("location", loc, 0.95, overwrite=True)
        if norm_work_mode(kv["location"]):
            ex.set("work_mode", norm_work_mode(kv["location"]), 0.85)
    if "location" not in ex.values:
        locs = all_locations()
        cue = re.compile(r"\b(locat|based|office|onsite|on-site|relocat|city|work from)\w*", re.I)
        for b in header + by_sec.get("summary", []) + content:
            if not cue.search(b.text) and (b.section != "header" or len(b.text.split()) > 12):
                continue  # a city named in a sentence or a bullet is rarely the job location
            hits = [l for l in locs if re.search(rf"(?<![\w]){re.escape(l)}(?![\w])", b.text)]
            if hits:
                # keep "City, Country" style text around the hit
                m = re.search(rf"{re.escape(hits[0])}(?:\s*,\s*[A-Z][A-Za-z]+(?:\s[A-Z][A-Za-z]+){{0,2}})?", b.text)
                ex.set("location", m.group(0).strip() if m else hits[0], 0.7 if b in header else 0.55)
                break
    if "location" not in ex.values:
        gpes = [t for l, t, s in ents if l == "GPE" and s == "header" and len(t) > 2 and not t.isupper()]
        if gpes:
            ex.set("location", gpes[0], 0.55)

    # ---- work mode / employment type
    if "work_mode" in kv:
        ex.set("work_mode", norm_work_mode(kv["work_mode"]) or kv["work_mode"], 0.95, overwrite=True)
    if "work_mode" not in ex.values:
        for group, c in ((header, 0.8), (by_sec.get("summary", []) + by_sec.get("responsibilities", [])
                                         + by_sec.get("requirements", []) + by_sec.get("other", []), 0.6),
                         (by_sec.get("benefits", []), 0.5)):
            m = WORK_MODE_RE.search("\n".join(b.text for b in group))
            if m:
                ex.set("work_mode", norm_work_mode(m.group(1)), c)
                break
    if "employment_type" in kv:
        ex.set("employment_type", norm_emp_type(kv["employment_type"]) or kv["employment_type"], 0.95)
    if "employment_type" not in ex.values:
        for group, c in ((header, 0.8), (content, 0.6)):
            m = EMP_TYPE_RE.search("\n".join(b.text for b in group if b.section != "benefits"))
            if m:
                ex.set("employment_type", norm_emp_type(m.group(1)), c)
                break

    # ---- experience
    exp_min = None
    sources = ([kv["experience"]] if "experience" in kv else []) + \
        [b.text for b in by_sec.get("requirements", []) + header + content if re.search(r"year|yr|fresher|entry", b.text, re.I)]
    for i, s in enumerate(sources):
        lo, hi = parse_experience(s)
        if lo is not None:
            exp_min = lo
            ex.set("exp_min_years", _num(lo), 0.95 if i == 0 and "experience" in kv else 0.75)
            if hi is not None:
                ex.set("exp_max_years", _num(hi), ex.conf["exp_min_years"])
            break

    # ---- education
    edu: list[str] = []
    edu_src = ([kv["education"]] if "education" in kv else []) + \
        [b.text for b in by_sec.get("requirements", []) + by_sec.get("preferred", []) + header]
    for s in edu_src:
        for m in list(EDU_SHORT_RE.finditer(s)) + list(EDU_LONG_RE.finditer(s)):
            frag = re.split(r"\s+(?:with|and \d|and at least|plus|can apply|is required|required|would|should|will|is|are|"
                            r"preferred|from an?)\b|\s*[()]",
                            m.group(0))[0].strip(" ,-")
            if len(frag) > 3 and not any(fuzz.partial_ratio(frag.lower(), e.lower()) > 85 for e in edu):
                edu.append(frag)
    if edu:
        ex.set("education", edu[:4], 0.8)

    # ---- salary
    sal_src = ([kv["salary"]] if "salary" in kv else []) + [
        b.text for b in header + by_sec.get("benefits", []) + by_sec.get("summary", []) + content
        if CURRENCY_RE.search(b.text) and (SALARY_KW_RE.search(b.text) or re.search(r"\d", b.text))
        and not re.search(r"401\s?\(?k|revenue|funding|raised|valuation|customers|users", b.text, re.I)
    ]
    for i, s in enumerate(sal_src):
        sal = parse_salary(s)
        if sal:
            c = 0.95 if i == 0 and "salary" in kv else 0.7
            for k, v in sal.items():
                ex.set(k, v, c)
            break

    # ---- skills
    preferred_text = "\n".join(b.text for b in by_sec.get("preferred", []))
    main_text = "\n".join(b.text for b in content if b.section in SKILL_SECTIONS)
    req = find_skills(main_text)
    if "skills" in kv:
        for s in split_list(kv["skills"]):
            if s.lower() not in {r.lower() for r in req}:
                canon = find_skills(s)
                req += [c for c in canon if c not in req] if canon else [s]
    for b in by_sec.get("skills", []):
        for s in split_list(b.text):
            canon = find_skills(s)
            for c in (canon or [s]):
                if c.lower() not in {r.lower() for r in req}:
                    req.append(c)
    req = [s for s in req if not any(s != o and re.search(rf"\b{re.escape(s)}\b", o, re.I) for o in req)]
    pref = [s for s in find_skills(preferred_text) if s not in req]
    if "preferred_skills" in kv:
        pref += [s for s in split_list(kv["preferred_skills"]) if s not in pref and s not in req]
    ex.set("required_skills", req, 0.8)
    ex.set("preferred_skills", pref, 0.75)

    # ---- section lists
    def items(sec: str) -> list[str]:
        return [f"{b.heading}: {b.text}" if b.style == "inline_heading" else b.text for b in by_sec.get(sec, [])]

    ex.set("responsibilities", items("responsibilities"), 0.85)
    ex.set("requirements", items("requirements"), 0.85)
    ex.set("preferred_qualifications", items("preferred"), 0.85)
    ex.set("benefits", items("benefits"), 0.85)
    ex.set("summary", " ".join(b.text for b in by_sec.get("summary", [])), 0.85)
    if "summary" not in ex.values:
        paras = [b.text for b in header if len(b.text.split()) >= 15 and b.block_type == "paragraph"]
        ex.set("summary", " ".join(paras), 0.6)
    ex.set("about_company", " ".join(b.text for b in by_sec.get("about_company", [])), 0.85)
    ex.set("application", " ".join(items("application")), 0.85)
    ex.set("other_text", " ".join(b.text for b in by_sec.get("other", [])), 0.5)

    # ---- contacts / links / dates
    if "contact_email" in kv and EMAIL_RE.search(kv["contact_email"]):
        ex.set("contact_email", EMAIL_RE.search(kv["contact_email"]).group(0), 0.95)
    m = EMAIL_RE.search(full_text)
    if m:
        ex.set("contact_email", m.group(0), 0.85)
    phone_src = ([kv["contact_phone"]] if "contact_phone" in kv else []) + [
        b.text for b in blocks if re.search(r"phone|tel|mobile|call|contact|whatsapp|\+\d", b.text, re.I)]
    for s in phone_src:
        for m in PHONE_RE.finditer(s):
            digits = re.sub(r"\D", "", m.group(1))
            if 10 <= len(digits) <= 13 and not DATE_RE.fullmatch(m.group(1).strip()):
                ex.set("contact_phone", m.group(1).strip(), 0.8)
                break
        if "contact_phone" in ex.values:
            break
    urls = [u.rstrip(".,;") for u in URL_RE.findall(full_text)]
    if "apply_url" in kv and URL_RE.search(kv["apply_url"]):
        ex.set("apply_url", URL_RE.search(kv["apply_url"]).group(0).rstrip(".,;"), 0.95)
    app_urls = [u for u in URL_RE.findall(" ".join(b.text for b in by_sec.get("application", [])))]
    if app_urls:
        ex.set("apply_url", app_urls[0].rstrip(".,;"), 0.9)
    near_apply = [u.rstrip(".,;") for b in blocks if re.search(r"\bapply\b", b.text, re.I) for u in URL_RE.findall(b.text)]
    posting = [u for u in urls if re.search(r"apply|lever\.co|greenhouse\.io|myworkday|/jobs?/[\w-]*\d|/careers?/[\w-]*\d|"
                                            r"jobid|job_id|requisition", u, re.I)
               and not re.search(r"youtu|video|life-at|about|dei|blog|linkedin\.com/company", u, re.I)]
    if near_apply or posting:
        ex.set("apply_url", (near_apply or posting)[0], 0.8 if near_apply else 0.6)

    for f, kw in (("posting_date", r"posted|date posted|published|posting date"),
                  ("deadline", r"apply by|deadline|last date|closing date|apply before|closes on|applications close|"
                               r"apply\b.{0,80}?\b(?:by|before)")):
        if f in kv and parse_date(kv[f]):
            ex.set(f, parse_date(kv[f]), 0.95)
            continue
        for b in blocks:
            m = re.search(rf"(?:{kw})\b(.{{0,40}})", b.text, re.I)
            if m and parse_date(m.group(1)):
                ex.set(f, parse_date(m.group(1)), 0.8)
                break

    # ---- seniority
    if "seniority_level" in kv:
        ex.set("seniority_level", kv["seniority_level"], 0.95)
    else:
        lvl, c = seniority_from(str(ex.values.get("job_title", "")), exp_min)
        ex.set("seniority_level", lvl, c)

    for f in ("job_title", "company_name", "location"):
        if f not in ex.values:
            ex.warnings.append(f"{f} not found")
    if not ex.values.get("requirements") and not ex.values.get("responsibilities"):
        ex.warnings.append("no responsibilities/requirements found")
    return ex


def _num(x: float) -> int | float:
    return int(x) if float(x).is_integer() else x
