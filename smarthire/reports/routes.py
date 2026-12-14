"""FR-13 export of the ranked applicant list."""

import re

from flask import Blueprint, Response

from ..applications.routes import APPLICATION_SQL
from ..db import query
from ..jobs.routes import get_owned_job
from ..security import recruiter_required
from ..services import reports

bp = Blueprint("reports", __name__)


def _ranked(job_id: int):
    return query(APPLICATION_SQL + " WHERE a.job_id = ? ORDER BY a.match_score IS NULL, a.match_score DESC, "
                 "a.applied_at", (job_id,))


def _filename(job, ext: str) -> str:
    return "smarthire_" + re.sub(r"[^A-Za-z0-9]+", "_", job["title"]).strip("_")[:60] + f".{ext}"


@bp.route("/jobs/<int:job_id>/export.csv")
@recruiter_required
def export_csv(job_id: int):
    job = get_owned_job(job_id)
    return Response(reports.ranked_csv(job, _ranked(job_id)), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{_filename(job, "csv")}"'})


@bp.route("/jobs/<int:job_id>/export.pdf")
@recruiter_required
def export_pdf(job_id: int):
    job = get_owned_job(job_id)
    return Response(reports.ranked_pdf(job, _ranked(job_id)), mimetype="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{_filename(job, "pdf")}"'})
