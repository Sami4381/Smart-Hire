"""FR-13: ranked applicant list as CSV (csv module) or PDF (ReportLab)."""

import csv
import io
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..db import json_list

HEADERS = ["Rank", "Candidate", "Email", "Score", "Status", "Experience (yrs)",
           "Matched skills", "Missing skills", "AI justification", "Applied"]


def _rows(applications) -> list[list[str]]:
    rows = []
    for rank, a in enumerate(applications, start=1):
        rows.append([
            str(rank),
            a["parsed_name"] or a["full_name"],
            a["email"],
            f"{a['match_score']:.0f}" if a["match_score"] is not None else "-",
            a["status"],
            f"{a['experience_years']:.1f}" if a["experience_years"] is not None else "-",
            ", ".join(json_list(a["matched_skills"])),
            ", ".join(json_list(a["missing_skills"])),
            a["score_justification"] or "Analysis pending",
            (a["applied_at"] or "")[:10],
        ])
    return rows


def ranked_csv(job, applications) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([f"SmartHire ranked applicants - {job['title']}"])
    writer.writerow(["Generated", datetime.now().strftime("%Y-%m-%d %H:%M")])
    writer.writerow([])
    writer.writerow(HEADERS)
    writer.writerows(_rows(applications))
    return buffer.getvalue().encode("utf-8-sig")  # BOM so Excel reads names correctly


def ranked_pdf(job, applications) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title=f"SmartHire - {job['title']}")
    styles = getSampleStyleSheet()
    cell = ParagraphStyle("cell", parent=styles["Normal"], fontSize=7.5, leading=9.5)
    head = ParagraphStyle("head", parent=cell, textColor=colors.white, fontName="Helvetica-Bold")
    story = [
        Paragraph(f"SmartHire - Ranked applicants: {escape(job['title'])}", styles["Title"]),
        Paragraph(f"Generated {datetime.now():%d %b %Y %H:%M} | {len(applications)} applicant(s) | "
                  "AI scores are recommendations; the recruiter makes the final decision.", styles["Normal"]),
        Spacer(1, 8),
    ]
    if applications:
        columns = [0, 1, 3, 4, 5, 6, 7, 8]  # drop email and date to give the justification room
        data = [[Paragraph(HEADERS[i], head) for i in columns]]
        for row in _rows(applications):
            data.append([Paragraph(escape(row[i]), cell) for i in columns])
        widths = [10 * mm, 34 * mm, 13 * mm, 20 * mm, 18 * mm, 42 * mm, 42 * mm, 94 * mm]
        table = Table(data, colWidths=widths, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0d6efd")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")]),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(table)
    else:
        story.append(Paragraph("No applications yet.", styles["Normal"]))
    doc.build(story)
    return buffer.getvalue()
