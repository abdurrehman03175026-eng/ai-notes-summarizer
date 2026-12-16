"""Export summaries and extracted key information to TXT, DOCX, and PDF."""

import io
from typing import List

from docx import Document as DocxDocument
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def export_to_txt(
    title: str, summary: str, key_terms: List[str], key_points: List[str]
) -> bytes:
    """Render summary report as UTF-8 plain text."""
    lines = [
        f"Title: {title}",
        "=" * 60,
        "",
        "SUMMARY",
        "-" * 60,
        summary,
        "",
        "KEY TERMS",
        "-" * 60,
        ", ".join(key_terms) if key_terms else "None",
        "",
        "KEY POINTS",
        "-" * 60,
    ]
    if key_points:
        lines.extend(f"- {pt}" for pt in key_points)
    else:
        lines.append("None")
    return "\n".join(lines).encode("utf-8")


def export_to_docx(
    title: str, summary: str, key_terms: List[str], key_points: List[str]
) -> bytes:
    """Render summary report as a formatted Word (.docx) document."""
    doc = DocxDocument()
    doc.add_heading(title, level=1)

    doc.add_heading("Summary", level=2)
    for line in summary.splitlines():
        clean_line = line.strip()
        if not clean_line:
            continue
        if clean_line.startswith("### "):
            doc.add_heading(clean_line[4:], level=3)
        elif clean_line.startswith("- "):
            doc.add_paragraph(clean_line[2:], style="List Bullet")
        else:
            doc.add_paragraph(clean_line)

    doc.add_heading("Key Terms", level=2)
    doc.add_paragraph(", ".join(key_terms) if key_terms else "None")

    doc.add_heading("Key Points", level=2)
    if key_points:
        for pt in key_points:
            doc.add_paragraph(pt, style="List Bullet")
    else:
        doc.add_paragraph("None")

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _escape_xml(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def export_to_pdf(
    title: str, summary: str, key_terms: List[str], key_points: List[str]
) -> bytes:
    """Render summary report as a formatted PDF document using ReportLab."""
    buf = io.BytesIO()
    pdf = SimpleDocTemplate(buf, pagesize=LETTER, title=title)
    styles = getSampleStyleSheet()
    story = [
        Paragraph(_escape_xml(title), styles["Title"]),
        Spacer(1, 12),
        Paragraph("Summary", styles["Heading2"]),
        Spacer(1, 6),
    ]

    for line in summary.splitlines():
        clean_line = line.strip()
        if not clean_line:
            story.append(Spacer(1, 4))
        elif clean_line.startswith("### "):
            story.append(Paragraph(_escape_xml(clean_line[4:]), styles["Heading3"]))
        else:
            story.append(Paragraph(_escape_xml(clean_line), styles["BodyText"]))

    story.append(Spacer(1, 12))
    story.append(Paragraph("Key Terms", styles["Heading2"]))
    story.append(
        Paragraph(
            _escape_xml(", ".join(key_terms) if key_terms else "None"),
            styles["BodyText"],
        )
    )

    story.append(Spacer(1, 12))
    story.append(Paragraph("Key Points", styles["Heading2"]))
    if key_points:
        for pt in key_points:
            story.append(Paragraph(f"&bull; {_escape_xml(pt)}", styles["BodyText"]))
    else:
        story.append(Paragraph("None", styles["BodyText"]))

    pdf.build(story)
    return buf.getvalue()
