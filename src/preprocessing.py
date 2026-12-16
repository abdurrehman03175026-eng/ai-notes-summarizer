"""Document extraction and text preprocessing for PDF, DOCX, and TXT files."""

import io
import re
from pathlib import Path
from typing import Tuple

from docx import Document as DocxDocument
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".docx"}
MAX_FILE_SIZE_BYTES = 15 * 1024 * 1024  # 15 MB


class PreprocessingError(ValueError):
    """Raised when an uploaded file or text input cannot be processed."""


def clean_extracted_text(raw_text: str) -> str:
    """Normalize line endings, handle page breaks, and collapse repeated whitespace."""
    if not raw_text:
        return ""

    # Normalize line endings and convert form-feed page breaks to paragraph breaks
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\f", "\n\n")

    # Remove common standalone page number artifacts (e.g., "Page 3" or "- 3 -")
    text = re.sub(r"(?im)^\s*(?:page\s+\d+(?:\s+of\s+\d+)?|-\s*\d+\s*-)\s*$", "", text)

    # Collapse horizontal whitespace (spaces/tabs) on each line
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]

    # Collapse 3+ consecutive newlines into 2 newlines
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned


def extract_text_from_txt(file_bytes: bytes) -> str:
    """Decode TXT bytes using UTF-8 with Latin-1 fallback, rejecting binary payloads."""
    if not file_bytes:
        raise PreprocessingError("The uploaded TXT file is empty.")
    if b"\x00" in file_bytes:
        raise PreprocessingError("The uploaded TXT file appears to be binary or corrupted.")
    try:
        raw = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raw = file_bytes.decode("latin-1", errors="replace")
    cleaned = clean_extracted_text(raw)
    if not cleaned:
        raise PreprocessingError("The uploaded TXT file contains no readable text.")
    return cleaned


def extract_text_from_pdf(file_bytes: bytes) -> str:
    """Extract and clean text from PDF bytes using pypdf."""
    if not file_bytes:
        raise PreprocessingError("The uploaded PDF file is empty.")
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        if reader.is_encrypted:
            raise PreprocessingError(
                "This PDF is password-protected and cannot be extracted."
            )
        pages = []
        for page in reader.pages:
            page_text = page.extract_text() or ""
            if page_text.strip():
                pages.append(page_text)
    except PreprocessingError:
        raise
    except Exception as exc:
        raise PreprocessingError(f"Could not parse PDF file: {exc}") from exc

    cleaned = clean_extracted_text("\n\n".join(pages))
    if not cleaned:
        raise PreprocessingError(
            "No extractable text found in the PDF (it may be empty or scanned as images)."
        )
    return cleaned


def extract_text_from_docx(file_bytes: bytes) -> str:
    """Extract and clean text from DOCX bytes using python-docx."""
    if not file_bytes:
        raise PreprocessingError("The uploaded DOCX file is empty.")
    try:
        doc = DocxDocument(io.BytesIO(file_bytes))
        parts = [p.text for p in doc.paragraphs if p.text and p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(
                    cell.text.strip() for cell in row.cells if cell.text.strip()
                )
                if row_text:
                    parts.append(row_text)
    except Exception as exc:
        raise PreprocessingError(f"Could not parse DOCX file: {exc}") from exc

    cleaned = clean_extracted_text("\n\n".join(parts))
    if not cleaned:
        raise PreprocessingError("The uploaded DOCX file contains no readable text.")
    return cleaned


def extract_and_clean_file(filename: str, file_bytes: bytes) -> Tuple[str, str]:
    """Validate extension/size, extract text, and return (cleaned_text, file_ext)."""
    if not filename:
        raise PreprocessingError("Missing filename.")
    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise PreprocessingError("File exceeds the 15 MB size limit.")

    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise PreprocessingError(
            f"Unsupported file format '{ext or 'unknown'}'. Please upload PDF, DOCX, or TXT."
        )

    if ext == ".txt":
        return extract_text_from_txt(file_bytes), "txt"
    if ext == ".pdf":
        return extract_text_from_pdf(file_bytes), "pdf"
    return extract_text_from_docx(file_bytes), "docx"
