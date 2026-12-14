"""Status emails (FR-11), the recruiter daily summary (FR-12) and password reset emails.

Every message is recorded in EMAIL_LOGS. With EMAIL_ENABLED=false nothing is sent and the
log says `skipped`, so the app still works without Gmail credentials.
"""

import logging
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from flask import current_app

from ..db import execute, query, utcnow

logger = logging.getLogger(__name__)

SIGNATURE = "\n\nRegards,\nSmartHire"


def _deliver(recipient: str, subject: str, body: str) -> None:
    cfg = current_app.config
    message = EmailMessage()
    message["From"] = cfg["EMAIL_FROM"]
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=15) as smtp:
        smtp.starttls()
        smtp.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
        smtp.send_message(message)


def send(user, email_type: str, subject: str, body: str, application_id: int | None = None) -> str:
    status, error = "skipped", None
    if current_app.config["EMAIL_ENABLED"]:
        try:
            _deliver(user["email"], subject, body)
            status = "sent"
        except (smtplib.SMTPException, OSError) as exc:
            status, error = "failed", str(exc)[:500]
            logger.warning("Email to %s failed: %s", user["email"], exc)
    else:
        logger.info("Email disabled; skipped '%s' to %s", subject, user["email"])
    execute(
        "INSERT INTO email_logs (user_id, application_id, email_type, recipient, subject, status, error, sent_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (user["user_id"], application_id, email_type, user["email"], subject, status, error, utcnow()),
    )
    return status


def _application(application_id: int):
    return query(
        "SELECT a.application_id, a.status, j.title, j.company, u.user_id, u.email, u.full_name "
        "FROM applications a JOIN jobs j ON j.job_id = a.job_id JOIN users u ON u.user_id = a.applicant_id "
        "WHERE a.application_id = ?",
        (application_id,),
        one=True,
    )


def _role(row) -> str:
    return row["title"] + (f" at {row['company']}" if row["company"] else "")


def notify_application_received(application_id: int) -> None:
    row = _application(application_id)
    body = (
        f"Hi {row['full_name']},\n\nWe have received your application for {_role(row)}. "
        "Our team will review it and you will get an email when its status changes." + SIGNATURE
    )
    send(row, "Application Received", f"Application received: {row['title']}", body, application_id)


STATUS_MESSAGES = {
    "Shortlisted": ("Shortlisted", "Good news: you have been shortlisted",
                    "Congratulations! You have been shortlisted for {role}. The recruiter will contact "
                    "you about the next steps."),
    "Rejected": ("Rejected", "Update on your application",
                 "Thank you for applying for {role}. After careful review, the recruiter has decided not "
                 "to move forward with your application this time. We wish you the best in your search."),
    "On Hold": ("On Hold", "Your application is on hold",
                "Your application for {role} has been put on hold. The recruiter may come back to it "
                "later; no action is needed from you."),
}


def notify_status_change(application_id: int) -> None:
    row = _application(application_id)
    if row["status"] not in STATUS_MESSAGES:
        return
    email_type, subject, template = STATUS_MESSAGES[row["status"]]
    body = f"Hi {row['full_name']},\n\n" + template.format(role=_role(row)) + SIGNATURE
    send(row, email_type, f"{subject}: {row['title']}", body, application_id)


def notify_password_reset(user, link: str) -> None:
    minutes = current_app.config["PASSWORD_RESET_MINUTES"]
    body = (
        f"Hi {user['full_name']},\n\nWe received a request to reset your SmartHire password. "
        f"Open this link within {minutes} minutes to choose a new one:\n\n{link}\n\n"
        "If you did not ask for this, you can ignore this email." + SIGNATURE
    )
    send(user, "Password Reset", "Reset your SmartHire password", body)


def send_daily_summaries() -> int:
    """FR-12: one email per recruiter listing the last 24 hours of applications."""
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
    sent = 0
    for recruiter in query("SELECT * FROM users WHERE role = 'Recruiter' AND is_active = 1"):
        rows = query(
            "SELECT u.full_name, j.title, a.match_score FROM applications a "
            "JOIN jobs j ON j.job_id = a.job_id JOIN users u ON u.user_id = a.applicant_id "
            "WHERE j.recruiter_id = ? AND a.applied_at >= ? ORDER BY j.title, a.match_score DESC",
            (recruiter["user_id"], since),
        )
        if not rows:
            continue
        lines = [f"Hi {recruiter['full_name']},", "",
                 f"You received {len(rows)} new application(s) in the last 24 hours:", ""]
        for r in rows:
            score = f"{r['match_score']:.0f}/100" if r["match_score"] is not None else "analysis pending"
            lines.append(f"- {r['full_name']} applied for {r['title']} (match score: {score})")
        lines.append(f"\nOpen SmartHire to review them: {current_app.config['APP_URL']}")
        send(recruiter, "Daily Summary", f"SmartHire daily summary: {len(rows)} new application(s)",
             "\n".join(lines) + SIGNATURE)
        sent += 1
    logger.info("Daily summary sent to %s recruiter(s)", sent)
    return sent
