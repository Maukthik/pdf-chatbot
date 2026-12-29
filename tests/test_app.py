"""Runs offline: the model call is replaced, everything else is real."""
import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from reportlab.pdfgen import canvas

from app import answer, main
from app.pdf import PdfError, contains_quote, extract_pages, render_page
from app.search import PageIndex
from app.store import Document, DocumentStore, RateLimit

SAMPLE = main.SAMPLE.read_bytes()


def make_pdf(*pages, rotate=0):
    out = io.BytesIO()
    pdf = canvas.Canvas(out)
    for text in pages:
        pdf.setPageRotation(rotate)
        pdf.drawString(72, 300, text)
        pdf.showPage()
    pdf.save()
    return out.getvalue()


def reply(*parts, found=True):
    return json.dumps({"found": found, "parts": [
        {"text": text, "citations": [{"page": p, "quote": q} for p, q in cites]} for text, cites in parts]})


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "settings", main.settings.__class__(api_key="test"))
    for name in ("upload_limit", "question_limit", "daily_limit"):
        monkeypatch.setattr(main, name, RateLimit(100, 3600))
    return TestClient(main.app)


@pytest.fixture
def model(monkeypatch):
    """Queue replies for the model and record what it was sent."""
    class Fake:
        replies, calls = [], []
    fake = Fake()
    fake.replies, fake.calls = [], []

    def complete(messages):
        fake.calls.append(messages)
        return fake.replies.pop(0)
    monkeypatch.setattr(answer, "complete", complete)
    return fake


def open_sample(client):
    return client.post("/api/sample").json()["id"]


# --- quotes ---------------------------------------------------------------

@pytest.mark.parametrize("page, quote, expected", [
    ("Carried days expire\non 30 June.", "carried days expire on 30 June", True),
    ("The infor-\nmation is \u201cprivate\u201d", 'the information is "private"', True),
    ("e\ufb03cient \ufb01ltering", "efficient filtering", True),
    ("The rate is 1.5 times", "The rate is 15 times", False),
    ("Carried days expire on 30 June.", "Carried days expire on 30 July", False),
    ("A short page", "page", False),
])
def test_quote_matching(page, quote, expected):
    assert contains_quote(page, quote) is expected


def yellow_pixels(png):
    image = Image.open(io.BytesIO(png)).convert("RGB")
    return [(i % image.width, i // image.width) for i, (r, g, b) in enumerate(image.get_flattened_data())
            if r > 240 and g > 200 and b < 120], image.size


def test_highlight_is_drawn_on_the_quote():
    pixels, (_, height) = yellow_pixels(render_page(SAMPLE, 3, "Carried days expire on 30 June")[0])
    assert pixels
    ys = [y for _, y in pixels]
    assert max(ys) - min(ys) < height * 0.05  # one line, not the whole page
    assert not yellow_pixels(render_page(SAMPLE, 3, "words that are not there")[0])[0]


def test_highlight_follows_page_rotation():
    data = make_pdf("Carried days expire on 30 June", rotate=90)
    pixels, _ = yellow_pixels(render_page(data, 1, "Carried days expire on 30 June")[0])
    xs, ys = [x for x, _ in pixels], [y for _, y in pixels]
    assert max(ys) - min(ys) > max(xs) - min(xs)  # the line runs down the page


# --- choosing pages -------------------------------------------------------

def test_short_document_is_sent_whole():
    assert PageIndex(["one", "", "three"]).select("anything", 1000) == [1, 3]


def test_long_document_sends_best_pages_within_budget():
    pages = extract_pages(SAMPLE, 300)
    index = PageIndex(pages)
    assert index.rank_pages("When do carried leave days expire?")[0] == 3
    chosen = index.select("When do carried leave days expire?", 2500)
    assert 3 in chosen and chosen == sorted(chosen) and len(chosen) < len(pages)
    assert sum(len(pages[n - 1]) for n in chosen) <= 2500


# --- checking the model ---------------------------------------------------

def test_answer_cites_page(client, model):
    model.replies = [reply(("They expire on 30 June.", [(3, "Carried days expire on 30 June")]))]
    result = client.post(f"/api/documents/{open_sample(client)}/questions", json={"question": "When?"}).json()
    assert result["found"] and result["parts"][0]["citations"][0]["page"] == 3


def test_wrong_page_number_is_corrected(client, model):
    model.replies = [reply(("They expire.", [(9, "Carried days expire on 30 June")]))]
    result = client.post(f"/api/documents/{open_sample(client)}/questions", json={"question": "When?"}).json()
    assert result["parts"][0]["citations"][0]["page"] == 3


def test_invented_quote_is_retried_then_removed(client, model):
    bad = reply(("They never expire.", [(3, "Carried days never expire at all")]))
    model.replies = [bad, bad]
    result = client.post(f"/api/documents/{open_sample(client)}/questions", json={"question": "When?"}).json()
    assert len(model.calls) == 2
    assert 'The closest text there is: "Carried days expire on 30 June.' in model.calls[1][-1]["content"]
    assert result["parts"][0]["citations"] == []


def test_unreadable_reply_is_retried(client, model):
    model.replies = ["Sorry, here you go", "```json\n" + reply(("Ok.", [(3, "Carried days expire on 30 June")])) + "\n```"]
    assert client.post(f"/api/documents/{open_sample(client)}/questions", json={"question": "When?"}).json()["found"]


def test_two_unreadable_replies_is_an_error(client, model):
    model.replies = ["no", "still no"]
    assert client.post(f"/api/documents/{open_sample(client)}/questions", json={"question": "When?"}).status_code == 502


def test_not_found(client, model):
    model.replies = [reply(found=False)]
    result = client.post(f"/api/documents/{open_sample(client)}/questions", json={"question": "Moon?"}).json()
    assert result == {"found": False, "parts": [], "pages_read": 10, "pages_total": 10}


def test_follow_up_sends_history(client, model):
    model.replies = [reply(found=False)]
    client.post(f"/api/documents/{open_sample(client)}/questions", json={
        "question": "And after that?", "history": [{"question": "Sick pay?", "answer": "Full for 8 weeks."}]})
    assert "Full for 8 weeks." in model.calls[0][1]["content"]


@pytest.fixture
def provider(monkeypatch):
    """A stand-in AI provider behind the real client. Returns (responses to give, requests seen)."""
    import httpx2 as http
    import openai
    responses, requests = [], []

    def handler(request):
        requests.append(json.loads(request.content))
        status, body = responses.pop(0)
        return http.Response(status, json=body)
    monkeypatch.setattr(answer, "_client", openai.OpenAI(
        base_url="http://test", api_key="x", max_retries=0,
        http_client=http.Client(transport=http.MockTransport(handler))))
    return responses, requests


def test_bad_key_is_explained_and_not_retried(provider):
    responses, requests = provider
    responses.append((400, {"error": {"message": "API key not valid. Please pass a valid API key."}}))
    with pytest.raises(answer.AnswerError, match="key isn't working"):
        answer.complete([{"role": "user", "content": "hi"}])
    assert len(requests) == 1 and requests[0]["reasoning_effort"] == "low"


def test_fallback_model_is_used_when_the_first_is_busy(provider):
    responses, requests = provider
    ok = {"id": "1", "object": "chat.completion", "created": 0, "model": "m", "choices": [
        {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "hello"}}]}
    responses += [(503, {"error": {"message": "overloaded"}}), (200, ok)]
    assert answer.complete([{"role": "user", "content": "hi"}]) == "hello"
    assert [r["model"] for r in requests] == ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]


def test_rate_limit_is_explained(provider):
    provider[0].extend([(429, {"error": {"message": "quota"}})] * 2)
    with pytest.raises(answer.AnswerError, match="usage limit"):
        answer.complete([{"role": "user", "content": "hi"}])


# --- uploads and limits ---------------------------------------------------

def upload(client, data):
    return client.post("/api/documents", files={"file": ("a.pdf", data, "application/pdf")})


def test_upload_and_delete(client):
    text = "This page has more than enough readable words to be accepted."
    opened = upload(client, make_pdf(text, "")).json()
    assert opened["pages"] == 2 and opened["pages_without_text"] == [2]
    assert client.get(f"/api/documents/{opened['id']}/pages/1.png").headers["content-type"] == "image/png"
    assert client.get(f"/api/documents/{opened['id']}/pages/3.png").status_code == 404
    client.delete(f"/api/documents/{opened['id']}")
    assert client.get(f"/api/documents/{opened['id']}/pages/1.png").status_code == 404


@pytest.mark.parametrize("data, message", [
    (b"hello", "isn't a PDF"), (b"%PDF-1.7 broken", "damaged"), (make_pdf(""), "scan")])
def test_bad_uploads(client, data, message):
    response = upload(client, data)
    assert response.status_code == 422 and message in response.json()["detail"]


def test_page_limit():
    with pytest.raises(PdfError, match="limit is 2"):
        extract_pages(make_pdf("a", "b", "c"), 2)


def test_oversized_upload_is_refused(client):
    assert upload(client, b"%PDF-" + b"0" * (11 * 1024 * 1024)).status_code == 413


def test_question_limit(client, model, monkeypatch):
    monkeypatch.setattr(main, "daily_limit", RateLimit(1, 86400))
    model.replies = [reply(found=False)] * 2
    url = f"/api/documents/{open_sample(client)}/questions"
    assert client.post(url, json={"question": "a"}).status_code == 200
    assert client.post(url, json={"question": "a"}).status_code == 429


def test_store_evicts_old_and_large():
    def doc(size=10):
        return Document("a", b"0" * size, ["a"], PageIndex(["a"]))
    store = DocumentStore(max_bytes=100, max_documents=2)
    first, second, third = store.add(doc()), store.add(doc()), store.add(doc())
    assert store.get(first) is None and store.get(third)
    store.add(doc(95))
    assert store.get(second) is None and store.get(third) is None
    expired = DocumentStore(ttl_seconds=-1)
    assert expired.get(expired.add(doc())) is None
