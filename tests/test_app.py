"""Automated test suite for AI Notes Summarizer (Auth, Preprocessing, Summarization, Export)."""

import io
import os
from pathlib import Path

import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app import app
from src.database import init_db
from src.preprocessing import (
    PreprocessingError,
    clean_extracted_text,
    extract_and_clean_file,
)
from src.summarizer import summarize_document


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Provide an isolated TestClient backed by a temporary SQLite database."""
    db_file = tmp_path / "test_app.db"
    monkeypatch.setenv("APP_DB_PATH", str(db_file))
    init_db()
    with TestClient(app) as c:
        yield c


def _make_sample_pdf(text: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, text)
    c.showPage()
    c.save()
    return buf.getvalue()


def _make_sample_docx(text: str) -> bytes:
    doc = DocxDocument()
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# -------------------- Part 4: Preprocessing Tests --------------------


def test_clean_whitespace_and_page_breaks():
    raw = "Line   one\t\there.\fPage 2\n\n\n\nLine   two."
    cleaned = clean_extracted_text(raw)
    assert cleaned == "Line one here.\n\nLine two."


def test_extract_txt_pdf_docx():
    txt_out, txt_ext = extract_and_clean_file("notes.txt", b"Hello   world\n\nLecture 1")
    assert txt_ext == "txt"
    assert "Hello world" in txt_out

    pdf_bytes = _make_sample_pdf("Neural networks learn representations from data.")
    pdf_out, pdf_ext = extract_and_clean_file("lecture.pdf", pdf_bytes)
    assert pdf_ext == "pdf"
    assert "Neural networks" in pdf_out

    docx_bytes = _make_sample_docx("Gradient descent optimizes the loss function.")
    docx_out, docx_ext = extract_and_clean_file("notes.docx", docx_bytes)
    assert docx_ext == "docx"
    assert "Gradient descent" in docx_out


def test_reject_empty_unsupported_and_malformed_files():
    with pytest.raises(PreprocessingError, match="empty"):
        extract_and_clean_file("empty.txt", b"")

    with pytest.raises(PreprocessingError, match="no readable text"):
        extract_and_clean_file("whitespace.txt", b"   \n  ")

    with pytest.raises(PreprocessingError, match="binary"):
        extract_and_clean_file("fake.txt", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

    with pytest.raises(PreprocessingError, match="Unsupported"):
        extract_and_clean_file("image.png", b"\x89PNG\r\n")

    with pytest.raises(PreprocessingError, match="Could not parse PDF"):
        extract_and_clean_file("broken.pdf", b"not-a-real-pdf")

    with pytest.raises(PreprocessingError, match="Could not parse DOCX"):
        extract_and_clean_file("broken.docx", b"not-a-real-docx")


# -------------------- Part 3: Auth & User Isolation Tests --------------------


def test_signup_login_logout_and_user_isolation(client):
    # Unauthenticated save=true must fail immediately with 401
    r_unauth = client.post(
        "/api/summarize",
        data={"text": "Some notes to summarize.", "save": "true"},
    )
    assert r_unauth.status_code == 401

    # User A signs up
    r_a = client.post(
        "/api/auth/signup",
        json={"username": "alice", "email": "alice@example.com", "password": "secret123"},
    )
    assert r_a.status_code == 200

    # Duplicate email rejected
    r_dup = client.post(
        "/api/auth/signup",
        json={"username": "alice2", "email": "alice@example.com", "password": "secret123"},
    )
    assert r_dup.status_code == 400

    # User A saves a document
    r_save = client.post(
        "/api/summarize",
        data={
            "text": "Alice lecture notes about supervised learning and decision trees.",
            "title": "Alice Private Notes",
            "length_option": "short",
            "style_option": "headings",
            "save": "true",
        },
    )
    assert r_save.status_code == 200
    doc_id = r_save.json()["saved_document_id"]
    assert doc_id is not None

    # Logout User A
    client.post("/api/auth/logout")
    assert client.get("/api/documents").status_code == 401

    # User B signs up
    r_b = client.post(
        "/api/auth/signup",
        json={"username": "bob", "email": "bob@example.com", "password": "password123"},
    )
    assert r_b.status_code == 200

    # User B must NOT see, open, export, or delete User A's document
    assert client.get("/api/documents").json()["documents"] == []
    assert client.get(f"/api/documents/{doc_id}").status_code == 404
    assert client.get(f"/api/documents/{doc_id}/export/pdf").status_code == 404
    assert client.delete(f"/api/documents/{doc_id}").status_code == 404


# -------------------- Part 5 & 6: Summarization & Export Tests --------------------


def test_summarization_short_and_long_chunking():
    # Tiny 1-word input must NOT be elaborated/hallucinated even with headings style
    tiny_res = summarize_document("i", length_option="medium", style_option="headings")
    assert tiny_res["summary"] == "i"
    assert tiny_res["word_count_summary"] == 1

    short_text = (
        "Professor: Today we covered backpropagation and gradient descent. "
        "Students: Will this be on Friday's quiz? "
        "Professor: Yes, focus on the chain rule and learning rate tuning."
    )
    res_short = summarize_document(short_text, length_option="short", style_option="bullets")
    assert res_short["chunks_processed"] == 1
    assert res_short["summary"].startswith("- ")
    assert len(res_short["key_terms"]) > 0
    assert len(res_short["key_points"]) > 0

    # Long input (> 500 tokens) triggers multi-chunk summarization
    long_text = (
        "Machine learning models learn patterns from training data. "
        "Overfitting occurs when a model memorizes noise instead of generalizable features. "
        "Regularization techniques such as dropout, weight decay, and early stopping reduce overfitting. "
    ) * 45
    res_long = summarize_document(long_text, length_option="medium", style_option="headings")
    assert res_long["chunks_processed"] >= 2
    assert "### Overview" in res_long["summary"]


def test_export_endpoints(client):
    payload = {
        "title": "Test Study Notes",
        "summary": "### Overview\nBackpropagation computes gradients via the chain rule.",
        "key_terms": ["backpropagation", "gradients", "chain rule"],
        "key_points": ["Backpropagation computes gradients efficiently."],
    }
    for fmt, expected_prefix in [("txt", b"Title: Test Study Notes"), ("docx", b"PK"), ("pdf", b"%PDF")]:
        res = client.post(f"/api/export/{fmt}", json=payload)
        assert res.status_code == 200
        assert res.content.startswith(expected_prefix)
