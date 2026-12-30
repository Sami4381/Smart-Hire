"""FR-03 apply, FR-07 ranking and filters, FR-08 status changes, resume download."""

import math

from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request,
                   send_file, url_for)

from ..db import execute, get_db, json_list, json_obj, query, utcnow
from ..jobs.routes import get_owned_job, job_skills
from ..security import RECRUITER, applicant_required, login_required, recruiter_required, safe_next
from ..services import email as email_service
from ..services import storage
from ..services.analysis import schedule_analysis
from ..services.resume_text import ResumeError, detect_type, extract_text, has_enough_text

bp = Blueprint("applications", __name__)

STATUSES = ("Pending", "Shortlisted", "Rejected", "On Hold")

APPLICATION_SQL = (
    "SELECT a.*, j.title, j.company, j.recruiter_id, j.min_experience, u.full_name, u.email, "
    "r.parsed_name, r.parsed_email, r.parsed_phone, r.parsed_json, r.experience_years, r.original_filename, "
    "r.stored_filename, r.file_type, r.extracted_text, r.text_source "
    "FROM applications a JOIN jobs j ON j.job_id = a.job_id JOIN users u ON u.user_id = a.applicant_id "
    "JOIN resumes r ON r.resume_id = a.resume_id"
)


def get_visible_application(application_id: int):
    """NFR-03: only the applicant who owns it and the recruiter of the job can see an application."""
    row = query(APPLICATION_SQL + " WHERE a.application_id = ?", (application_id,), one=True)
    if row is None:
        abort(404)
    if g.user["role"] == RECRUITER and row["recruiter_id"] != g.user["user_id"]:
        abort(404)
    if g.user["role"] != RECRUITER and row["applicant_id"] != g.user["user_id"]:
        abort(404)
    return row


def resume_skills(resume_ids: list[int]) -> dict[int, list[str]]:
    if not resume_ids:
        return {}
    placeholders = ",".join("?" for _ in resume_ids)
    result: dict[int, list[str]] = {rid: [] for rid in resume_ids}
    for row in query(
        f"SELECT rs.resume_id, s.skill_name FROM resume_skills rs JOIN skills s ON s.skill_id = rs.skill_id "
        f"WHERE rs.resume_id IN ({placeholders}) ORDER BY s.skill_name COLLATE NOCASE",
        resume_ids,
    ):
        result[row["resume_id"]].append(row["skill_name"])
    return result


# ---------------------------------------------------------------- applicant
@bp.route("/browse/<int:job_id>/apply", methods=["POST"])
@applicant_required
def apply(job_id: int):
    job = query("SELECT * FROM jobs WHERE job_id = ?", (job_id,), one=True)
    if job is None or job["status"] != "Open":
        flash("This job is no longer open for applications.", "warning")
        return redirect(url_for("jobs.browse"))
    back = redirect(url_for("jobs.detail", job_id=job_id))
    if query("SELECT 1 FROM applications WHERE job_id = ? AND applicant_id = ?",
             (job_id, g.user["user_id"]), one=True):
        flash("You have already applied for this job.", "info")
        return back

    upload = request.files.get("resume")
    if upload is None or not upload.filename:
        flash("Please choose your resume file (PDF or DOCX).", "danger")
        return back
    max_bytes = current_app.config["MAX_RESUME_MB"] * 1024 * 1024
    content = upload.stream.read(max_bytes + 1)
    if len(content) > max_bytes:
        flash(f"The resume must be smaller than {current_app.config['MAX_RESUME_MB']} MB.", "danger")
        return back
    try:
        file_type = detect_type(content, upload.filename)
        text = extract_text(content, file_type)
    except ResumeError as exc:
        flash(str(exc), "danger")
        return back
    scanned = not has_enough_text(text)
    if scanned and not current_app.config["OCR_ENABLED"]:
        flash("We could not read text from this PDF. Scanned resumes are not supported here; "
              "please upload a text PDF or DOCX.", "danger")
        return back

    stored = storage.save_resume(content, file_type)
    now = utcnow()
    try:
        resume_id = execute(
            "INSERT INTO resumes (applicant_id, original_filename, stored_filename, file_type, file_size, "
            "extracted_text, text_source, uploaded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (g.user["user_id"], upload.filename[:255], stored, file_type, len(content),
             None if scanned else text, None if scanned else "text", now),
            commit=False,
        )
        application_id = execute(
            "INSERT INTO applications (job_id, applicant_id, resume_id, cover_letter, applied_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, g.user["user_id"], resume_id, request.form.get("cover_letter", "").strip()[:5000] or None,
             now, now),
            commit=False,
        )
        get_db().commit()
    except Exception:
        get_db().rollback()
        storage.delete_file(stored)
        raise

    # "Apply for Job" includes Send Email Notification and Parse/Score (use case diagram).
    email_service.notify_application_received(application_id)
    schedule_analysis([application_id])
    flash("Application submitted. This looks like a scanned resume, so it is being read with OCR first."
          if scanned else "Application submitted. Your resume is being analysed.", "success")
    return back


@bp.route("/my-applications")
@applicant_required
def mine():
    rows = query(APPLICATION_SQL + " WHERE a.applicant_id = ? ORDER BY a.applied_at DESC", (g.user["user_id"],))
    return render_template("applications/mine.html", applications=rows)


# ---------------------------------------------------------------- recruiter
@bp.route("/jobs/<int:job_id>/applicants")
@recruiter_required
def ranked(job_id: int):
    job = get_owned_job(job_id)
    f = {
        "status": request.args.get("status", ""),
        "min_score": request.args.get("min_score", "").strip(),
        "skill": request.args.get("skill", "").strip(),
        "min_experience": request.args.get("min_experience", "").strip(),
        "q": request.args.get("q", "").strip(),
    }
    where, args = ["a.job_id = ?"], [job_id]
    if f["status"] in STATUSES:
        where.append("a.status = ?")
        args.append(f["status"])
    try:
        if f["min_score"]:
            where.append("a.match_score >= ?")
            args.append(float(f["min_score"]))
        if f["min_experience"]:
            where.append("r.experience_years >= ?")
            args.append(float(f["min_experience"]))
    except ValueError:
        flash("Score and experience filters must be numbers.", "warning")
    if f["skill"]:
        where.append("EXISTS (SELECT 1 FROM resume_skills rs JOIN skills s ON s.skill_id = rs.skill_id "
                     "WHERE rs.resume_id = a.resume_id AND s.skill_name LIKE ?)")
        args.append(f"%{f['skill']}%")
    if f["q"]:
        where.append("(u.full_name LIKE ? OR r.parsed_name LIKE ? OR u.email LIKE ?)")
        args += [f"%{f['q']}%"] * 3
    clause = " WHERE " + " AND ".join(where)

    page_size = current_app.config["PAGE_SIZE"]
    total = query("SELECT COUNT(*) FROM applications a JOIN users u ON u.user_id = a.applicant_id "
                  "JOIN resumes r ON r.resume_id = a.resume_id" + clause, args, one=True)[0]
    pages = max(1, math.ceil(total / page_size))
    page = min(max(request.args.get("page", 1, type=int), 1), pages)
    rows = query(
        APPLICATION_SQL + clause +
        " ORDER BY a.match_score IS NULL, a.match_score DESC, a.applied_at LIMIT ? OFFSET ?",
        args + [page_size, (page - 1) * page_size],
    )
    stats = query(
        "SELECT COUNT(*) AS total, AVG(match_score) AS average, "
        "SUM(CASE WHEN status = 'Shortlisted' THEN 1 ELSE 0 END) AS shortlisted, "
        "SUM(CASE WHEN analysis_status != 'completed' THEN 1 ELSE 0 END) AS waiting "
        "FROM applications WHERE job_id = ?",
        (job_id,),
        one=True,
    )
    return render_template(
        "applications/ranked.html", job=job, skills=job_skills(job_id), applications=rows,
        resume_skill_map=resume_skills([r["resume_id"] for r in rows]), filters=f, stats=stats,
        page=page, pages=pages, total=total, offset=(page - 1) * page_size, statuses=STATUSES,
    )


@bp.route("/applications/<int:application_id>")
@recruiter_required
def candidate(application_id: int):
    app_row = get_visible_application(application_id)
    questions = query("SELECT * FROM interview_questions WHERE application_id = ? ORDER BY category DESC, "
                      "question_id", (application_id,))
    return render_template(
        "applications/candidate.html", a=app_row, parsed=json_obj(app_row["parsed_json"]),
        skills=resume_skills([app_row["resume_id"]]).get(app_row["resume_id"], []),
        matched=json_list(app_row["matched_skills"]), missing=json_list(app_row["missing_skills"]),
        questions=questions, statuses=STATUSES,
    )


@bp.route("/applications/<int:application_id>/status", methods=["POST"])
@recruiter_required
def update_status(application_id: int):
    app_row = get_visible_application(application_id)
    new_status = request.form.get("status", "")
    if new_status not in STATUSES:
        abort(400)
    if new_status != app_row["status"]:
        execute("UPDATE applications SET status = ?, updated_at = ? WHERE application_id = ?",
                (new_status, utcnow(), application_id))
        # "Shortlist / Reject / Hold" includes Send Email Notification (use case diagram).
        email_service.notify_status_change(application_id)
        flash(f"{app_row['parsed_name'] or app_row['full_name']} is now {new_status}.", "success")
    return redirect(safe_next(request.form.get("next"),
                             url_for("applications.candidate", application_id=application_id)))


@bp.route("/applications/<int:application_id>/reanalyze", methods=["POST"])
@recruiter_required
def reanalyze(application_id: int):
    get_visible_application(application_id)
    status = schedule_analysis([application_id], force=True)
    flash("Analysis started." if status else "Nothing to analyse.", "info")
    return redirect(safe_next(request.form.get("next"),
                             url_for("applications.candidate", application_id=application_id)))


@bp.route("/jobs/<int:job_id>/analyze", methods=["POST"])
@recruiter_required
def analyze_job(job_id: int):
    """Bulk analysis (NFR-01): pending ones by default, or every applicant after the job changed."""
    get_owned_job(job_id)
    redo_all = request.form.get("scope") == "all"
    sql = "SELECT application_id FROM applications WHERE job_id = ?"
    if not redo_all:
        sql += " AND analysis_status IN ('queued', 'pending', 'failed')"
    ids = [r["application_id"] for r in query(sql + " ORDER BY applied_at", (job_id,))]
    started = schedule_analysis(ids, force=redo_all)
    if not ids:
        flash("All applications are already analysed.", "info")
    elif current_app.config["ANALYSIS_MODE"] == "sync" and started < len(ids):
        flash(f"Analysed {started} of {len(ids)}. Click again to continue.", "info")
    else:
        flash(f"Analysis started for {started} application(s). Scores appear as they finish.", "success")
    return redirect(url_for("applications.ranked", job_id=job_id))


# ---------------------------------------------------------------- shared
@bp.route("/applications/<int:application_id>/resume")
@login_required
def download_resume(application_id: int):
    app_row = get_visible_application(application_id)
    path = storage.resume_path(app_row["stored_filename"])
    if not path.exists():
        abort(404)
    mimetype = ("application/pdf" if app_row["file_type"] == "pdf"
                else "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    return send_file(path, mimetype=mimetype, as_attachment=True, download_name=app_row["original_filename"])


@bp.route("/applications/<int:application_id>/analysis-status")
@login_required
def analysis_status(application_id: int):
    app_row = get_visible_application(application_id)
    return jsonify(status=app_row["analysis_status"], score=app_row["match_score"])
