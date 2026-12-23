"""Lightweight PDF/text resume parser for automated admin portal publishing."""

from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from typing import Any

SECTION_HEADERS = {
    "PROFESSIONAL SUMMARY": "summary",
    "SUMMARY": "summary",
    "EXPERIENCE": "experience",
    "WORK EXPERIENCE": "experience",
    "EARLIER EXPERIENCE": "earlier_experience",
    "PROJECTS": "projects",
    "TECHNICAL SKILLS": "skills",
    "SKILLS": "skills",
    "CERTIFICATIONS": "certifications",
    "EDUCATION": "education",
}


def extract_text_from_pdf(contents: bytes) -> str:
    """Extract readable text from PDF bytes (optional pypdf dependency).

    pypdf@7.4.2 currently has an unpatched HIGH advisory
    (SNYK-PYTHON-PYPDF-24636147), so it is kept optional until patched.
    """
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""

    reader = PdfReader(io.BytesIO(contents))
    pages: list[str] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        if text.strip():
            pages.append(text)
    return "\n".join(pages).strip()


def parse_resume_text(raw_text: str, filename: str = "resume.pdf") -> dict[str, Any]:
    """Split extracted resume text into clean structured sections."""
    lines = [ln.rstrip() for ln in raw_text.splitlines()]
    non_empty = [ln.strip() for ln in lines if ln.strip()]

    headline = ""
    if len(non_empty) >= 2:
        # Typical layout: line 0 = Name, line 1 = Headline
        candidate = non_empty[1]
        if len(candidate) <= 140 and "@" not in candidate and not candidate.startswith("+"):
            headline = candidate

    sections: dict[str, list[str]] = {
        "summary": [],
        "experience": [],
        "earlier_experience": [],
        "projects": [],
        "skills": [],
        "certifications": [],
        "education": [],
    }
    current: str | None = None

    for ln in non_empty:
        upper = re.sub(r"\s+", " ", ln).strip().upper()
        if upper in SECTION_HEADERS:
            current = SECTION_HEADERS[upper]
            continue
        if current:
            sections[current].append(ln)

    summary_text = " ".join(sections["summary"]).strip()
    skills_rows = []
    for ln in sections["skills"]:
        parts = re.split(r"\s{2,}|\t", ln, maxsplit=1)
        if len(parts) == 2:
            skills_rows.append({"category": parts[0].strip(), "items": parts[1].strip()})
        else:
            skills_rows.append({"category": "", "items": ln})

    return {
        "source_filename": filename,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "headline": headline,
        "summary": summary_text,
        "experience_lines": sections["experience"],
        "earlier_experience_lines": sections["earlier_experience"],
        "projects_lines": sections["projects"],
        "skills": skills_rows,
        "certifications_lines": sections["certifications"],
        "education_lines": sections["education"],
    }
