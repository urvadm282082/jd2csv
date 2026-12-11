"""Stage 4: detect headings and assign every block to a canonical JD section."""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from .layout import body_font_size
from .models import Block, Document

SECTION_SYNONYMS: dict[str, list[str]] = {
    "about_company": [
        "about us", "about the company", "who we are", "company overview", "company description",
        "about the organization", "about the organisation", "our company", "company profile", "the company",
        "about the team", "our story", "our mission",
    ],
    "summary": [
        "job summary", "summary", "role overview", "the opportunity", "position summary", "overview",
        "job description", "about the role", "about the job", "role summary", "job overview", "the role",
        "position overview", "job purpose", "purpose of the role", "description", "role description",
    ],
    "responsibilities": [
        "responsibilities", "key responsibilities", "what you'll do", "what you will do", "key duties",
        "duties", "your role", "job duties", "duties and responsibilities", "roles and responsibilities",
        "role and responsibilities", "what you'll be doing", "your responsibilities", "day to day",
        "in this role you will", "the work", "your impact", "job responsibilities", "accountabilities",
        "your mission", "what the job involves", "primary responsibilities",
    ],
    "requirements": [
        "requirements", "qualifications", "what we're looking for", "what we are looking for", "must have",
        "must haves", "who you are", "required qualifications", "minimum qualifications", "basic qualifications",
        "skills and qualifications", "requirements and skills",
        "what you'll need", "what you will need", "what you bring", "eligibility", "eligibility criteria",
        "candidate profile", "desired profile", "experience", "desired candidate profile",
        "you have", "about you", "ideal candidate", "the ideal candidate", "your profile", "competencies",
        "skills & experience", "experience and skills", "job requirements",
        "education", "education and experience",
    ],
    "skills": [
        "skills", "key skills", "required skills", "technical skills", "skills required", "tech stack",
        "mandatory skills", "technologies", "tools and technologies", "skill set", "core skills", "primary skills",
        "our stack", "tools",
    ],
    "preferred": [
        "nice to have", "nice to haves", "preferred qualifications", "preferred", "bonus points",
        "good to have", "preferred skills", "desired skills", "bonus", "it's a plus if", "pluses",
        "additional qualifications", "desirable", "desired qualifications", "added advantage",
        "would be great", "extra credit",
    ],
    "benefits": [
        "benefits", "perks", "what we offer", "compensation & benefits", "compensation and benefits",
        "why join us", "why work with us", "perks and benefits", "perks & benefits", "what's in it for you",
        "we offer", "our benefits", "rewards", "why you'll love working here", "compensation", "salary and benefits",
        "you'll love working here", "you will love working here", "why you'll love", "life at", "why work here",
        "what you get", "what you'll get", "our culture", "working here",
    ],
    "application": [
        "how to apply", "application process", "to apply", "apply", "next steps", "interview process",
        "hiring process", "application", "selection process", "contact", "contact us", "contact details",
    ],
    "other": [
        "equal opportunity", "equal opportunity employer", "eeo statement", "diversity", "disclaimer",
        "equal employment opportunity", "ethics", "diversity equity inclusion", "dei", "privacy notice",
        "additional information", "note", "other information",
    ],
}
CANONICAL = [(syn, sec) for sec, syns in SECTION_SYNONYMS.items() for syn in syns]

RESP_VERBS = (
    "design", "develop", "build", "lead", "manage", "own", "collaborate", "write", "implement", "maintain",
    "drive", "work", "create", "ensure", "partner", "mentor", "review", "deploy", "monitor", "analy",
    "coordinate", "support", "deliver", "participate", "define", "conduct", "prepare", "optimi", "troubleshoot",
    "test", "contribute", "architect", "establish", "oversee", "plan", "handle", "identify", "improve",
    "provide", "communicate", "report", "research", "translate", "automate", "scale", "integrate", "assist",
    "execute", "track", "document", "gather", "evaluate", "recruit", "train", "negotiate", "achieve", "meet",
    "you will", "you'll", "responsible for",
)
KW = {
    "preferred": ["nice to have", "preferred", "a plus", "is a plus", "bonus if", "good to have", "desirable",
                  "advantageous", "added advantage", "would be great", "ideally"],
    "benefits": ["insurance", "health", "dental", "vision", "paid time off", "pto", "leave", "vacation", "401(k)",
                 "401k", "retirement", "pension", "stock option", "equity", "esop", "wellness", "gym",
                 "flexible hours", "flexible working", "allowance", "learning budget", "perks", "reimbursement",
                 "parental", "holidays", "competitive salary", "free lunch", "meals", "bonus"],
    "requirements": ["experience", "degree", "bachelor", "master", "proficien", "knowledge of", "familiar",
                     "understanding of", "years", "strong", "ability to", "must", "required", "expertise",
                     "certification", "excellent communication", "skills", "hands-on", "track record",
                     "background in", "fluency", "fluent"],
    "application": ["to apply", "apply today", "apply now", "send your cv", "send your resume", "apply at", "apply via",
                    "email your", "apply here", "submit your"],
    "about_company": ["we are a", "we're a", "our company", "founded in", "our mission", "headquartered",
                      "leading provider", "our customers", "is a global", "is a leading"],
}


def _clean(text: str) -> str:
    t = text.lower().replace("’", "'").replace("&amp;", "&")
    t = re.sub(r"[:\-–—|*#•]+", " ", t)
    t = re.sub(r"[^\w&' ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def canonical_section(heading: str) -> str | None:
    """Map a heading such as 'Key Responsibilities:' to 'responsibilities'."""
    h = _clean(heading)
    if not h or len(h.split()) > 9:
        return None
    from . import learning

    if learning.ACTIVE is not None:
        learned = learning.ACTIVE.heading_section(heading)
        if learned:
            return learned
    if re.match(r"^(?:a little |a bit |more |learn more |all )?about (?!the role|the job|the position|you\b|this role)", h) \
            and len(h.split()) <= 8 and not any(h == syn for syn, _ in CANONICAL):
        return "about_company"  # "About Acme Technologies", "A little about ADP"
    best: tuple[int, str] | None = None
    for syn, sec in CANONICAL:
        if h == syn:
            return sec
        score = 0
        if re.search(rf"\b{re.escape(syn)}\b", h):
            score = 100 + len(syn)  # containment; longer synonyms win
        elif fuzz.ratio(h, syn) >= 88:
            score = 90 + len(syn)
        if score and (best is None or score > best[0]):
            best = (score, sec)
    if best is None:
        if h.startswith("about ") and h not in ("about you",):
            return "about_company"  # "About Acme Corp"
        return None
    return best[1]


def heading_score(b: Block, body_size: float) -> int:
    t = b.text.strip()
    if b.block_type in ("table_row",) or not t:
        return 0
    words = t.rstrip(":").split()
    if len(words) > 9 or len(t) > 70:
        return 0
    if re.search(r"[.!?;,]$", t) or re.search(r":\s*\S", t):
        return 0
    s = 0
    if b.style.lower().startswith(("heading", "title")) or b.style == "markdown_heading":
        s += 3
    if b.is_bold:
        s += 1
    if body_size and b.font_size >= 1.15 * body_size:
        s += 1
    letters = re.sub(r"[^A-Za-z]", "", t)
    if len(letters) >= 3 and letters.isupper():
        s += 1
    if t.endswith(":"):
        s += 1
    if canonical_section(t):
        s += 2
    if b.block_type == "list_item":
        s -= 2
    return s


def classify_text(text: str) -> str:
    """Keyword fallback for JDs without headings: which section does this sentence belong to?"""
    t = text.lower().strip()
    scores = {k: 0 for k in ("responsibilities", "requirements", "preferred", "benefits", "about_company",
                             "application")}
    for sec, words in KW.items():
        for w in words:
            if w in t:
                scores[sec] += 1
    if any(t.startswith(v) for v in RESP_VERBS):
        scores["responsibilities"] += 2
    if any(p in t for p in KW["preferred"]):
        scores["preferred"] += 2
    if any(p in t for p in KW["application"]):
        scores["application"] += 3
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else "other"


def predict_section(text: str) -> str:
    """Learned model first (when it is confident), keyword rules otherwise."""
    from . import learning

    if learning.ACTIVE is not None:
        (sec, p), = learning.ACTIVE.predict([text])
        if p >= learning.MIN_PROBA and sec != "other":
            return sec
    return classify_text(text)


def _model_pass(doc: Document) -> None:
    """Lines under headings the rules do not know ('other') are re-labelled by the model when confident."""
    from . import learning

    if learning.ACTIVE is None:
        return
    todo = [b for b in doc.all_blocks() if b.section == "other" and b.block_type != "heading" and b.heading
            and canonical_section(b.heading) != "other"]
    for b, (sec, p) in zip(todo, learning.ACTIVE.predict([b.text for b in todo])):
        if sec != "other" and p >= 0.7:
            b.section, b.assigned_by = sec, "model"


SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def assign_sections(doc: Document) -> Document:
    from .extract import match_label

    body = body_font_size(doc)
    blocks = doc.all_blocks()
    # sidebars and the main column keep their own "current section" so they never leak into each other
    state: dict[str, tuple[str, str, int]] = {"main": ("header", "", 0), "side": ("header", "", 0)}
    found_canonical = False

    for b in blocks:
        current, current_heading, current_strength = state[b.column]
        # a title-sized line starts a new job header (e.g. the title in the main column after a sidebar)
        if body and b.font_size >= 1.6 * body and len(b.text.split()) <= 12 and b.block_type != "table_row":
            state[b.column] = ("header", "", 0)
            b.section, b.heading = "header", ""
            continue
        # inline heading: "Responsibilities: build APIs ..." (but not metadata like "Experience: 4 to 7 years")
        m = re.match(r"^([A-Z][A-Za-z ,'&/®]{2,80}?)\s*(:|\s[–-])\s+(.{3,})$", b.text)
        if m and (m.group(2).strip() in ("–", "-") and (len(m.group(1).split()) > 4 or b.block_type == "list_item")):
            m = None
        if m and b.block_type != "table_row":
            m = re.match(r"^(.*?)\s*(?::|\s[–-])\s+(.{3,})$", b.text)
            sec = canonical_section(m.group(1))
            words = len(m.group(2).split())
            if sec and words > 3 and (match_label(m.group(1)) is None or words > 8 or sec == "skills"):
                found_canonical = True
                state[b.column] = (sec, m.group(1), 3)
                b.text, b.section, b.heading = m.group(2).strip(), sec, m.group(1)
                b.style, b.assigned_by = "inline_heading", "inline"
                continue

        score = heading_score(b, body)
        sec = canonical_section(b.text) if score >= 2 else None
        if sec:
            found_canonical = True
            b.block_type = "heading"
            state[b.column] = (sec, b.text.rstrip(":").strip(), score - 2)  # structural strength only
            b.section, b.heading = sec, b.text.rstrip(":").strip()
            continue
        if score >= 3 and current != "header":
            b.block_type = "heading"
            if score >= current_strength:
                state[b.column] = ("other", b.text.rstrip(":").strip(), score)
                current = "other"
            b.section, b.heading = current, b.text.rstrip(":").strip()
            continue
        if score >= 2 and current == "header":
            b.block_type = "heading"
        # a closing paragraph such as "Apply at ... before 20 Feb" after a bullet list
        if current in ("benefits", "responsibilities", "requirements", "preferred", "skills") \
                and b.block_type == "paragraph" and classify_text(b.text) == "application":
            b.section, b.heading, b.assigned_by = "application", current_heading, "keyword"
            continue
        b.section, b.heading = current, current_heading
        b.assigned_by = "heading" if current not in ("header", "other") else ""

    _model_pass(doc)

    # fallback for heading-less JDs: classify sentences / items by keywords
    if not found_canonical:
        new_pages_blocks = []
        for p in doc.pages:
            out: list[Block] = []
            first_seen = 0
            for b in p.blocks:
                first_seen += 1
                if b.block_type == "heading" or (p.number == 1 and first_seen <= 3 and b.block_type != "list_item"
                                                 and len(b.text.split()) <= 12):
                    out.append(b)  # title / company line stays in header
                    continue
                if re.match(r"^[A-Z][A-Za-z /&()'.-]{1,35}:\s*\S", b.text) and len(b.text) < 90:
                    out.append(b)  # key: value metadata stays in header
                    continue
                parts = [b.text] if b.block_type == "list_item" else SENT_SPLIT.split(b.text)
                for part in parts:
                    nb = Block(**{**b.__dict__})
                    nb.text = part.strip()
                    nb.assigned_by = "keyword"
                    nb.section = predict_section(nb.text)
                    if nb.section == "other" and len(nb.text.split()) > 12 and b.block_type != "list_item":
                        nb.section = "summary"
                    out.append(nb)
            new_pages_blocks.append(out)
        for p, bl in zip(doc.pages, new_pages_blocks):
            p.blocks = bl
        doc.warnings.append("no section headings found: sections inferred from keywords")
    return doc
