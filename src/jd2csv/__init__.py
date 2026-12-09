"""jd2csv: convert job descriptions (PDF, DOCX, TXT, images) into flat, well-structured CSV."""
from .pipeline import convert, convert_file, convert_text
from .writer import ITEM_COLUMNS, JD_COLUMNS

__all__ = ["convert", "convert_file", "convert_text", "JD_COLUMNS", "ITEM_COLUMNS"]
__version__ = "0.1.0"
