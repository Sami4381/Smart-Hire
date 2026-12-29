"""FR-01 user management and NFR-02 / NFR-03 security and privacy."""

import io

from conftest import apply, create_job, csrf, logout, make_pdf, post, register

from smarthire import create_app


def test_health(client):
    assert client.get("/health").json["status"] == "ok"


def test_register_login_logout(client):
    resp = register(client, "rec@example.com", role="Recruiter", name="Ayesha")
    assert resp.status_code == 302 and resp.headers["Location"] == "/"
    assert client.get("/", follow_redirects=False).headers["Location"] == "/dashboard"
    logout(client)
    assert client.get("/dashboard").status_code == 302  # back to login

    resp = post(client, "/login", {"email": "REC@example.com", "password": "password123"})
    assert resp.status_code == 302
    assert b"Ayesha" in client.get("/dashboard").data


def test_password_is_salted_hash(app, client):
    register(client, "a@example.com")
    register_other = app.test_client()
    register(register_other, "b@example.com")
    with app.app_context():
        from smarthire.db import query

        hashes = [r["password_hash"] for r in query("SELECT password_hash FROM users")]
    assert all("password123" not in h for h in hashes)
    assert hashes[0] != hashes[1]  # same password, different salt


def test_duplicate_and_invalid_registration(client):
    register(client, "dup@example.com")
    logout(client)
    resp = register(client, "dup@example.com")
    assert b"already exists" in resp.data
    resp = post(client, "/register", {"full_name": "X Y", "email": "bad", "role": "Applicant",
                                      "password": "password123", "confirm_password": "password123"})
    assert b"valid email" in resp.data
    resp = post(client, "/register", {"full_name": "X Y", "email": "x@example.com", "role": "Admin",
                                      "password": "password123", "confirm_password": "password123"})
    assert b"Recruiter or Applicant" in resp.data


def test_wrong_password_and_rate_limit(client):
    register(client, "user@example.com")
    logout(client)
    for _ in range(5):
        resp = post(client, "/login", {"email": "user@example.com", "password": "wrong-pass"})
        assert b"Incorrect email or password" in resp.data
    resp = post(client, "/login", {"email": "user@example.com", "password": "password123"})
    assert resp.status_code == 429


def test_csrf_required(client):
    resp = client.post("/login", data={"email": "x@example.com", "password": "password123"})
    assert resp.status_code == 400


def test_logout_requires_post(client):
    register(client, "u@example.com")
    assert client.get("/logout").status_code == 405


def test_role_guards(client):
    register(client, "app@example.com")
    assert client.get("/dashboard").status_code == 403
    assert client.get("/jobs/new").status_code == 403
    logout(client)
    register(client, "rec@example.com", role="Recruiter")
    assert client.get("/browse").status_code == 403
    assert client.get("/my-applications").status_code == 403


def test_open_redirect_blocked(client):
    register(client, "u@example.com")
    logout(client)
    resp = post(client, "/login?next=//evil.example.com", {"email": "u@example.com", "password": "password123"})
    assert resp.headers["Location"] == "/"


def test_password_reset_flow(client):
    register(client, "reset@example.com")
    logout(client)
    resp = post(client, "/forgot-password", {"email": "reset@example.com"})
    assert b"Development mode" in resp.data  # link shown only in development with email off
    link = resp.data.split(b'href="http://127.0.0.1:5000')[1].split(b'"')[0].decode()
    resp = post(client, link, {"password": "newpassword1", "confirm_password": "newpassword1"})
    assert resp.status_code == 302
    assert post(client, "/login", {"email": "reset@example.com", "password": "newpassword1"}).status_code == 302
    logout(client)
    # The link is single use.
    assert client.get(link).status_code == 302


def test_reset_link_never_shown_in_production(tmp_path, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "p.db"), "UPLOAD_FOLDER": str(tmp_path / "u"),
                      "SECRET_KEY": "prod-secret", "EMAIL_ENABLED": False, "SESSION_COOKIE_SECURE": False})
    client = app.test_client()
    register(client, "victim@example.com")
    logout(client)
    resp = post(client, "/forgot-password", {"email": "victim@example.com"})
    assert b"reset-password/" not in resp.data
    assert b"If that email is registered" in resp.data


def test_production_refuses_default_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    try:
        create_app({"DATABASE": str(tmp_path / "x.db"), "UPLOAD_FOLDER": str(tmp_path / "u"),
                    "SECRET_KEY": "dev-only-change-me"})
    except RuntimeError as exc:
        assert "SECRET_KEY" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")


def test_delete_account_removes_resume_files(app, client, with_ai):
    register(client, "rec@example.com", role="Recruiter")
    job_id = create_job(client)
    logout(client)
    register(client, "app@example.com")
    apply(client, job_id)
    from pathlib import Path

    uploads = Path(app.config["UPLOAD_FOLDER"])
    assert len(list(uploads.iterdir())) == 1
    resp = post(client, "/account/delete", {"password": "wrong"})
    assert len(list(uploads.iterdir())) == 1
    resp = post(client, "/account/delete", {"password": "password123"})
    assert resp.status_code == 302
    assert list(uploads.iterdir()) == []
    with app.app_context():
        from smarthire.db import query

        assert query("SELECT COUNT(*) FROM applications", one=True)[0] == 0
        assert query("SELECT COUNT(*) FROM resumes", one=True)[0] == 0


def test_login_and_register_share_one_page(client):
    for url, mode in (("/login", "login"), ("/register", "register")):
        page = client.get(url).data.decode()
        assert f'data-mode="{mode}"' in page
        assert 'id="pane-login"' in page and 'id="pane-register"' in page
        assert page.count('data-toggle-password=') == 3  # login + register + confirm
    # A failed registration comes back on the register panel with the typed values kept.
    resp = post(client, "/register", {"full_name": "Sara", "email": "bad", "role": "Recruiter",
                                      "password": "password123", "confirm_password": "password123"})
    page = resp.data.decode()
    assert 'data-mode="register"' in page and 'value="Sara"' in page
    assert 'id="role-Recruiter" value="Recruiter" checked' in page
    # A failed login comes back on the login panel.
    page = post(client, "/login", {"email": "nobody@example.com", "password": "x"}).data.decode()
    assert 'data-mode="login"' in page and 'value="nobody@example.com"' in page
