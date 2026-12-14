"""FR-09 interview questions (recruiter) and FR-10 resume feedback (applicant)."""

import json

from flask import Blueprint, abort, flash, g, redirect, request, url_for

from ..applications.routes import get_visible_application
from ..db import get_db, json_list, query, utcnow
from ..security import applicant_required, recruiter_required
from . import service as ai

bp = Blueprint("ai", __name__)


@bp.route("/applications/<int:application_id>/questions", methods=["POST"])
@recruiter_required
def generate_questions(application_id: int):
    a = get_visible_application(application_id)
    target = url_for("applications.candidate", application_id=application_id) + "#questions"
    if a["analysis_status"] != "completed":
        flash("Wait for the AI analysis to finish before generating questions.", "warning")
        return redirect(target)
    try:
        questions, _ = ai.generate_questions(
            a["title"], a["score_justification"] or "", json_list(a["matched_skills"]),
            json_list(a["missing_skills"]), a["extracted_text"] or "",
        )
    except ai.AIUnavailableError as exc:
        flash(f"The AI service is busy or unavailable, please try again in a minute. ({exc})", "danger")
        return redirect(target)
    db = get_db()
    db.execute("DELETE FROM interview_questions WHERE application_id = ?", (application_id,))
    now = utcnow()
    for q in questions:
        db.execute(
            "INSERT INTO interview_questions (application_id, category, question_text, rationale, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (application_id, q["category"], q["question"], q["rationale"], now),
        )
    db.commit()
    flash(f"Generated {len(questions)} interview questions.", "success")
    return redirect(target)


@bp.route("/applications/<int:application_id>/feedback", methods=["POST"])
@applicant_required
def generate_feedback(application_id: int):
    a = get_visible_application(application_id)
    if a["applicant_id"] != g.user["user_id"]:
        abort(404)
    target = url_for("jobs.detail", job_id=a["job_id"]) + "#feedback"
    job = query("SELECT * FROM jobs WHERE job_id = ?", (a["job_id"],), one=True)
    try:
        data, response = ai.generate_feedback(a["extracted_text"] or "", dict(job), json_list(a["missing_skills"]))
    except ai.AIUnavailableError as exc:
        flash(f"The AI service is busy or unavailable, please try again in a minute. ({exc})", "danger")
        return redirect(target)
    get_db().execute(
        "INSERT INTO resume_feedback (application_id, strengths, improvements, ai_provider, created_at) "
        "VALUES (?, ?, ?, ?, ?) ON CONFLICT (application_id) DO UPDATE SET strengths = excluded.strengths, "
        "improvements = excluded.improvements, ai_provider = excluded.ai_provider, created_at = excluded.created_at",
        (application_id, json.dumps(data["strengths"], ensure_ascii=False),
         json.dumps(data["improvements"], ensure_ascii=False), response.provider, utcnow()),
    )
    get_db().commit()
    flash("Your resume feedback is ready.", "success")
    return redirect(target)
