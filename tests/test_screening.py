"""FR-02 to FR-15: jobs, applications, AI pipeline, status emails, reports, dashboard, scheduler tasks."""

import json

import pytest
from conftest import apply, create_job, logout, make_docx, make_pdf, post, register

from smarthire.ai import providers
from smarthire.ai import service as ai_service
from smarthire.db import query


def _setup(client, title="Junior Python Developer"):
    register(client, "rec@example.com", role="Recruiter", name="Ayesha Khan")
    job_id = create_job(client, title=title)
    logout(client)
    register(client, "app@example.com", name="Sara Malik")
    return job_id


def _as_recruiter(client):
    logout(client)
    post(client, "/login", {"email": "rec@example.com", "password": "password123"})


# ---------------------------------------------------------------- FR-02 jobs
def test_job_crud_and_ownership(app, client):
    register(client, "rec@example.com", role="Recruiter")
    resp = post(client, "/jobs/new", {"title": "AB", "description": "short", "skills": ""})
    assert b"Title must be" in resp.data
    job_id = create_job(client, skills="Python, python, SQL")
    with app.app_context():
        skills = query("SELECT s.skill_name FROM job_skills js JOIN skills s USING (skill_id) WHERE job_id = ?",
                       (job_id,))
        assert sorted(r[0] for r in skills) == ["Python", "SQL"]  # case-insensitive de-duplication

    resp = post(client, f"/jobs/{job_id}/edit", {"title": "Python Developer", "description": "x" * 30,
                                                 "skills": "Python, Django", "min_experience": "2"})
    assert resp.status_code == 302
    assert b"Python Developer" in client.get(f"/jobs/{job_id}/applicants").data

    post(client, f"/jobs/{job_id}/status")
    with app.app_context():
        assert query("SELECT status FROM jobs WHERE job_id = ?", (job_id,), one=True)[0] == "Closed"

    other = app.test_client()
    register(other, "other@example.com", role="Recruiter")
    assert other.get(f"/jobs/{job_id}/edit").status_code == 404
    assert other.get(f"/jobs/{job_id}/applicants").status_code == 404
    assert other.get(f"/jobs/{job_id}/export.csv").status_code == 404

    post(client, f"/jobs/{job_id}/delete")
    with app.app_context():
        assert query("SELECT COUNT(*) FROM jobs", one=True)[0] == 0


def test_applicants_only_see_open_jobs(client):
    register(client, "rec@example.com", role="Recruiter")
    open_id = create_job(client, title="Open Role")
    closed_id = create_job(client, title="Closed Role")
    post(client, f"/jobs/{closed_id}/status")
    logout(client)
    register(client, "app@example.com")
    page = client.get("/browse").data
    assert b"Open Role" in page and b"Closed Role" not in page
    assert client.get(f"/browse/{closed_id}").status_code == 404
    assert b"Open Role" in client.get("/browse?q=python").data
    assert client.get(f"/browse/{open_id}").status_code == 200


# ---------------------------------------------------------------- FR-03 to FR-06, FR-11
def test_apply_parse_and_score(app, client, with_ai):
    job_id = _setup(client)
    resp = apply(client, job_id)
    assert resp.status_code == 302
    page = client.get(f"/browse/{job_id}").data
    assert b"82" in page and b"Strong Python and Flask" in page and b"Git" in page

    with app.app_context():
        a = query("SELECT * FROM applications", one=True)
        assert a["analysis_status"] == "completed" and a["match_score"] == 82 and a["ai_provider"] == "gemini"
        assert json.loads(a["missing_skills"]) == ["Git"]
        r = query("SELECT * FROM resumes", one=True)
        assert r["parsed_name"] == "Sara Malik" and r["experience_years"] == 1.5 and r["file_type"] == "pdf"
        assert query("SELECT COUNT(*) FROM resume_skills", one=True)[0] == 3  # "python" merged with "Python"
        logs = query("SELECT email_type, status FROM email_logs")
        assert [tuple(x) for x in logs] == [("Application Received", "skipped")]

    resp = apply(client, job_id, filename="again.pdf")
    assert b"already applied" in client.get(resp.headers["Location"]).data
    with app.app_context():
        assert query("SELECT COUNT(*) FROM applications", one=True)[0] == 1


def test_docx_resume(app, client, with_ai):
    job_id = _setup(client)
    apply(client, job_id, content=make_docx(), filename="cv.docx")
    with app.app_context():
        assert query("SELECT file_type FROM resumes", one=True)[0] == "docx"


@pytest.mark.parametrize("content,filename,message", [
    (b"plain text pretending to be a pdf" * 5, "resume.pdf", b"Only PDF and DOCX"),
    (make_pdf(), "resume.txt", b"Only PDF and DOCX"),
    (make_pdf(text="Hi"), "resume.pdf", b"could not read enough text"),
    (b"", "resume.pdf", b"Only PDF and DOCX"),
])
def test_upload_validation(app, client, with_ai, content, filename, message):
    job_id = _setup(client)
    resp = apply(client, job_id, content=content, filename=filename)
    assert message in client.get(resp.headers["Location"]).data
    with app.app_context():
        assert query("SELECT COUNT(*) FROM applications", one=True)[0] == 0


def test_upload_too_large(app, client, with_ai):
    app.config["MAX_RESUME_MB"] = 1
    job_id = _setup(client)
    resp = apply(client, job_id, content=make_pdf() + b"0" * (1024 * 1024 + 10))
    assert b"smaller than 1 MB" in client.get(resp.headers["Location"]).data


# ---------------------------------------------------------------- NFR-05, FR-15
def test_no_ai_keys_leaves_application_pending(app, client):
    job_id = _setup(client)
    apply(client, job_id)
    with app.app_context():
        a = query("SELECT * FROM applications", one=True)
        assert a["analysis_status"] == "pending"
        assert "GEMINI_API_KEY" in a["analysis_error"] and "GROQ_API_KEY" in a["analysis_error"]
    assert b"Waiting for AI" in client.get("/my-applications").data


def test_retry_pending_after_keys_added(app, client, monkeypatch):
    job_id = _setup(client)
    apply(client, job_id)
    monkeypatch.setattr(ai_service, "call_ai", __import__("conftest").fake_ai)
    runner = app.test_cli_runner()
    result = runner.invoke(args=["daily-tasks"])
    assert "Retried 1 application(s)" in result.output
    with app.app_context():
        assert query("SELECT analysis_status FROM applications", one=True)[0] == "completed"


def test_unexpected_error_marks_failed_not_running(app, client, monkeypatch):
    job_id = _setup(client)

    def boom(*_args):
        raise KeyError("surprise")

    monkeypatch.setattr(ai_service, "call_ai", boom)
    apply(client, job_id)
    with app.app_context():
        a = query("SELECT analysis_status, analysis_error FROM applications", one=True)
        assert a["analysis_status"] == "failed" and "KeyError" in a["analysis_error"]


def test_fallback_to_groq_after_rate_limit(app, monkeypatch):
    calls = []

    class Fake:
        def __init__(self, name, fail):
            self.name, self.fail = name, fail

        def generate_json(self, system_prompt, user_prompt):
            calls.append(self.name)
            if self.fail:
                raise providers.ProviderError("gemini returned 429")
            return providers.LLMResponse('```json\n{"ok": true}\n```', self.name, "m")

    monkeypatch.setattr(ai_service, "provider_chain", lambda cfg: [Fake("gemini", True), Fake("groq", False)])
    monkeypatch.setattr(ai_service.time, "sleep", lambda s: None)
    app.config["AI_MAX_RETRIES"] = 2
    with app.app_context():
        data, response = ai_service.call_ai("s", "u")
    assert data == {"ok": True} and response.provider == "groq"
    assert calls == ["gemini", "gemini", "gemini", "groq"]


def test_score_normalisation(app, monkeypatch):
    def fake(system, user):
        return {"score": "140", "summary": "Great fit", "matched_skills": "Python, SQL"}, \
            providers.LLMResponse("", "groq", "m")

    monkeypatch.setattr(ai_service, "call_ai", fake)
    with app.app_context():
        score, _ = ai_service.score_candidate("text", {"title": "t", "description": "d", "min_experience": 0}, [])
    assert score["score"] == 100 and score["justification"] == "Great fit"
    assert score["matched_skills"] == ["Python", "SQL"]


def test_score_without_justification_is_rejected(app, monkeypatch):
    monkeypatch.setattr(ai_service, "call_ai",
                        lambda s, u: ({"score": 50}, providers.LLMResponse("", "groq", "m")))
    with app.app_context(), pytest.raises(ai_service.AIUnavailableError):
        ai_service.score_candidate("text", {"title": "t", "description": "d", "min_experience": 0}, [])


def test_extract_json_tolerates_prose():
    assert ai_service.extract_json('Sure! Here it is: {"a": 1} Hope it helps') == {"a": 1}
    with pytest.raises(ai_service.AIUnavailableError):
        ai_service.extract_json("no json here")


# ---------------------------------------------------------------- FR-07, FR-08, FR-11
def test_ranking_filters_and_status_emails(app, client, with_ai):
    job_id = _setup(client)
    apply(client, job_id)
    second = app.test_client()
    register(second, "ali@example.com", name="Ali Raza")
    apply(second, job_id, content=make_docx(), filename="ali.docx")
    with app.app_context():
        from smarthire.db import get_db

        get_db().execute("UPDATE applications SET match_score = 40 WHERE applicant_id = "
                         "(SELECT user_id FROM users WHERE email = 'ali@example.com')")
        get_db().commit()
        ids = [r[0] for r in query("SELECT application_id FROM applications ORDER BY match_score DESC")]

    _as_recruiter(client)
    page = client.get(f"/jobs/{job_id}/applicants").data.decode()
    assert page.index("app@example.com") < page.index("ali@example.com")  # ranked by score
    assert "ali@example.com" not in client.get(f"/jobs/{job_id}/applicants?min_score=60").data.decode()
    assert "ali@example.com" in client.get(f"/jobs/{job_id}/applicants?q=raza").data.decode()
    assert "app@example.com" not in client.get(f"/jobs/{job_id}/applicants?q=raza").data.decode()
    assert b"No applicants match" in client.get(f"/jobs/{job_id}/applicants?skill=Rust").data
    assert b"No applicants match" in client.get(f"/jobs/{job_id}/applicants?min_experience=5").data

    resp = post(client, f"/applications/{ids[0]}/status", {"status": "Shortlisted"})
    assert resp.status_code == 302
    post(client, f"/applications/{ids[1]}/status", {"status": "Rejected"})
    assert post(client, f"/applications/{ids[1]}/status", {"status": "Hired"}).status_code == 400
    with app.app_context():
        types = [r[0] for r in query("SELECT email_type FROM email_logs ORDER BY email_id")]
    assert types == ["Application Received", "Application Received", "Shortlisted", "Rejected"]

    # Applicant sees the new status; others cannot see the application.
    logout(client)
    post(client, "/login", {"email": "app@example.com", "password": "password123"})
    assert b"Shortlisted" in client.get("/my-applications").data
    assert client.get(f"/applications/{ids[1]}/resume").status_code == 404
    assert client.get(f"/applications/{ids[0]}/resume").status_code == 200
    assert client.get(f"/applications/{ids[0]}/analysis-status").json["status"] == "completed"


# ---------------------------------------------------------------- FR-09, FR-10
def test_interview_questions_and_feedback(app, client, with_ai):
    job_id = _setup(client)
    apply(client, job_id)
    with app.app_context():
        app_id = query("SELECT application_id FROM applications", one=True)[0]

    resp = post(client, f"/applications/{app_id}/feedback")
    assert resp.status_code == 302
    page = client.get(f"/browse/{job_id}").data
    assert b"Add Git experience" in page and b"Clear project section" in page

    _as_recruiter(client)
    assert post(client, f"/applications/{app_id}/feedback").status_code == 403
    resp = post(client, f"/applications/{app_id}/questions")
    assert resp.status_code == 302
    page = client.get(f"/applications/{app_id}").data
    assert b"Explain Flask blueprints." in page and b"Describe a deadline you missed." in page
    post(client, f"/applications/{app_id}/questions")  # regenerate replaces, not appends
    with app.app_context():
        assert query("SELECT COUNT(*) FROM interview_questions", one=True)[0] == 2


def test_questions_need_completed_analysis(app, client):
    job_id = _setup(client)
    apply(client, job_id)  # no AI keys: stays pending
    with app.app_context():
        app_id = query("SELECT application_id FROM applications", one=True)[0]
    _as_recruiter(client)
    resp = post(client, f"/applications/{app_id}/questions", follow_redirects=True)
    assert b"Wait for the AI analysis" in resp.data


# ---------------------------------------------------------------- FR-12, FR-13, FR-14
def test_reports_dashboard_and_daily_summary(app, client, with_ai):
    job_id = _setup(client)
    apply(client, job_id)
    _as_recruiter(client)

    csv_resp = client.get(f"/jobs/{job_id}/export.csv")
    text = csv_resp.data.decode("utf-8-sig")
    assert csv_resp.mimetype == "text/csv" and "Sara Malik" in text and "Strong Python and Flask" in text
    pdf_resp = client.get(f"/jobs/{job_id}/export.pdf")
    assert pdf_resp.mimetype == "application/pdf" and pdf_resp.data.startswith(b"%PDF")

    page = client.get("/dashboard").data
    assert b"Applications per job" in page and b"Flask" in page and b"82" in page

    result = app.test_cli_runner().invoke(args=["daily-summary"])
    assert "Sent 1 summary email(s)" in result.output
    with app.app_context():
        assert query("SELECT COUNT(*) FROM email_logs WHERE email_type = 'Daily Summary' "
                     "AND application_id IS NULL", one=True)[0] == 1


def test_seed_command(app):
    result = app.test_cli_runner().invoke(args=["seed"])
    assert "Demo data ready" in result.output
    with app.app_context():
        assert query("SELECT COUNT(*) FROM jobs", one=True)[0] == 3
    app.test_cli_runner().invoke(args=["seed"])  # idempotent
    with app.app_context():
        assert query("SELECT COUNT(*) FROM jobs", one=True)[0] == 3


def test_every_page_renders(app, client, with_ai):
    job_id = _setup(client)
    apply(client, job_id)
    with app.app_context():
        app_id = query("SELECT application_id FROM applications", one=True)[0]
    for url in ("/browse", f"/browse/{job_id}", "/my-applications", "/account"):
        assert client.get(url).status_code == 200, url
    _as_recruiter(client)
    for url in ("/dashboard", "/jobs", "/jobs/new", f"/jobs/{job_id}/edit", f"/jobs/{job_id}/applicants",
                f"/applications/{app_id}", "/account", "/nope"):
        expected = 404 if url == "/nope" else 200
        assert client.get(url).status_code == expected, url
    logout(client)
    for url in ("/login", "/register", "/forgot-password"):
        assert client.get(url).status_code == 200, url
