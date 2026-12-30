"""The screening pipeline for one application: OCR for scanned PDFs (if needed), AI parsing
(FR-05), then match scoring (FR-06).

Failures never lose an application (NFR-05): AI outages mark it `pending` for a later retry,
any other error marks it `failed` with the reason, so nothing stays stuck in `running`.
"""

import json
import logging
import threading
from datetime import datetime, timedelta, timezone

from flask import current_app

from ..ai import service as ai
from ..db import execute, get_db, query, upsert_skills, utcnow
from . import ocr, storage
from .resume_text import has_enough_text

logger = logging.getLogger(__name__)

RETRYABLE_STATES = ("queued", "pending", "failed")


def _claim(application_id: int, force: bool) -> bool:
    """Atomically move the row to `running` so two workers never analyse it together."""
    states = RETRYABLE_STATES + (("completed",) if force else ())
    placeholders = ",".join("?" for _ in states)
    cur = get_db().execute(
        f"UPDATE applications SET analysis_status = 'running', attempts = attempts + 1, updated_at = ? "
        f"WHERE application_id = ? AND analysis_status IN ({placeholders})",
        (utcnow(), application_id, *states),
    )
    get_db().commit()
    return cur.rowcount == 1


def _finish(application_id: int, status: str, error: str | None) -> None:
    execute(
        "UPDATE applications SET analysis_status = ?, analysis_error = ?, updated_at = ? WHERE application_id = ?",
        (status, error[:1000] if error else None, utcnow(), application_id),
    )


def analyze_application(application_id: int, force: bool = False) -> str:
    """Analyse one application and return its final analysis status."""
    if not _claim(application_id, force):
        row = query("SELECT analysis_status FROM applications WHERE application_id = ?", (application_id,), one=True)
        return row["analysis_status"] if row else "missing"

    try:
        app_row = query(
            "SELECT a.*, r.extracted_text, r.stored_filename, r.file_type, j.title, j.description, j.min_experience "
            "FROM applications a JOIN resumes r ON r.resume_id = a.resume_id "
            "JOIN jobs j ON j.job_id = a.job_id WHERE a.application_id = ?",
            (application_id,),
            one=True,
        )
        resume_text = app_row["extracted_text"]
        if not has_enough_text(resume_text):
            if app_row["file_type"] != "pdf" or not current_app.config["OCR_ENABLED"]:
                _finish(application_id, "failed", "The resume has no readable text")
                return "failed"
            # Scanned PDF: Gemini OCR first, Tesseract on the server as fallback.
            pdf_bytes = storage.resume_path(app_row["stored_filename"]).read_bytes()
            try:
                resume_text, source = ocr.ocr_pdf(pdf_bytes)
            except ocr.OCRUnavailable as exc:
                _finish(application_id, "pending", f"OCR unavailable, will retry: {exc}")
                return "pending"
            if not has_enough_text(resume_text):
                _finish(application_id, "failed",
                        "This looks like a scanned resume, but OCR found no readable text. "
                        "Please upload a clearer scan or a text PDF.")
                return "failed"
            execute("UPDATE resumes SET extracted_text = ?, text_source = ? WHERE resume_id = ?",
                    (resume_text, source, app_row["resume_id"]))
        job = {"title": app_row["title"], "description": app_row["description"],
               "min_experience": app_row["min_experience"]}
        required = [r["skill_name"] for r in query(
            "SELECT s.skill_name FROM job_skills js JOIN skills s ON s.skill_id = js.skill_id WHERE js.job_id = ?",
            (app_row["job_id"],),
        )]

        parsed, _ = ai.parse_resume(resume_text)
        score, response = ai.score_candidate(resume_text, job, required)

        db = get_db()
        db.execute(
            "UPDATE resumes SET parsed_json = ?, parsed_name = ?, parsed_email = ?, parsed_phone = ?, "
            "experience_years = ? WHERE resume_id = ?",
            (json.dumps(parsed, ensure_ascii=False), parsed["name"], parsed["email"], parsed["phone"],
             parsed["total_experience_years"], app_row["resume_id"]),
        )
        db.execute("DELETE FROM resume_skills WHERE resume_id = ?", (app_row["resume_id"],))
        for skill_id in upsert_skills(parsed["skills"]):
            db.execute("INSERT OR IGNORE INTO resume_skills (resume_id, skill_id) VALUES (?, ?)",
                       (app_row["resume_id"], skill_id))
        db.execute(
            "UPDATE applications SET match_score = ?, score_justification = ?, matched_skills = ?, "
            "missing_skills = ?, experience_verdict = ?, ai_provider = ?, analysis_status = 'completed', "
            "analysis_error = NULL, updated_at = ? WHERE application_id = ?",
            (score["score"], score["justification"], json.dumps(score["matched_skills"], ensure_ascii=False),
             json.dumps(score["missing_skills"], ensure_ascii=False), score["experience_verdict"],
             response.provider, utcnow(), application_id),
        )
        db.commit()
        logger.info("Application %s scored %s by %s", application_id, score["score"], response.provider)
        return "completed"
    except ai.AIUnavailableError as exc:
        get_db().rollback()
        _finish(application_id, "pending", str(exc))
        logger.warning("Application %s left pending: %s", application_id, exc)
        return "pending"
    except Exception as exc:  # noqa: BLE001 - record any unexpected error instead of hanging in `running`
        get_db().rollback()
        logger.exception("Application %s analysis failed", application_id)
        _finish(application_id, "failed", f"{exc.__class__.__name__}: {exc}")
        return "failed"


def _run_many(app, ids: list[int], force: bool) -> None:
    with app.app_context():
        for application_id in ids:
            analyze_application(application_id, force=force)


def schedule_analysis(ids: list[int], force: bool = False, limit_sync: int = 5) -> int:
    """Start analysis for the given applications.

    thread mode (local PC): runs in a background thread so the page returns at once (NFR-01).
    sync mode (PythonAnywhere free tier): runs during the request, at most `limit_sync` items.
    Returns how many were started.
    """
    if not ids:
        return 0
    app = current_app._get_current_object()
    if app.config["ANALYSIS_MODE"] == "sync" or app.config.get("TESTING"):
        ids = ids[:limit_sync]
        for application_id in ids:
            analyze_application(application_id, force=force)
        return len(ids)
    threading.Thread(target=_run_many, args=(app, list(ids), force), daemon=True).start()
    return len(ids)


def retry_pending(limit: int = 50) -> int:
    """Retry pending/failed analyses, and rescue rows stuck in `running` for over 15 minutes."""
    stale = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat(timespec="seconds")
    max_attempts = current_app.config["MAX_ANALYSIS_ATTEMPTS"]
    execute(
        "UPDATE applications SET analysis_status = 'pending' WHERE analysis_status = 'running' AND updated_at < ?",
        (stale,),
    )
    ids = [r["application_id"] for r in query(
        "SELECT application_id FROM applications WHERE analysis_status IN ('queued', 'pending', 'failed') "
        "AND attempts < ? ORDER BY applied_at LIMIT ?",
        (max_attempts, limit),
    )]
    for application_id in ids:
        analyze_application(application_id)
    if ids:
        logger.info("Retried %s analyses", len(ids))
    return len(ids)
