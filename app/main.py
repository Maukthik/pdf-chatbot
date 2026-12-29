import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import answer as answering
from .config import settings
from .pdf import PdfError, extract_pages, render_page
from .search import PageIndex
from .store import Document, DocumentStore, RateLimit

logging.basicConfig(level=logging.INFO)
STATIC = Path(__file__).parent.parent / "static"
SAMPLE = STATIC / "sample-handbook.pdf"

app = FastAPI(title="PDF chatbot", description="Ask questions about a PDF. Answers cite the page.")
documents = DocumentStore()
upload_limit = RateLimit(settings.uploads_per_visitor_hour, 3600)
question_limit = RateLimit(settings.questions_per_visitor_hour, 3600)
daily_limit = RateLimit(settings.questions_per_day, 86400)


class Turn(BaseModel):
    question: str = Field(max_length=1000)
    answer: str = Field(max_length=8000)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default=[], max_length=20)


@app.middleware("http")
async def refuse_large_uploads(request: Request, call_next):
    """Check the declared size before reading the body, so a huge upload costs nothing."""
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdigit():
            return JSONResponse({"detail": "The upload's size is missing."}, status_code=411)
        if int(size) > settings.max_upload_mb * 1024 * 1024 + 10_000:
            return JSONResponse({"detail": f"That file is over the {settings.max_upload_mb} MB limit."},
                                status_code=413)
    return await call_next(request)


def visitor(request: Request) -> str:
    # Behind the host's proxy this comes from X-Forwarded-For, which a visitor can
    # fake. The daily limit covers everyone together, so it is the real spending cap.
    return request.client.host if request.client else "unknown"


def find(document_id: str) -> Document:
    document = documents.get(document_id)
    if not document:
        raise HTTPException(404, "This PDF is no longer open. PDFs are cleared after an hour. Upload it again.")
    return document


def open_document(name: str, data: bytes) -> dict:
    try:
        pages = extract_pages(data, settings.max_pages)
    except PdfError as e:
        raise HTTPException(422, str(e))
    document_id = documents.add(Document(name, data, pages, PageIndex(pages)))
    return {"id": document_id, "name": name, "pages": len(pages),
            "pages_without_text": [n for n, text in enumerate(pages, 1) if not text]}


# These are plain `def` functions on purpose: FastAPI runs them in a thread pool,
# so parsing a PDF or waiting for the model doesn't block other visitors.
@app.post("/api/documents", status_code=201)
def upload(file: UploadFile, request: Request):
    if not upload_limit.allow(visitor(request)):
        raise HTTPException(429, "Too many uploads. Try again in an hour.")
    return open_document((file.filename or "document.pdf")[:200], file.file.read())


@app.post("/api/sample", status_code=201)
def open_sample(request: Request):
    if not upload_limit.allow(visitor(request)):
        raise HTTPException(429, "Too many uploads. Try again in an hour.")
    return open_document("Sample: Larkfield Tools staff handbook", SAMPLE.read_bytes())


@app.delete("/api/documents/{document_id}", status_code=204)
def close(document_id: str):
    documents.remove(document_id)


@app.post("/api/documents/{document_id}/questions")
def ask(document_id: str, body: Question, request: Request, response: Response):
    document = find(document_id)
    question = body.question.strip()
    if not question:
        raise HTTPException(422, "Type a question first.")
    if not settings.api_key:
        raise HTTPException(503, "The app has no AI key yet. The owner needs to set LLM_API_KEY.")
    if not question_limit.allow(visitor(request)):
        raise HTTPException(429, "You've reached the hourly question limit. Try again later.")
    if not daily_limit.allow("everyone"):
        raise HTTPException(429, "This demo has reached its question limit for today. Try again tomorrow.")

    history = [t.model_dump() for t in body.history[-3:]]
    # A follow-up like "and for part-timers?" only makes sense with the question before it.
    query = " ".join([*(t["question"] for t in history[-1:]), question])
    shown = document.index.select(query, settings.context_chars)
    try:
        result = answering.answer(question, document.pages, shown, history)
    except answering.AnswerError as e:
        raise HTTPException(502, str(e), {"X-AI-Attempts": answering.attempts()})
    response.headers["X-AI-Attempts"] = answering.attempts()
    return {**result, "pages_read": len(shown), "pages_total": len(document.pages)}


@app.get("/api/documents/{document_id}/pages/{number}.png")
def page_image(document_id: str, number: int, quote: str = ""):
    document = find(document_id)
    if not 1 <= number <= len(document.pages):
        raise HTTPException(404, "That page doesn't exist.")
    image, highlight_top = render_page(document.data, number, quote[:1000])
    headers = {"Cache-Control": "private, max-age=3600"}
    if highlight_top is not None:
        headers["X-Highlight-Top"] = f"{highlight_top:.4f}"  # lets the page scroll to it
    return Response(image, media_type="image/png", headers=headers)


@app.get("/healthz")
def health():
    return {"ok": True, "ai_key_set": bool(settings.api_key), "model": settings.model,
            "version": os.getenv("RENDER_GIT_COMMIT", "")[:7]}


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
