"""FR-14 recruiter dashboard: applications per job, average match score, most common skills."""

from flask import Blueprint, g, render_template

from ..db import query
from ..security import recruiter_required

bp = Blueprint("dashboard", __name__)


@bp.route("/dashboard")
@recruiter_required
def index():
    uid = g.user["user_id"]
    totals = query(
        "SELECT (SELECT COUNT(*) FROM jobs WHERE recruiter_id = ?) AS jobs, "
        "(SELECT COUNT(*) FROM jobs WHERE recruiter_id = ? AND status = 'Open') AS open_jobs, "
        "COUNT(a.application_id) AS applications, AVG(a.match_score) AS average_score, "
        "SUM(CASE WHEN a.status = 'Shortlisted' THEN 1 ELSE 0 END) AS shortlisted, "
        "SUM(CASE WHEN a.analysis_status != 'completed' THEN 1 ELSE 0 END) AS waiting "
        "FROM applications a JOIN jobs j ON j.job_id = a.job_id WHERE j.recruiter_id = ?",
        (uid, uid, uid),
        one=True,
    )
    per_job = query(
        "SELECT j.job_id, j.title, j.status, COUNT(a.application_id) AS applications, "
        "AVG(a.match_score) AS average_score, "
        "SUM(CASE WHEN a.status = 'Shortlisted' THEN 1 ELSE 0 END) AS shortlisted "
        "FROM jobs j LEFT JOIN applications a ON a.job_id = j.job_id WHERE j.recruiter_id = ? "
        "GROUP BY j.job_id ORDER BY applications DESC, j.created_at DESC",
        (uid,),
    )
    # Skills of candidates who applied to this recruiter's jobs only.
    top_skills = query(
        "SELECT s.skill_name, COUNT(DISTINCT a.applicant_id) AS candidates FROM applications a "
        "JOIN jobs j ON j.job_id = a.job_id JOIN resume_skills rs ON rs.resume_id = a.resume_id "
        "JOIN skills s ON s.skill_id = rs.skill_id WHERE j.recruiter_id = ? "
        "GROUP BY s.skill_id ORDER BY candidates DESC, s.skill_name LIMIT 10",
        (uid,),
    )
    status_counts = {r["status"]: r["n"] for r in query(
        "SELECT a.status, COUNT(*) AS n FROM applications a JOIN jobs j ON j.job_id = a.job_id "
        "WHERE j.recruiter_id = ? GROUP BY a.status",
        (uid,),
    )}
    recent = query(
        "SELECT a.application_id, a.match_score, a.status, a.applied_at, u.full_name, j.title "
        "FROM applications a JOIN jobs j ON j.job_id = a.job_id JOIN users u ON u.user_id = a.applicant_id "
        "WHERE j.recruiter_id = ? ORDER BY a.applied_at DESC LIMIT 6",
        (uid,),
    )
    return render_template("dashboard.html", totals=totals, per_job=per_job, top_skills=top_skills,
                           status_counts=status_counts, recent=recent)
