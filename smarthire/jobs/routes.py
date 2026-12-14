"""FR-02 job management (recruiter) and FR-03 job browsing (applicant)."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ..db import execute, get_db, query, upsert_skills, utcnow
from ..security import applicant_required, recruiter_required, safe_next

bp = Blueprint("jobs", __name__)


# ---------------------------------------------------------------- helpers
def job_skills(job_id: int) -> list[str]:
    return [r["skill_name"] for r in query(
        "SELECT s.skill_name FROM job_skills js JOIN skills s ON s.skill_id = js.skill_id "
        "WHERE js.job_id = ? ORDER BY s.skill_name COLLATE NOCASE",
        (job_id,),
    )]


def get_owned_job(job_id: int):
    job = query("SELECT * FROM jobs WHERE job_id = ?", (job_id,), one=True)
    if job is None or job["recruiter_id"] != g.user["user_id"]:
        abort(404)
    return job


def _read_form() -> tuple[dict, str | None]:
    form = {
        "title": request.form.get("title", "").strip(),
        "company": request.form.get("company", "").strip(),
        "location": request.form.get("location", "").strip(),
        "description": request.form.get("description", "").strip(),
        "min_experience": request.form.get("min_experience", "0").strip() or "0",
        "skills": request.form.get("skills", "").strip(),
    }
    skills = [s.strip() for s in form["skills"].split(",") if s.strip()]
    if not 3 <= len(form["title"]) <= 150:
        return form, "Title must be 3 to 150 characters."
    if len(form["description"]) < 20:
        return form, "Description must be at least 20 characters."
    if not form["min_experience"].isdigit() or int(form["min_experience"]) > 50:
        return form, "Minimum experience must be a whole number of years from 0 to 50."
    if not skills:
        return form, "Add at least one required skill."
    if len(skills) > 30:
        return form, "Use at most 30 skills."
    form["skill_list"] = skills
    return form, None


def _save_skills(job_id: int, names: list[str]) -> None:
    db = get_db()
    db.execute("DELETE FROM job_skills WHERE job_id = ?", (job_id,))
    for skill_id in upsert_skills(names):
        db.execute("INSERT OR IGNORE INTO job_skills (job_id, skill_id) VALUES (?, ?)", (job_id, skill_id))


# ---------------------------------------------------------------- applicant
@bp.route("/browse")
@applicant_required
def browse():
    search = request.args.get("q", "").strip()
    sql = (
        "SELECT j.*, u.full_name AS recruiter_name, "
        "(SELECT application_id FROM applications a WHERE a.job_id = j.job_id AND a.applicant_id = ?) AS my_application "
        "FROM jobs j JOIN users u ON u.user_id = j.recruiter_id WHERE j.status = 'Open'"
    )
    args: list = [g.user["user_id"]]
    if search:
        sql += " AND (j.title LIKE ? OR j.company LIKE ? OR j.location LIKE ? OR EXISTS (" \
               "SELECT 1 FROM job_skills js JOIN skills s ON s.skill_id = js.skill_id " \
               "WHERE js.job_id = j.job_id AND s.skill_name LIKE ?))"
        like = f"%{search}%"
        args += [like, like, like, like]
    jobs = query(sql + " ORDER BY j.created_at DESC", args)
    skills = {job["job_id"]: job_skills(job["job_id"]) for job in jobs}
    return render_template("jobs/browse.html", jobs=jobs, skills=skills, search=search)


@bp.route("/browse/<int:job_id>")
@applicant_required
def detail(job_id: int):
    job = query(
        "SELECT j.*, u.full_name AS recruiter_name FROM jobs j JOIN users u ON u.user_id = j.recruiter_id "
        "WHERE j.job_id = ?",
        (job_id,),
        one=True,
    )
    application = query(
        "SELECT * FROM applications WHERE job_id = ? AND applicant_id = ?", (job_id, g.user["user_id"]), one=True
    )
    # Closed jobs stay visible only to people who already applied.
    if job is None or (job["status"] != "Open" and application is None):
        abort(404)
    feedback = None
    if application is not None:
        feedback = query("SELECT * FROM resume_feedback WHERE application_id = ?",
                         (application["application_id"],), one=True)
    return render_template("jobs/detail.html", job=job, skills=job_skills(job_id),
                           application=application, feedback=feedback)


# ---------------------------------------------------------------- recruiter
@bp.route("/jobs")
@recruiter_required
def manage():
    jobs = query(
        "SELECT j.*, COUNT(a.application_id) AS applications, AVG(a.match_score) AS average_score, "
        "SUM(CASE WHEN a.status = 'Shortlisted' THEN 1 ELSE 0 END) AS shortlisted "
        "FROM jobs j LEFT JOIN applications a ON a.job_id = j.job_id "
        "WHERE j.recruiter_id = ? GROUP BY j.job_id ORDER BY j.created_at DESC",
        (g.user["user_id"],),
    )
    return render_template("jobs/manage.html", jobs=jobs)


@bp.route("/jobs/new", methods=["GET", "POST"])
@recruiter_required
def create():
    form = {"title": "", "company": "", "location": "", "description": "", "min_experience": "0", "skills": ""}
    if request.method == "POST":
        form, error = _read_form()
        if error is None:
            now = utcnow()
            job_id = execute(
                "INSERT INTO jobs (recruiter_id, title, company, location, description, min_experience, "
                "status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'Open', ?, ?)",
                (g.user["user_id"], form["title"], form["company"] or None, form["location"] or None,
                 form["description"], int(form["min_experience"]), now, now),
                commit=False,
            )
            _save_skills(job_id, form["skill_list"])
            get_db().commit()
            flash("Job posted. Applicants can now apply.", "success")
            return redirect(url_for("applications.ranked", job_id=job_id))
        flash(error, "danger")
    return render_template("jobs/form.html", form=form, job=None)


@bp.route("/jobs/<int:job_id>/edit", methods=["GET", "POST"])
@recruiter_required
def edit(job_id: int):
    job = get_owned_job(job_id)
    form = dict(job)
    form["skills"] = ", ".join(job_skills(job_id))
    form["min_experience"] = str(job["min_experience"])
    if request.method == "POST":
        form, error = _read_form()
        if error is None:
            execute(
                "UPDATE jobs SET title = ?, company = ?, location = ?, description = ?, min_experience = ?, "
                "updated_at = ? WHERE job_id = ?",
                (form["title"], form["company"] or None, form["location"] or None, form["description"],
                 int(form["min_experience"]), utcnow(), job_id),
                commit=False,
            )
            _save_skills(job_id, form["skill_list"])
            get_db().commit()
            flash("Job updated. Use “Re-analyse all” if you want existing applicants re-scored.", "success")
            return redirect(url_for("applications.ranked", job_id=job_id))
        flash(error, "danger")
    return render_template("jobs/form.html", form=form, job=job)


@bp.route("/jobs/<int:job_id>/status", methods=["POST"])
@recruiter_required
def toggle_status(job_id: int):
    job = get_owned_job(job_id)
    new_status = "Closed" if job["status"] == "Open" else "Open"
    execute("UPDATE jobs SET status = ?, updated_at = ? WHERE job_id = ?", (new_status, utcnow(), job_id))
    flash(f"Job is now {new_status.lower()}.", "info")
    return redirect(safe_next(request.form.get("next"), url_for("jobs.manage")))


@bp.route("/jobs/<int:job_id>/delete", methods=["POST"])
@recruiter_required
def delete(job_id: int):
    job = get_owned_job(job_id)
    execute("DELETE FROM jobs WHERE job_id = ?", (job_id,))
    flash(f"Deleted “{job['title']}” and its applications.", "info")
    return redirect(url_for("jobs.manage"))
