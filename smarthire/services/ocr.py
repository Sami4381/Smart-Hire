"""OCR for scanned (image-only) PDF resumes.

1. Gemini reads the PDF directly (it understands scanned pages).
2. If Gemini is unavailable (no key, rate limit, outage) or returns no text, Tesseract
   runs on the server: pypdfium2 renders the first pages to images and pytesseract
   reads them. Tesseract is installed on PythonAnywhere; on a PC it is optional.

If neither engine can run right now, OCRUnavailable is raised and the application is
left `pending`, so the daily retry tries again later (NFR-05).
"""

import logging
import shutil

from flask import current_app

from ..ai import service as ai
from .resume_text import has_enough_text

logger = logging.getLogger(__name__)

GEMINI = "gemini-ocr"
TESSERACT = "tesseract-ocr"


class OCRUnavailable(RuntimeError):
    """No OCR engine could run right now; worth retrying later."""


class TesseractUnavailable(RuntimeError):
    pass


def _clean(text: str) -> str:
    return "\n".join(line.strip() for line in (text or "").splitlines() if line.strip())


def ocr_with_tesseract(pdf_bytes: bytes) -> str:
    config = current_app.config
    try:
        import pypdfium2 as pdfium
        import pytesseract
    except ImportError as exc:
        raise TesseractUnavailable("pypdfium2/pytesseract are not installed") from exc
    command = config.get("TESSERACT_CMD") or shutil.which("tesseract")
    if not command:
        raise TesseractUnavailable("the Tesseract program is not installed")
    pytesseract.pytesseract.tesseract_cmd = command

    pages: list[str] = []
    try:
        pdf = pdfium.PdfDocument(pdf_bytes)
    except Exception as exc:  # pypdfium2 raises its own error types
        raise TesseractUnavailable(f"could not open the PDF: {exc}") from exc
    try:
        for index in range(min(len(pdf), config["OCR_MAX_PAGES"])):
            # ~200 dpi grayscale: good accuracy without using much CPU on the free host.
            image = pdf[index].render(scale=200 / 72, grayscale=True).to_pil()
            try:
                pages.append(pytesseract.image_to_string(image, lang="eng", timeout=90))
            except RuntimeError as exc:  # pytesseract raises RuntimeError on timeout
                raise TesseractUnavailable(f"Tesseract timed out: {exc}") from exc
            except pytesseract.TesseractError as exc:
                raise TesseractUnavailable(f"Tesseract failed: {exc}") from exc
    finally:
        pdf.close()
    return _clean("\n".join(pages))


def ocr_pdf(pdf_bytes: bytes) -> tuple[str, str]:
    """Return (text, source). The text may be too short if the scan has nothing readable."""
    errors: list[str] = []
    best = ("", GEMINI)

    try:
        text, _ = ai.ocr_pdf_with_gemini(pdf_bytes)
        text = _clean(text)
        if has_enough_text(text):
            logger.info("Scanned resume read by Gemini OCR (%s characters)", len(text))
            return text, GEMINI
        best = (text, GEMINI)
        errors.append("gemini OCR: no readable text")
    except ai.AIUnavailableError as exc:
        errors.append(str(exc))

    try:
        text = ocr_with_tesseract(pdf_bytes)
        if has_enough_text(text):
            logger.info("Scanned resume read by Tesseract OCR (%s characters)", len(text))
            return text, TESSERACT
        if len(text) > len(best[0]):
            best = (text, TESSERACT)
        errors.append("tesseract OCR: no readable text")
    except TesseractUnavailable as exc:
        errors.append(f"tesseract OCR: {exc}")

    if any("no readable text" in e for e in errors):
        # At least one engine ran and found nothing: the scan itself is unreadable.
        return best
    raise OCRUnavailable("; ".join(errors))
