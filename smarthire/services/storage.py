"""Resume file storage inside the upload folder (never served publicly)."""

import logging
import uuid
from pathlib import Path

from flask import current_app

from ..db import query

logger = logging.getLogger(__name__)


def upload_dir() -> Path:
    path = Path(current_app.config["UPLOAD_FOLDER"])
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_resume(content: bytes, file_type: str) -> str:
    """Store bytes under a random name; the user's file name is never used as a path."""
    stored = f"{uuid.uuid4().hex}.{file_type}"
    (upload_dir() / stored).write_bytes(content)
    return stored


def resume_path(stored_filename: str) -> Path:
    return upload_dir() / Path(stored_filename).name


def delete_file(stored_filename: str) -> None:
    try:
        resume_path(stored_filename).unlink(missing_ok=True)
    except OSError as exc:  # a locked file on Windows should not break the request
        logger.warning("Could not delete %s: %s", stored_filename, exc)


def delete_resume_files_for_user(user_id: int) -> None:
    for row in query("SELECT stored_filename FROM resumes WHERE applicant_id = ?", (user_id,)):
        delete_file(row["stored_filename"])
