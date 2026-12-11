"""Stage 1: read PDF / DOCX / TXT / image files into line-level Blocks with layout info."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

from .models import Block, Document, Page
from . import ocr as ocrmod

OCR_DPI = 300
MIN_PAGE_CHARS = 30  # fewer native characters than this -> treat page as scanned
MIN_IMAGE_AREA = 0.15  # embedded images bigger than this share of the page get OCR'd

SUPPORTED_EXTS = {".pdf", ".docx", ".txt", ".md", ".text", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


# --------------------------------------------------------------------------- type sniffing
def detect_type(path: Path) -> str:
    with path.open("rb") as fh:
        head = fh.read(12)
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK"):
        try:
            with zipfile.ZipFile(path) as z:
                if "word/document.xml" in z.namelist():
                    return "docx"
        except zipfile.BadZipFile:
            pass
        return "unknown"
    image_magic = (b"\x89PNG", b"\xff\xd8", b"II*\x00", b"MM\x00*", b"BM")
    if head.startswith(image_magic) or head[8:12] == b"WEBP":
        return "image"
    return "text"


def load(path: str | Path, ocr_mode: str = "auto") -> Document:
    path = Path(path)
    kind = detect_type(path)
    if kind == "pdf":
        return load_pdf(path, ocr_mode)
    if kind == "docx":
        return load_docx(path, ocr_mode)
    if kind == "image":
        return load_image(path, ocr_mode)
    if kind == "text":
        raw = path.read_bytes()
        for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
            try:
                return load_text(raw.decode(enc), path.name)
            except UnicodeDecodeError:
                continue
    raise ValueError(f"Unsupported file type: {path}")


# --------------------------------------------------------------------------- PDF
def _is_bold(span: dict) -> bool:
    return bool(span["flags"] & 16) or bool(re.search(r"bold|black|heavy|semibold", span["font"], re.I))


def _native_lines(page, pno: int) -> list[Block]:
    out: list[Block] = []
    data = page.get_text("dict")
    for blk in data["blocks"]:
        if blk.get("type") != 0:
            continue
        for line in blk["lines"]:
            dx, dy = line.get("dir", (1, 0))
            if abs(dy) > 0.05 or dx < 0:  # rotated / diagonal text (watermarks, stamps)
                continue
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            text = "".join(s["text"] for s in line["spans"]).strip()
            nchars = sum(len(s["text"].strip()) for s in spans)
            bold_chars = sum(len(s["text"].strip()) for s in spans if _is_bold(s))
            main = max(spans, key=lambda s: len(s["text"]))
            out.append(
                Block(
                    text=text,
                    page=pno,
                    bbox=tuple(line["bbox"]),
                    font_size=round(max(s["size"] for s in spans), 1),
                    is_bold=bold_chars >= 0.85 * nchars,
                    alpha=max(int(s.get("alpha", 255)) for s in spans),
                    color=int(main.get("color", 0)),
                    source="native",
                )
            )
    return out


def _backgrounds(page) -> list[tuple]:
    """Rects with a non-white fill or an image: white text on them is visible, not hidden."""
    rects = []
    try:
        for d in page.get_drawings():
            fill = d.get("fill")
            if fill and min(fill) < 0.9:
                rects.append(tuple(d["rect"]))
    except Exception:  # pragma: no cover - drawings parsing is best effort
        pass
    for info in page.get_image_info():
        rects.append(tuple(info["bbox"]))
    return rects


def _table_blocks(plumber_page, pno: int) -> list[Block]:
    blocks: list[Block] = []
    try:
        tables = plumber_page.find_tables()
    except Exception:  # pragma: no cover
        return blocks
    for t in tables:
        rows = [[(c or "").replace("\n", " ").strip() for c in r] for r in t.extract()]
        rows = [r for r in rows if any(r)]
        if not rows:
            continue
        ncols = max(len(r) for r in rows)
        if ncols < 2:
            continue  # a bordered text box, not a table: keep its normal lines
        row_boxes = [r.bbox for r in t.rows]
        header = rows[0]
        header_like = ncols > 2 and all(h and len(h) < 40 for h in header)
        for i, r in enumerate(rows):
            if ncols == 2:  # key / value table
                k, v = (r + ["", ""])[:2]
                text = f"{k}: {v}" if k and v else (k or v)
            elif header_like:
                if i == 0:
                    continue
                text = "; ".join(f"{h}: {c}" for h, c in zip(header, r) if c)
            else:
                text = " | ".join(c for c in r if c)
            box = row_boxes[i] if i < len(row_boxes) else t.bbox
            blocks.append(Block(text=text, page=pno, bbox=tuple(box), block_type="table_row", font_size=0, source="native"))
        # mark table area so native lines inside it are dropped
        blocks.append(Block(text="", page=pno, bbox=tuple(t.bbox), block_type="_table_area"))
    return blocks


def _render(page, clip=None):
    import numpy as np

    pix = page.get_pixmap(dpi=OCR_DPI, clip=clip)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    return img


def _center_in(b: Block, rect) -> bool:
    cx, cy = (b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2
    return rect[0] <= cx <= rect[2] and rect[1] <= cy <= rect[3]


def load_pdf(path: Path, ocr_mode: str = "auto") -> Document:
    import pymupdf
    import pdfplumber

    doc = Document(source_file=path.name)
    pdf = pymupdf.open(path)
    try:
        plumber = pdfplumber.open(path)
    except Exception:  # pragma: no cover
        plumber = None
    can_ocr = ocr_mode != "off" and ocrmod.tesseract_available()
    if ocr_mode != "off" and not ocrmod.tesseract_available():
        doc.warnings.append("tesseract not installed: OCR skipped")

    for pno, page in enumerate(pdf, 1):
        pg = Page(number=pno, width=page.rect.width, height=page.rect.height)
        lines = _native_lines(page, pno)
        pg.backgrounds = _backgrounds(page)
        nchars = sum(len(b.text) for b in lines)

        if can_ocr and (ocr_mode == "force" or nchars < MIN_PAGE_CHARS):
            blocks, conf = ocrmod.ocr_image(_render(page), pno, scale=72 / OCR_DPI)
            pg.blocks, pg.ocr_used = blocks, True
            if conf < 70:
                doc.warnings.append(f"low OCR confidence on page {pno} ({conf:.0f})")
            doc.pages.append(pg)
            continue
        if nchars < MIN_PAGE_CHARS and not can_ocr:
            doc.warnings.append(f"page {pno} looks scanned but OCR is unavailable")

        # tables
        if plumber is not None:
            tblocks = _table_blocks(plumber.pages[pno - 1], pno)
            areas = [b.bbox for b in tblocks if b.block_type == "_table_area"]
            lines = [b for b in lines if not any(_center_in(b, a) for a in areas)]
            lines += [b for b in tblocks if b.block_type != "_table_area"]

        # big images that may contain text (posters, screenshots of benefits, etc.)
        if can_ocr:
            page_area = pg.width * pg.height
            for info in page.get_image_info():
                x0, y0, x1, y1 = info["bbox"]
                area = max(0.0, (x1 - x0) * (y1 - y0))
                if area < MIN_IMAGE_AREA * page_area:
                    continue  # logos, icons
                inside = sum(len(b.text) for b in lines if _center_in(b, (x0, y0, x1, y1)) and b.alpha > 0)
                if inside > 40:
                    continue  # text already drawn on top of the image
                clip = pymupdf.Rect(x0, y0, x1, y1)
                blocks, conf = ocrmod.ocr_image(_render(page, clip), pno, scale=72 / OCR_DPI, offset=(x0, y0))
                if blocks:
                    lines += blocks
                    pg.ocr_used = True
                    if conf < 70:
                        doc.warnings.append(f"low OCR confidence in image on page {pno} ({conf:.0f})")
        pg.blocks = lines
        doc.pages.append(pg)
    if plumber is not None:
        plumber.close()
    return doc


# --------------------------------------------------------------------------- DOCX
def load_docx(path: Path, ocr_mode: str = "auto") -> Document:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(str(path))
    doc = Document(source_file=path.name, has_layout=False)
    pg = Page(number=1, width=1, height=1)
    y = 0.0

    def add(text: str, **kw) -> None:
        nonlocal y
        pg.blocks.append(Block(text=text, page=1, bbox=(0, y, 1, y + 1), source="docx", **kw))
        y += 3  # spacing > 1 keeps each docx paragraph a separate block

    for child in d.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, d)
            text = p.text.strip()
            if not text:
                continue
            style = (p.style.name if p.style is not None else "") or ""
            runs = [r for r in p.runs if r.text.strip()]
            bold = bool(runs) and sum(len(r.text) for r in runs if r.bold) >= 0.6 * sum(len(r.text) for r in runs)
            sizes = [r.font.size.pt for r in runs if r.font.size]
            is_list = "List" in style or child.find(".//{*}numPr") is not None
            add(
                text,
                style=style,
                is_bold=bold,
                font_size=max(sizes) if sizes else 0.0,
                block_type="list_item" if is_list else "paragraph",
            )
        elif tag == "tbl":
            t = Table(child, d)
            rows = [[c.text.strip() for c in r.cells] for r in t.rows]
            rows = [r for r in rows if any(r)]
            if not rows:
                continue
            ncols = max(len(r) for r in rows)
            header = rows[0]
            for i, r in enumerate(rows):
                if ncols == 2:
                    k, v = (r + ["", ""])[:2]
                    text = f"{k}: {v}" if k and v else (k or v)
                elif i == 0:
                    continue
                else:
                    text = "; ".join(f"{h}: {c}" for h, c in zip(header, r) if c)
                add(text, block_type="table_row")

    # images embedded in the docx (e.g. a screenshot of the benefits list)
    if ocr_mode != "off" and ocrmod.tesseract_available():
        import numpy as np
        from PIL import Image

        for rel in d.part.rels.values():
            if "image" not in rel.reltype:
                continue
            try:
                img = Image.open(io.BytesIO(rel.target_part.blob)).convert("RGB")
            except Exception:
                continue
            if img.width * img.height < 300 * 150:
                continue  # logos / icons
            blocks, conf = ocrmod.ocr_image(np.array(img), 1)
            for b in blocks:
                add(b.text, source="ocr")
            if blocks:
                pg.ocr_used = True
    doc.pages.append(pg)
    return doc


# --------------------------------------------------------------------------- plain text
def load_text(text: str, name: str = "pasted_text") -> Document:
    """Plain text / markdown / pasted text. Blank lines become paragraph gaps."""
    doc = Document(source_file=name, has_layout=False)
    pg = Page(number=1, width=1, height=1)
    y = 0.0
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            y += 2  # blank line -> gap
            continue
        style = ""
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            style, line = "markdown_heading", m.group(2).strip()
        line = line.replace("**", "").replace("__", "")
        pg.blocks.append(Block(text=line, page=1, bbox=(0, y, 1, y + 1), source="text", style=style))
        y += 1
    doc.pages.append(pg)
    return doc


# --------------------------------------------------------------------------- images
def load_image(path: Path, ocr_mode: str = "auto") -> Document:
    import numpy as np
    from PIL import Image

    doc = Document(source_file=path.name)
    img = Image.open(path).convert("RGB")
    pg = Page(number=1, width=img.width, height=img.height)
    if ocr_mode == "off" or not ocrmod.tesseract_available():
        doc.warnings.append("image input needs OCR but OCR is off/unavailable")
    else:
        blocks, conf = ocrmod.ocr_image(np.array(img), 1)
        pg.blocks, pg.ocr_used = blocks, True
        if conf < 70:
            doc.warnings.append(f"low OCR confidence ({conf:.0f})")
    doc.pages.append(pg)
    return doc
