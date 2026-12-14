"""SmartHire: AI-powered resume screening and interview preparation (Flask application)."""

import logging
from pathlib import Path

from flask import Flask, g, redirect, render_template, url_for

from . import db
from .config import DEFAULT_SECRET, load_config
from .security import RECRUITER, csrf_protect, csrf_token, load_logged_in_user

__version__ = "1.0.0"


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=False)
    app.config.update(load_config())
    if overrides:
        app.config.update(overrides)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if app.config["ENVIRONMENT"] == "production" and app.config["SECRET_KEY"] == DEFAULT_SECRET:
        raise RuntimeError("Set SECRET_KEY in .env before running in production.")

    if app.config["ENVIRONMENT"] == "production":
        # PythonAnywhere and Render sit behind a proxy: use the visitor's real IP (login rate limit)
        # and the original https scheme.
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    db.init_schema(app.config["DATABASE"])
    db.init_app(app)

    app.before_request(load_logged_in_user)
    app.before_request(csrf_protect)
    app.jinja_env.globals["csrf_token"] = csrf_token
    _register_filters(app)

    # Blueprints (NFR-08): authentication, jobs, applications, AI, reports, dashboard.
    from .ai.routes import bp as ai_bp
    from .applications.routes import bp as applications_bp
    from .auth.routes import bp as auth_bp
    from .dashboard.routes import bp as dashboard_bp
    from .jobs.routes import bp as jobs_bp
    from .reports.routes import bp as reports_bp

    for blueprint in (auth_bp, jobs_bp, applications_bp, ai_bp, reports_bp, dashboard_bp):
        app.register_blueprint(blueprint)

    @app.route("/")
    def index():
        user = g.get("user")
        if user is None:
            return redirect(url_for("auth.login"))
        if user["role"] == RECRUITER:
            return redirect(url_for("dashboard.index"))
        return redirect(url_for("jobs.browse"))

    @app.route("/health")
    def health():
        return {"status": "ok", "app": "SmartHire", "version": __version__}

    for code, title in ((400, "Bad request"), (403, "Not allowed"), (404, "Not found"),
                        (413, "File too large"), (500, "Something went wrong")):
        app.register_error_handler(code, _error_handler(code, title))

    from .cli import register_cli

    register_cli(app)

    if app.config["ENABLE_SCHEDULER"] and not app.config.get("TESTING"):
        from .services.scheduler import start_scheduler

        start_scheduler(app)

    return app


def _error_handler(code: int, title: str):
    def handler(error):
        message = getattr(error, "description", None) or title
        if code == 413:
            message = "The uploaded file is too large."
        return render_template("error.html", code=code, title=title, message=message), code

    return handler


def _register_filters(app: Flask) -> None:
    from datetime import datetime

    @app.template_filter("date")
    def format_date(value, fmt="%d %b %Y"):
        if not value:
            return ""
        try:
            return datetime.fromisoformat(str(value)).strftime(fmt)
        except ValueError:
            return str(value)[:10]

    @app.template_filter("score")
    def format_score(value):
        return "—" if value is None else f"{value:.0f}"

    @app.template_filter("fromjson")
    def from_json(value):
        return db.json_list(value)
