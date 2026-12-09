"""Core data structures shared by every pipeline stage."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Block:
    """One unit of text (a line, paragraph, list item or table row) with layout info."""

    text: str
    page: int = 1
    bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    font_size: float = 0.0
    is_bold: bool = False
    block_type: str = "paragraph"  # paragraph | list_item | table_row | heading
    source: str = "native"  # native | ocr | docx | text
    alpha: int = 255
    color: int = 0
    section: str = ""  # canonical section, filled by sections.py
    heading: str = ""  # raw heading text the block sits under
    style: str = ""  # docx style name or markdown marker
    column: str = "main"  # main | side (sidebar / narrower column)
    assigned_by: str = ""  # heading | inline | model | keyword: how the section was decided

    @property
    def x0(self) -> float:
        return self.bbox[0]

    @property
    def y0(self) -> float:
        return self.bbox[1]

    @property
    def x1(self) -> float:
        return self.bbox[2]

    @property
    def y1(self) -> float:
        return self.bbox[3]

    @property
    def width(self) -> float:
        return self.bbox[2] - self.bbox[0]

    @property
    def height(self) -> float:
        return self.bbox[3] - self.bbox[1]


@dataclass
class Page:
    number: int
    width: float
    height: float
    blocks: list[Block] = field(default_factory=list)
    ocr_used: bool = False
    backgrounds: list[tuple] = field(default_factory=list)  # filled rects / images


@dataclass
class Document:
    source_file: str
    pages: list[Page] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    has_layout: bool = True  # False for plain text (no coordinates / fonts)

    @property
    def ocr_used(self) -> bool:
        return any(p.ocr_used for p in self.pages)

    def all_blocks(self) -> list[Block]:
        return [b for p in self.pages for b in p.blocks]
