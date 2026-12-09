"""OCR for scanned pages and images of text (Tesseract + OpenCV preprocessing)."""
from __future__ import annotations

import shutil
from collections import defaultdict

import numpy as np

from .models import Block

MIN_WORD_CONF = 50


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def _to_gray(img: np.ndarray) -> np.ndarray:
    import cv2

    if img.ndim == 2:
        return img
    if img.shape[2] == 4:
        return cv2.cvtColor(img, cv2.COLOR_RGBA2GRAY)
    return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)


def _rotate(img: np.ndarray, angle: float) -> np.ndarray:
    import cv2

    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)


def estimate_skew(gray: np.ndarray) -> float:
    """Projection-profile deskew: the angle whose row sums are most 'peaky'."""
    import cv2

    scale = 1000 / max(gray.shape)
    small = cv2.resize(gray, None, fx=scale, fy=scale) if scale < 1 else gray
    _, binv = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    best_angle, best_score = 0.0, -1.0
    for angle in np.arange(-5, 5.01, 0.5):
        rot = _rotate(255 - binv, angle)
        score = float(np.var((255 - rot).sum(axis=1)))
        if score > best_score:
            best_angle, best_score = float(angle), score
    return best_angle


def preprocess(img: np.ndarray) -> np.ndarray:
    import cv2

    gray = _to_gray(img)
    angle = estimate_skew(gray)
    if abs(angle) >= 0.5:
        gray = _rotate(gray, angle)
    gray = cv2.medianBlur(gray, 3)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return bw


def ocr_image(
    img: np.ndarray,
    page: int = 1,
    scale: float = 1.0,
    offset: tuple[float, float] = (0.0, 0.0),
) -> tuple[list[Block], float]:
    """OCR an RGB/gray image. Returns line-level blocks in page coordinates and mean confidence.

    ``scale`` converts image pixels to page points (e.g. 72/300 for a 300-DPI render) and
    ``offset`` is the top-left corner of the image on the page.
    """
    import pytesseract

    bw = preprocess(img)
    data = pytesseract.image_to_data(
        bw, config="--psm 3", output_type=pytesseract.Output.DICT
    )
    lines: dict[tuple[int, int, int], list[int]] = defaultdict(list)
    confs: list[float] = []
    for i, word in enumerate(data["text"]):
        word = word.strip()
        conf = float(data["conf"][i])
        if not word or conf < 0:
            continue
        confs.append(conf)
        if conf < MIN_WORD_CONF:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines[key].append(i)

    blocks: list[Block] = []
    for idxs in lines.values():
        words = [data["text"][i].strip() for i in idxs]
        x0 = min(data["left"][i] for i in idxs)
        y0 = min(data["top"][i] for i in idxs)
        x1 = max(data["left"][i] + data["width"][i] for i in idxs)
        y1 = max(data["top"][i] + data["height"][i] for i in idxs)
        h = float(np.median([data["height"][i] for i in idxs]))
        blocks.append(
            Block(
                text=" ".join(words),
                page=page,
                bbox=(
                    offset[0] + x0 * scale,
                    offset[1] + y0 * scale,
                    offset[0] + x1 * scale,
                    offset[1] + y1 * scale,
                ),
                # cap-height in pixels ~ 0.7 * font size
                font_size=round(h * scale / 0.7, 1),
                source="ocr",
            )
        )
    blocks.sort(key=lambda b: (round(b.y0), b.x0))
    mean_conf = float(np.mean(confs)) if confs else 0.0
    return blocks, mean_conf
