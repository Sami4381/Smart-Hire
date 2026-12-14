import io
import json

import pytest

from smarthire import create_app
from smarthire.ai import service as ai_service
from smarthire.ai.providers import LLMResponse
from smarthire.security import limiter


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    limiter.reset()
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "test.db"),
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "SECRET_KEY": "test-secret",
        "AI_MAX_RETRIES": 0,
        "EMAIL_ENABLED": False,
        "GEMINI_API_KEY": "",
        "GROQ_API_KEY": "",
    })
    yield app


@pytest.fixture
def client(app):
    return app.test_client()


def fake_ai(system_prompt: str, user_prompt: str):
    """Deterministic stand-in for Gemini/Groq, chosen by which prompt is being asked."""
    if "resume parser" in system_prompt:
        data = {"name": "Sara Malik", "email": "sara@example.com", "phone": "0300-1234567",
                "skills": ["Python", "Flask", "SQL", "python"],
                "education": [{"degree": "BS Computer Science", "institution": "VU", "year": "2025"}],
                "experience": [{"title": "Intern", "company": "Acme", "start": "2024", "end": "2025",
                                "summary": "Built Flask APIs"}],
                "projects": [{"name": "SmartHire", "description": "Resume screening"}],
                "total_experience_years": 1.5}
    elif "fair technical recruiter" in system_prompt:
        data = {"score": 82, "justification": "Strong Python and Flask; no Git evidence.",
                "matched_skills": ["Python", "Flask", "SQL"], "missing_skills": ["Git"],
                "experience_verdict": "meets"}
    elif "interview questions" in system_prompt:
        data = {"questions": [{"category": "Technical", "question": "Explain Flask blueprints.", "rationale": "Core"},
                              {"category": "Behavioral", "question": "Describe a deadline you missed.",
                               "rationale": "Ownership"}]}
    else:
        data = {"strengths": ["Clear project section"], "improvements": ["Add Git experience"]}
    return data, LLMResponse(json.dumps(data), "gemini", "test-model")


@pytest.fixture
def with_ai(monkeypatch):
    monkeypatch.setattr(ai_service, "call_ai", fake_ai)


# ---------------------------------------------------------------- helpers
def csrf(client) -> str:
    with client.session_transaction() as session:
        token = session.get("csrf_token")
        if not token:
            token = session["csrf_token"] = "test-token"
    return token


def post(client, url, data=None, **kwargs):
    data = dict(data or {})
    data.setdefault("csrf_token", csrf(client))
    return client.post(url, data=data, **kwargs)


def register(client, email, role="Applicant", name="Test User", password="password123"):
    return post(client, "/register", {"full_name": name, "email": email, "role": role,
                                      "password": password, "confirm_password": password})


def logout(client):
    return post(client, "/logout")


def make_pdf(text="Sara Malik\nPython developer with Flask, SQL and REST API experience.\n"
                  "BS Computer Science, Virtual University, 2025.") -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    y = 800
    for line in text.splitlines():
        pdf.drawString(50, y, line)
        y -= 18
    pdf.save()
    return buffer.getvalue()


def make_docx(text="Ali Raza\nData analyst skilled in Python, Pandas and statistics. Two years of experience.") -> bytes:
    from docx import Document

    doc = Document()
    for line in text.splitlines():
        doc.add_paragraph(line)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def create_job(client, title="Junior Python Developer", skills="Python, Flask, SQL, Git"):
    resp = post(client, "/jobs/new", {
        "title": title, "company": "Nimbus Labs", "location": "Lahore", "min_experience": "1",
        "skills": skills, "description": "Build Flask web applications and REST APIs with SQL databases.",
    })
    assert resp.status_code == 302, resp.data
    return int(resp.headers["Location"].split("/jobs/")[1].split("/")[0])


def apply(client, job_id, content=None, filename="resume.pdf"):
    return post(client, f"/browse/{job_id}/apply",
                {"resume": (io.BytesIO(content if content is not None else make_pdf()), filename),
                 "cover_letter": "Keen to join."},
                content_type="multipart/form-data")
