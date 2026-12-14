"""Command-line tasks: `flask --app wsgi <command>`.

On PythonAnywhere, set the free daily scheduled task to:  flask --app wsgi daily-tasks
"""

import click

from .db import execute, get_db, query, upsert_skills, utcnow
from .security import APPLICANT, RECRUITER, hash_password

DEMO_PASSWORD = "password123"

DEMO_JOBS = [
    {
        "title": "Junior Python Developer", "company": "Nimbus Labs", "location": "Lahore (Hybrid)",
        "min_experience": 1, "skills": ["Python", "Flask", "SQL", "Git"],
        "description": "Build and maintain web applications and REST APIs with Python and Flask. You will "
                       "write tests, work with SQL databases, review pull requests and ship small features "
                       "end to end. Python fundamentals, SQL and Git are required.",
    },
    {
        "title": "Data Science Intern", "company": "Nimbus Labs", "location": "Remote",
        "min_experience": 0, "skills": ["Python", "Pandas", "Machine Learning", "Statistics"],
        "description": "Six-month internship with the analytics team: data cleaning, exploratory analysis "
                       "and small machine learning experiments. Familiarity with Pandas and basic statistics "
                       "is expected. You will present findings to the team every week.",
    },
    {
        "title": "Frontend Developer", "company": "Orbit Studio", "location": "Karachi",
        "min_experience": 2, "skills": ["HTML", "CSS", "JavaScript", "Bootstrap"],
        "description": "Build responsive, accessible pages with HTML, CSS, JavaScript and Bootstrap. You "
                       "will work with designers, consume REST APIs and keep performance in mind. Two years "
                       "of professional frontend experience required.",
    },
]


def register_cli(app) -> None:
    @app.cli.command("seed")
    def seed() -> None:
        """Add a demo recruiter, a demo applicant and three jobs."""
        users = {}
        for email, name, role in (("recruiter@smarthire.dev", "Ayesha Khan", RECRUITER),
                                  ("applicant@smarthire.dev", "Bilal Ahmed", APPLICANT)):
            row = query("SELECT user_id FROM users WHERE email = ?", (email,), one=True)
            users[role] = row["user_id"] if row else execute(
                "INSERT INTO users (full_name, email, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
                (name, email, hash_password(DEMO_PASSWORD), role, utcnow()),
            )
        for spec in DEMO_JOBS:
            if query("SELECT 1 FROM jobs WHERE recruiter_id = ? AND title = ?",
                     (users[RECRUITER], spec["title"]), one=True):
                continue
            now = utcnow()
            job_id = execute(
                "INSERT INTO jobs (recruiter_id, title, company, location, description, min_experience, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (users[RECRUITER], spec["title"], spec["company"], spec["location"], spec["description"],
                 spec["min_experience"], now, now),
                commit=False,
            )
            for skill_id in upsert_skills(spec["skills"]):
                get_db().execute("INSERT INTO job_skills (job_id, skill_id) VALUES (?, ?)", (job_id, skill_id))
            get_db().commit()
        click.echo(f"Demo data ready. Log in as recruiter@smarthire.dev or applicant@smarthire.dev "
                   f"with password {DEMO_PASSWORD}")

    @app.cli.command("retry-pending")
    def retry_pending_command() -> None:
        """Retry analyses that are pending because the AI was unavailable (NFR-05)."""
        from .services.analysis import retry_pending

        click.echo(f"Retried {retry_pending()} application(s).")

    @app.cli.command("daily-summary")
    def daily_summary_command() -> None:
        """Email each recruiter a summary of the last 24 hours (FR-12)."""
        from .services.email import send_daily_summaries

        click.echo(f"Sent {send_daily_summaries()} summary email(s).")

    @app.cli.command("daily-tasks")
    def daily_tasks_command() -> None:
        """Both of the above; use this as the PythonAnywhere daily scheduled task."""
        from .services.analysis import retry_pending
        from .services.email import send_daily_summaries

        click.echo(f"Retried {retry_pending()} application(s); sent {send_daily_summaries()} summary email(s).")
