"""Stage 3: turn raw, possibly layered, multi-column lines into one clean reading order.

Steps (per document):
  1. remove hidden layers: invisible text (alpha 0), white text on white, duplicated overlapping text
  2. remove headers / footers repeated across pages and page numbers
  3. attach lone bullet glyphs to their text
  4. detect columns (gutters) and order lines column by column, with full-width lines as separators
  5. merge wrapped lines into paragraphs / list items
  6. normalise text (unicode, bullets, hyphenation, whitespace)
"""
from __future__ import annotations

import re
import statistics
import unicodedata

from rapidfuzz import fuzz

from .models import Block, Document, Page

BULLET_CHARS = "•▪●◦‣∙·○■□◆◇►▸▹➢➤✓✔✗☐☑→⁃-–—*¢«»©®°"
BULLET_RE = re.compile(rf"^\s*(?:[{re.escape(BULLET_CHARS)}]|\(?\d{{1,2}}[.)]|\(?[a-hA-H][.)])\s+")
ONLY_BULLET_RE = re.compile(rf"^\s*[{re.escape(BULLET_CHARS)}]\s*$")
PAGE_NO_RE = re.compile(r"^\s*(?:page\s*)?[-–]?\s*\d{1,3}\s*[-–]?\s*(?:(?:of|/)\s*\d{1,3})?\s*$", re.I)
KV_RE = re.compile(r"^[A-Z][A-Za-z /&()'.-]{1,35}:\s*\S")
HEADER_ZONE = 0.08


# --------------------------------------------------------------------------- helpers
def _overlap_ratio(a: Block, b: Block) -> float:
    ix = max(0.0, min(a.x1, b.x1) - max(a.x0, b.x0))
    iy = max(0.0, min(a.y1, b.y1) - max(a.y0, b.y0))
    inter = ix * iy
    smaller = min(a.width * a.height, b.width * b.height) or 1e-6
    return inter / smaller


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace(" ", " ").replace("​", "").replace("﻿", "")
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return text.strip()


# --------------------------------------------------------------------------- 1. layers
def remove_hidden_layers(page: Page) -> int:
    """Drop invisible / hidden / duplicated text. Returns number of removed lines."""
    blocks = page.blocks
    before = len(blocks)
    visible_chars = sum(len(b.text) for b in blocks if b.alpha > 0)

    kept: list[Block] = []
    for b in blocks:
        if b.alpha == 0 and visible_chars >= 30:
            continue  # invisible layer (OCR layer behind real text, keyword stuffing)
        if b.color >= 0xF0F0F0 and b.source == "native":
            on_bg = any(
                r[0] <= (b.x0 + b.x1) / 2 <= r[2] and r[1] <= (b.y0 + b.y1) / 2 <= r[3]
                for r in page.backgrounds
            )
            if not on_bg:
                continue  # white text on white page = hidden
        kept.append(b)

    # duplicated text drawn on top of itself (fake bold, merged layers, OCR + native)
    result: list[Block] = []
    for b in kept:
        dup = False
        for k in result:
            if _overlap_ratio(b, k) > 0.6 and fuzz.ratio(b.text, k.text) > 85:
                dup = True
                if b.source == "native" and k.source == "ocr":  # prefer native text
                    result[result.index(k)] = b
                break
        if not dup:
            result.append(b)
    page.blocks = result
    return before - len(result)


# --------------------------------------------------------------------------- 2. headers / footers
def remove_headers_footers(doc: Document) -> None:
    if not doc.has_layout:
        return
    n = len(doc.pages)

    def key(t: str) -> str:
        return re.sub(r"\d+", "#", t.lower()).strip()

    def in_zone(b: Block, p: Page) -> bool:
        return b.y1 < p.height * (HEADER_ZONE + 0.02) or b.y0 > p.height * (1 - HEADER_ZONE - 0.02)

    counts: dict[str, int] = {}
    if n >= 2:
        for p in doc.pages:
            seen = {key(b.text) for b in p.blocks if in_zone(b, p)}
            for k in seen:
                counts[k] = counts.get(k, 0) + 1
    repeated = {k for k, c in counts.items() if c >= max(2, 0.5 * n)}
    for p in doc.pages:
        p.blocks = [
            b
            for b in p.blocks
            if not (in_zone(b, p) and (key(b.text) in repeated or PAGE_NO_RE.match(b.text)))
        ]


# --------------------------------------------------------------------------- 3. bullets
def attach_bullets(page: Page) -> None:
    lone = [b for b in page.blocks if ONLY_BULLET_RE.match(b.text)]
    if not lone:
        return
    rest = [b for b in page.blocks if not ONLY_BULLET_RE.match(b.text)]
    for bullet in lone:
        cy = (bullet.y0 + bullet.y1) / 2
        cands = [b for b in rest if b.y0 - 2 <= cy <= b.y1 + 2 and 0 <= b.x0 - bullet.x1 < 40]
        if cands:
            tgt = min(cands, key=lambda b: b.x0)
            tgt.text = "• " + tgt.text
            tgt.bbox = (bullet.x0, tgt.y0, tgt.x1, tgt.y1)
    page.blocks = rest


# --------------------------------------------------------------------------- 4. columns
def find_gutters(blocks: list[Block], width: float) -> list[float]:
    """Vertical white-space channels that (almost) no line crosses."""
    lines = [b for b in blocks if b.width > 0]
    if len(lines) < 6:
        return []
    w = int(width) + 1
    cover = [0] * w
    for b in lines:
        for x in range(max(0, int(b.x0)), min(w, int(b.x1) + 1)):
            cover[x] += 1
    left = int(min(b.x0 for b in lines))
    right = int(max(b.x1 for b in lines))
    allowed = max(1, int(0.04 * len(lines)))
    min_gap = max(8, int(0.015 * width))

    gutters: list[float] = []
    x = left + 1
    while x < right:
        if cover[x] <= allowed:
            start = x
            while x < right and cover[x] <= allowed:
                x += 1
            if x - start >= min_gap:
                g = (start + x) / 2
                lft = [b for b in lines if b.x1 <= g]
                rgt = [b for b in lines if b.x0 >= g]
                if len(lft) >= 3 and len(rgt) >= 3:
                    span_l = max(b.y1 for b in lft) - min(b.y0 for b in lft)
                    span_r = max(b.y1 for b in rgt) - min(b.y0 for b in rgt)
                    tall = 0.15 * (max(b.y1 for b in lines) - min(b.y0 for b in lines))
                    if span_l >= tall and span_r >= tall:
                        gutters.append(g)
        x += 1
    return gutters


def reading_order(page: Page) -> list[Block]:
    blocks = page.blocks
    gutters = find_gutters(blocks, page.width)
    if not gutters:
        return sorted(blocks, key=lambda b: (round(b.y0, 0), b.x0))

    def crosses(b: Block) -> bool:
        return any(b.x0 < g - 2 and b.x1 > g + 2 for g in gutters)

    def col(b: Block) -> int:
        cx = (b.x0 + b.x1) / 2
        return sum(1 for g in gutters if cx > g)

    spanning = sorted([b for b in blocks if crosses(b)], key=lambda b: b.y0)
    normal = [b for b in blocks if not crosses(b)]
    # the column holding most text is the main one; the others are sidebars
    weight: dict[int, int] = {}
    for b in normal:
        weight[col(b)] = weight.get(col(b), 0) + len(b.text)
    main_col = max(weight, key=lambda k: weight[k]) if weight else 0
    for b in normal:
        b.column = "main" if col(b) == main_col else "side"
    ordered: list[Block] = []
    prev_y = -1e9
    for sep in spanning + [None]:
        limit = sep.y0 if sep is not None else 1e9
        band = [b for b in normal if prev_y <= b.y0 < limit]
        ordered += sorted(band, key=lambda b: (col(b), round(b.y0, 0), b.x0))
        if sep is not None:
            ordered.append(sep)
            prev_y = sep.y0
    return ordered


# --------------------------------------------------------------------------- 5. merge lines
def _is_kv(text: str) -> bool:
    """'Location: Pune' is metadata; 'Ethics at ADP: ADP has a long ... history' is just prose."""
    if not KV_RE.match(text):
        return False
    from .extract import match_label

    label = text.split(":", 1)[0]
    return len(text) <= 60 or match_label(label) is not None

def _starts_new(prev: Block, cur: Block, page_w: float, has_layout: bool) -> bool:
    if BULLET_RE.match(cur.text) or cur.block_type in ("table_row", "list_item") or prev.block_type == "table_row":
        return True
    if cur.style or prev.style:
        return True
    if _is_kv(cur.text) or _is_kv(prev.text) or prev.text.endswith(":"):
        return True
    if cur.source != prev.source or cur.column != prev.column:
        return True
    # inside bullet lists and OCR text a line ending a sentence followed by a capital starts a new item
    if (prev.source == "ocr" or BULLET_RE.match(prev.text)) and prev.text.rstrip().endswith((".", ";")) \
            and (cur.text[:1].isupper() or cur.text[:1].isdigit()):
        return True
    if not has_layout:
        if cur.y0 - prev.y1 > 0.5:  # blank line in text / separate docx paragraph
            return True
        # plain text: only join obvious wraps
        return not (cur.text[:1].islower() or prev.text.endswith(("-", ",", "&", " and", " or")))
    if cur.page != prev.page:
        return not cur.text[:1].islower()
    if abs(cur.font_size - prev.font_size) > 1.0 or cur.is_bold != prev.is_bold:
        return True
    line_h = max(prev.height, 1.0)
    gap = cur.y0 - prev.y1
    if gap > 0.6 * line_h or gap < -line_h:  # paragraph gap, or jumped back up (new column)
        return True
    if abs(cur.x0 - prev.x0) > 0.25 * page_w:
        return True
    return False


def merge_lines(ordered: list[Block], page_w: float, has_layout: bool) -> list[Block]:
    merged: list[Block] = []
    for b in ordered:
        if merged and not _starts_new(merged[-1], b, page_w, has_layout):
            m = merged[-1]
            if m.text.endswith("-") and b.text[:1].islower():
                nxt = re.match(r"[a-z]+", b.text)
                suffix = nxt and re.fullmatch(r"(?:ment|ments|tion|tions|sion|ing|ings|ity|ness|ance|ence|ible|able|ly|"
                                              r"ed|er|ers|al|ive|ous|ure|age|ize|ise|ist|ism|ent|ant|ic|ure|y|s)",
                                              nxt.group(0))
                m.text = (m.text[:-1] if suffix else m.text) + b.text
            else:
                m.text = m.text + " " + b.text
            m.bbox = (min(m.x0, b.x0), m.y0, max(m.x1, b.x1), b.y1)
        else:
            merged.append(Block(**{**b.__dict__}))
    return merged


# --------------------------------------------------------------------------- 6. normalise
def finalize(blocks: list[Block]) -> list[Block]:
    out: list[Block] = []
    for b in blocks:
        text = normalize_text(b.text)
        if BULLET_RE.match(text) and b.block_type != "table_row":
            text = BULLET_RE.sub("", text, count=1).strip()
            b.block_type = "list_item"
        if not text or ONLY_BULLET_RE.match(text):
            continue
        b.text = text
        out.append(b)
    return out


def process(doc: Document) -> Document:
    removed = 0
    for p in doc.pages:
        p.blocks = [b for b in p.blocks if b.text.strip()]
        if doc.has_layout:
            removed += remove_hidden_layers(p)
    if removed:
        doc.warnings.append(f"removed {removed} hidden/duplicate text spans")
    remove_headers_footers(doc)
    for p in doc.pages:
        if doc.has_layout:
            attach_bullets(p)
            ordered = reading_order(p)
        else:
            ordered = sorted(p.blocks, key=lambda b: b.y0)
        p.blocks = finalize(merge_lines(ordered, p.width, doc.has_layout))
    return doc


def body_font_size(doc: Document) -> float:
    sizes = [b.font_size for b in doc.all_blocks() for _ in range(max(1, len(b.text) // 20)) if b.font_size > 0]
    return statistics.median(sizes) if sizes else 0.0
