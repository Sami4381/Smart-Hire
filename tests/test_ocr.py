"""FR-04 extension: scanned (image-only) PDF resumes are read by OCR.

Gemini reads the PDF first; Tesseract on the server is the fallback.
"""

import base64
import io
import shutil

import pytest
from conftest import apply, create_job, logout, make_docx, make_pdf, post, register

from smarthire.ai import providers
from smarthire.ai import service as ai_service
from smarthire.db import query
from smarthire.services import ocr

RESUME_TEXT = (
    "Sara Malik\nPython developer\nSkills: Python, Flask, SQL, Git\n"
    "Experience: Software Engineering Intern at Acme, 2024 to 2025\nEducation: BS Computer Science"
)


def make_scanned_pdf(lines=("SARA MALIK", "PYTHON DEVELOPER", "SKILLS PYTHON FLASK SQL GIT",
                            "INTERN AT ACME 2024 2025", "BS COMPUTER SCIENCE")) -> bytes:
    """A PDF whose only content is a picture of text, like a scanner or phone produces."""
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    image = Image.new("L", (1600, 900), 255)
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.load_default(size=56)
    except TypeError:  # Pillow < 10.1
        font = ImageFont.load_default()
    for i, line in enumerate(lines):
        draw.text((60, 60 + i * 150), line, fill=0, font=font)
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.drawImage(ImageReader(image), 40, 400, width=515, height=290)
    pdf.save()
    return buffer.getvalue()


def _setup(client):
    register(client, "rec@example.com", role="Recruiter")
    job_id = create_job(client)
    logout(client)
    register(client, "app@example.com", name="Sara Malik")
    return job_id


def _app_row(app):
    with app.app_context():
        return query("SELECT a.analysis_status, a.analysis_error, a.match_score, r.extracted_text, r.text_source "
                     "FROM applications a JOIN resumes r USING (resume_id)", one=True)


def test_scanned_pdf_has_no_text_layer():
    from smarthire.services.resume_text import extract_text

    assert extract_text(make_scanned_pdf(), "pdf") == ""


def test_scanned_pdf_read_by_gemini(app, client, with_ai, monkeypatch):
    calls = []
    monkeypatch.setattr(ai_service, "ocr_pdf_with_gemini",
                        lambda pdf: calls.append(pdf) or (RESUME_TEXT, None))
    job_id = _setup(client)
    resp = apply(client, job_id, content=make_scanned_pdf(), filename="scan.pdf")
    assert b"scanned resume" in client.get(resp.headers["Location"]).data
    row = _app_row(app)
    assert row["analysis_status"] == "completed" and row["match_score"] == 82
    assert row["text_source"] == "gemini-ocr" and "Python developer" in row["extracted_text"]
    assert len(calls) == 1 and calls[0].startswith(b"%PDF")

    logout(client)
    post(client, "/login", {"email": "rec@example.com", "password": "password123"})
    with app.app_context():
        app_id = query("SELECT application_id FROM applications", one=True)[0]
    assert b"Gemini OCR" in client.get(f"/applications/{app_id}").data


def test_falls_back_to_tesseract_when_gemini_fails(app, client, with_ai, monkeypatch):
    def gemini_down(pdf):
        raise ai_service.AIUnavailableError("gemini OCR: gemini returned 429")

    monkeypatch.setattr(ai_service, "ocr_pdf_with_gemini", gemini_down)
    monkeypatch.setattr(ocr, "ocr_with_tesseract", lambda pdf: RESUME_TEXT)
    job_id = _setup(client)
    apply(client, job_id, content=make_scanned_pdf(), filename="scan.pdf")
    row = _app_row(app)
    assert row["analysis_status"] == "completed" and row["text_source"] == "tesseract-ocr"


def test_pending_when_no_ocr_engine_is_available(app, client, with_ai, monkeypatch):
    def gemini_down(pdf):
        raise ai_service.AIUnavailableError("gemini OCR: GEMINI_API_KEY is not set")

    def no_tesseract(pdf):
        raise ocr.TesseractUnavailable("the Tesseract program is not installed")

    monkeypatch.setattr(ai_service, "ocr_pdf_with_gemini", gemini_down)
    monkeypatch.setattr(ocr, "ocr_with_tesseract", no_tesseract)
    job_id = _setup(client)
    apply(client, job_id, content=make_scanned_pdf(), filename="scan.pdf")
    row = _app_row(app)
    assert row["analysis_status"] == "pending"
    assert "GEMINI_API_KEY" in row["analysis_error"] and "Tesseract" in row["analysis_error"]
    assert row["extracted_text"] is None

    # Once Gemini works again, the daily retry reads and scores it.
    monkeypatch.setattr(ai_service, "ocr_pdf_with_gemini", lambda pdf: (RESUME_TEXT, None))
    result = app.test_cli_runner().invoke(args=["retry-pending"])
    assert "Retried 1" in result.output
    assert _app_row(app)["analysis_status"] == "completed"


def test_unreadable_scan_fails_with_a_clear_message(app, client, with_ai, monkeypatch):
    monkeypatch.setattr(ai_service, "ocr_pdf_with_gemini", lambda pdf: ("", None))
    monkeypatch.setattr(ocr, "ocr_with_tesseract", lambda pdf: "~")
    job_id = _setup(client)
    apply(client, job_id, content=make_scanned_pdf(), filename="scan.pdf")
    row = _app_row(app)
    assert row["analysis_status"] == "failed" and "no readable text" in row["analysis_error"]


def test_text_pdf_and_docx_skip_ocr(app, client, with_ai, monkeypatch):
    def must_not_run(pdf):
        raise AssertionError("OCR should not run for a resume with a text layer")

    monkeypatch.setattr(ocr, "ocr_pdf", must_not_run)
    job_id = _setup(client)
    apply(client, job_id, content=make_pdf())
    assert _app_row(app)["text_source"] == "text"


def test_empty_docx_is_still_rejected(app, client, with_ai):
    job_id = _setup(client)
    resp = apply(client, job_id, content=make_docx(text="Hi"), filename="cv.docx")
    assert b"could not read enough text" in client.get(resp.headers["Location"]).data


def test_ocr_can_be_switched_off(app, client, with_ai):
    app.config["OCR_ENABLED"] = False
    job_id = _setup(client)
    resp = apply(client, job_id, content=make_scanned_pdf(), filename="scan.pdf")
    assert b"Scanned resumes are not supported" in client.get(resp.headers["Location"]).data


def test_gemini_ocr_request_sends_the_pdf(app, monkeypatch):
    sent = {}

    class Resp:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return {"candidates": [{"content": {"parts": [{"text": "```\n" + RESUME_TEXT + "\n```"}]}}]}

    def fake_post(url, json=None, headers=None, timeout=None):
        sent.update(url=url, json=json, headers=headers)
        return Resp()

    monkeypatch.setattr(providers.requests, "post", fake_post)
    app.config["GEMINI_API_KEY"] = "test-key"
    pdf = make_scanned_pdf()
    with app.app_context():
        text, response = ai_service.ocr_pdf_with_gemini(pdf)
    part = sent["json"]["contents"][0]["parts"][0]["inline_data"]
    assert part["mime_type"] == "application/pdf" and base64.b64decode(part["data"]) == pdf
    assert sent["headers"]["x-goog-api-key"] == "test-key" and ":generateContent" in sent["url"]
    assert text == RESUME_TEXT and response.provider == "gemini"


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed on this machine")
def test_real_tesseract_reads_a_scanned_pdf(app):
    pytest.importorskip("pypdfium2")
    pytest.importorskip("pytesseract")
    with app.app_context():
        text = ocr.ocr_with_tesseract(make_scanned_pdf())
    upper = text.upper()
    assert "PYTHON" in upper and "FLASK" in upper and "ACME" in upper
