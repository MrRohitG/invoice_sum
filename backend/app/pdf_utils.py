from __future__ import annotations

from typing import List

import fitz  # PyMuPDF
import pdfplumber


try:
    import pytesseract
    from PIL import Image
except Exception:  # pragma: no cover
    pytesseract = None  # type: ignore
    Image = None  # type: ignore


def _extract_text_pdfplumber_pages(pdf_path: str) -> List[str]:
    parts: List[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            parts.append(page.extract_text() or "")
    return parts


def _extract_text_with_ocr_pages(pdf_path: str) -> List[str]:
    if pytesseract is None or Image is None:
        return []

    doc = fitz.open(pdf_path)
    texts: List[str] = []
    try:
        for page in doc:
            pix = page.get_pixmap(dpi=220)
            mode = "RGB" if pix.n < 4 else "RGBA"
            img = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
            text = pytesseract.image_to_string(img)
            texts.append(text or "")
    finally:
        doc.close()

    return texts


def extract_text_per_page(pdf_path: str, use_ocr: bool = False) -> List[str]:
    pages = _extract_text_pdfplumber_pages(pdf_path)
    if any(p.strip() for p in pages):
        return [p.strip() for p in pages]

    if use_ocr:
        return [p.strip() for p in _extract_text_with_ocr_pages(pdf_path)]

    return []


def extract_text_from_pdf(pdf_path: str, use_ocr: bool = False) -> str:
    return "\n".join(extract_text_per_page(pdf_path, use_ocr=use_ocr)).strip()
