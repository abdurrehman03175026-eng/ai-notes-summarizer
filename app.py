"""FastAPI backend for the AI Notes Summarizer web application."""

from contextlib import asynccontextmanager
import json
from pathlib import Path
from typing import List, Optional

import uvicorn
from fastapi import Cookie, Depends, FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.auth import (
    authenticate_user,
    create_session,
    delete_session,
    get_user_by_session,
    register_user,
)
from src.database import get_connection, init_db
from src.exporter import export_to_docx, export_to_pdf, export_to_txt
from src.preprocessing import PreprocessingError, clean_extracted_text, extract_and_clean_file
from src.summarizer import summarize_document

STATIC_DIR = Path(__file__).resolve().parent / "static"
SESSION_COOKIE_NAME = "session_token"

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="AI Notes Summarizer",
    description="Document extraction, BART summarization, key information extraction, user dashboard, and export.",
    version="2.0.0",
    lifespan=lifespan,
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class SignupRequest(BaseModel):
    username: str
    email: str
    password: str


class LoginRequest(BaseModel):
    identifier: str
    password: str


class ExportRequest(BaseModel):
    title: str = "Study Notes Summary"
    summary: str
    key_terms: List[str] = []
    key_points: List[str] = []


def get_optional_user(
    session_token: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> Optional[dict]:
    return get_user_by_session(session_token)


def require_user(user: Optional[dict] = Depends(get_optional_user)) -> dict:
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required. Please log in.")
    return user


@app.get("/")
def serve_home():
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        return JSONResponse({"status": "ok", "message": "AI Notes Summarizer API running."})
    return FileResponse(str(index_path))


# -------------------- Authentication --------------------


@app.post("/api/auth/signup")
def api_signup(payload: SignupRequest, response: Response):
    try:
        user = register_user(payload.username, payload.email, payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    token = create_session(user["id"])
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
    )
    return {"user": user}


@app.post("/api/auth/login")
def api_login(payload: LoginRequest, response: Response):
    user = authenticate_user(payload.identifier, payload.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username/email or password.")
    token = create_session(user["id"])
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
    )
    return {"user": user}


@app.post("/api/auth/logout")
def api_logout(
    response: Response,
    session_token: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
):
    delete_session(session_token)
    response.delete_cookie(SESSION_COOKIE_NAME)
    return {"message": "Logged out successfully."}


@app.get("/api/auth/me")
def api_me(user: Optional[dict] = Depends(get_optional_user)):
    return {"user": user}


# -------------------- Extraction & Summarization --------------------


@app.post("/api/extract")
async def api_extract(file: UploadFile = File(...)):
    file_bytes = await file.read()
    try:
        cleaned_text, ext = extract_and_clean_file(file.filename or "", file_bytes)
    except PreprocessingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "filename": file.filename,
        "file_type": ext,
        "extracted_text": cleaned_text,
        "word_count": len(cleaned_text.split()),
        "char_count": len(cleaned_text),
    }


@app.post("/api/summarize")
async def api_summarize(
    text: Optional[str] = Form(default=None),
    title: str = Form(default="Untitled Study Notes"),
    length_option: str = Form(default="medium"),
    style_option: str = Form(default="headings"),
    save: bool = Form(default=False),
    file: Optional[UploadFile] = File(default=None),
    user: Optional[dict] = Depends(get_optional_user),
):
    if save and not user:
        raise HTTPException(
            status_code=401,
            detail="Please log in to save summaries to your private dashboard.",
        )

    source_type = "text"
    original_filename = None

    if file is not None and file.filename:
        file_bytes = await file.read()
        try:
            source_text, source_type = extract_and_clean_file(file.filename, file_bytes)
            original_filename = file.filename
            if title == "Untitled Study Notes":
                title = Path(file.filename).stem
        except PreprocessingError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    elif text is not None:
        source_text = clean_extracted_text(text)
    else:
        raise HTTPException(status_code=400, detail="Provide pasted text or upload a file.")

    if not source_text:
        raise HTTPException(status_code=400, detail="Input text cannot be empty.")

    try:
        result = summarize_document(
            source_text, length_option=length_option, style_option=style_option
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved_id = None
    if save:
        if not user:
            raise HTTPException(
                status_code=401,
                detail="Please log in to save summaries to your private dashboard.",
            )
        with get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO documents (
                    user_id, title, source_type, original_filename,
                    source_text, summary_text, key_terms, key_points,
                    length_option, style_option, word_count_original, word_count_summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user["id"],
                    title.strip() or "Untitled Study Notes",
                    source_type,
                    original_filename,
                    source_text,
                    result["summary"],
                    json.dumps(result["key_terms"]),
                    json.dumps(result["key_points"]),
                    length_option,
                    style_option,
                    result["word_count_original"],
                    result["word_count_summary"],
                ),
            )
            saved_id = cursor.lastrowid

    return {
        "title": title.strip() or "Untitled Study Notes",
        "source_type": source_type,
        "original_filename": original_filename,
        "source_text": source_text,
        "saved_document_id": saved_id,
        **result,
    }


# -------------------- Private User Dashboard --------------------


@app.get("/api/documents")
def api_list_documents(user: dict = Depends(require_user)):
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, title, source_type, original_filename, length_option,
                   style_option, word_count_original, word_count_summary, created_at
            FROM documents
            WHERE user_id = ?
            ORDER BY id DESC
            """,
            (user["id"],),
        ).fetchall()
    return {"documents": [dict(r) for r in rows]}


@app.get("/api/documents/{doc_id}")
def api_get_document(doc_id: int, user: dict = Depends(require_user)):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ? AND user_id = ?",
            (doc_id, user["id"]),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Document not found.")
    doc = dict(row)
    doc["key_terms"] = json.loads(doc["key_terms"])
    doc["key_points"] = json.loads(doc["key_points"])
    return {"document": doc}


@app.delete("/api/documents/{doc_id}")
def api_delete_document(doc_id: int, user: dict = Depends(require_user)):
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM documents WHERE id = ? AND user_id = ?",
            (doc_id, user["id"]),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Document not found.")
    return {"message": "Document deleted."}


# -------------------- Export (TXT / DOCX / PDF) --------------------


def _build_export_response(
    fmt: str, title: str, summary: str, key_terms: List[str], key_points: List[str]
) -> Response:
    fmt = fmt.lower().strip()
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in title).strip("_") or "summary"
    if fmt == "txt":
        data = export_to_txt(title, summary, key_terms, key_points)
        media = "text/plain; charset=utf-8"
    elif fmt == "docx":
        data = export_to_docx(title, summary, key_terms, key_points)
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif fmt == "pdf":
        data = export_to_pdf(title, summary, key_terms, key_points)
        media = "application/pdf"
    else:
        raise HTTPException(status_code=400, detail="Unsupported export format. Use txt, docx, or pdf.")

    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.{fmt}"'},
    )


@app.post("/api/export/{fmt}")
def api_export_inline(fmt: str, payload: ExportRequest):
    return _build_export_response(
        fmt, payload.title, payload.summary, payload.key_terms, payload.key_points
    )


@app.get("/api/documents/{doc_id}/export/{fmt}")
def api_export_saved(doc_id: int, fmt: str, user: dict = Depends(require_user)):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ? AND user_id = ?",
            (doc_id, user["id"]),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Document not found.")
    return _build_export_response(
        fmt,
        row["title"],
        row["summary_text"],
        json.loads(row["key_terms"]),
        json.loads(row["key_points"]),
    )


if __name__ == "__main__":
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=False)
