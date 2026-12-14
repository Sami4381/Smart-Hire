"""FR-04 text extraction from PDF (PyMuPDF) and DOCX (python-docx) resumes.

If PyMuPDF is not installed, pypdf is used as a fallback so the app still runs.
"""

import io

PDF_MAGIC = b"%PDF"
ZIP_MAGIC = b"PK\x03\x04"  # DOCX files are ZIP archives


class ResumeError(ValueError):
    """The upload cannot be used as a resume; the message is shown to the user."""


def detect_type(content: bytes, filename: str) -> str:
    """Check the extension AND the file's first bytes, not the browser's content type."""
    name = (filename or "").lower()
    if name.endswith(".pdf") and content.startswith(PDF_MAGIC):
        return "pdf"
    if name.endswith(".docx") and content.startswith(ZIP_MAGIC):
        return "docx"
    raise ResumeError("Only PDF and DOCX resumes are accepted.")


def extract_text(content: bytes, file_type: str) -> str:
    raw = _extract_pdf(content) if file_type == "pdf" else _extract_docx(content)
    text = "\n".join(line.strip() for line in raw.splitlines() if line.strip())
    if len(text) < 40:
        raise ResumeError(
            "We could not read enough text from this resume. Scanned or image-only PDFs are not supported."
        )
    return text


def _extract_pdf(content: bytes) -> str:
    try:
        import fitz  # PyMuPDF

        with fitz.open(stream=content, filetype="pdf") as doc:
            return "\n".join(page.get_text() for page in doc)
    except ImportError:
        pass
    except Exception as exc:  # PyMuPDF raises many internal error types
        raise ResumeError("This PDF file could not be read.") from exc
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as exc:
        raise ResumeError("This PDF file could not be read.") from exc


def _extract_docx(content: bytes) -> str:
    try:
        from docx import Document

        document = Document(io.BytesIO(content))
    except Exception as exc:
        raise ResumeError("This DOCX file could not be read.") from exc
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(parts)
