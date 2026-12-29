# Ask a PDF

[![tests](https://github.com/Maukthik/pdf-chatbot/actions/workflows/tests.yml/badge.svg)](https://github.com/Maukthik/pdf-chatbot/actions/workflows/tests.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Upload a PDF, ask questions, and get answers that cite the page. Click a citation to see the source text highlighted on the page itself.

**[Try it live](https://maukthik-pdf-chatbot.onrender.com)** with your own PDF or the sample handbook. If nobody has used it for a while, it takes about a minute to wake up.

![A question is typed, the answer appears with a page link, and clicking the link highlights the source on the page](docs/demo.gif)

*Recorded on the live app with the sample handbook. Waiting time is shortened.*

**On 25 test questions about a 75-page paper:** all 20 answerable ones answered correctly, 17 of them citing a correct page, and all 5 unanswerable ones declined. [Details](#results)

Built with Python, FastAPI and the Google Gemini API.

## Why the citations can be trusted

A language model can misquote a document or name the wrong page. So the app doesn't take its word for it:

1. The model must back each statement with a page number and a word-for-word quote.
2. The server looks for that quote in the PDF's own text. Line breaks, hyphenation, ligatures and curly quotes are ignored, but a changed word or number is not.
3. If the quote is real but the page number is wrong, the page number is corrected. If the quote isn't there, the model is shown the closest real text and gets one chance to fix it.
4. If it still can't be found, the citation is removed and the statement is marked "No matching text found in the PDF."

This proves that the quote is in the document. It doesn't prove that the model read it correctly, which is why the source is one click away.

## How it works

```
PDF ──> text of each page ──> passages ──> BM25 index            (on upload)

question ──> pick pages ──> LLM ──> check every quote ──> answer (on each question)
```

- **Short PDFs are sent whole.** Up to 60,000 characters (around 20 pages), the model reads everything.
- **Long PDFs are searched first.** Pages are split into overlapping passages and ranked with BM25, a keyword ranking formula. The best pages that fit the limit are sent. It needs no embedding model or vector database, so the app runs on a free 512 MB server.
- **This app saves nothing.** PDFs stay in memory and are cleared after an hour without use. The page text does go to the AI provider, and on Gemini's free tier Google may use it to improve its products.
- **Usage is capped.** There are hourly limits per visitor and a daily limit for everyone together.

| File | What it does |
| --- | --- |
| `app/main.py` | The web API and its limits |
| `app/pdf.py` | Page text, quote matching, page images with highlights |
| `app/search.py` | Chooses which pages the model reads |
| `app/answer.py` | The prompt, the model call and the citation check |
| `app/store.py` | Open documents and rate limits, in memory |
| `static/` | The web page, in plain HTML, CSS and JavaScript |

## Results

Measured on the live app with Gemini 3.5 Flash-Lite, using 25 questions about the 75-page [GPT-3 paper](https://arxiv.org/abs/2005.14165): 20 it answers and 5 it doesn't.

| | Result |
| --- | --- |
| Gives the expected answer | 20 of 20 |
| Cites a page that holds the answer | 17 of 20 |
| Says so when the paper has no answer | 5 of 5 |
| Quotes shown that are on the cited page | 21 of 21 |
| Median response time | 2.7 seconds |

In the other three, the answer was right but the model's quote wasn't word for word, so the app removed the citation and marked the statement as unsourced.

About 16 of the 75 pages were sent per question, and they included a page with the answer every time.

This is a small test on one document, and answers are checked by looking for the expected fact. After the first run, the answer key was corrected: three pages that also hold an answer were added and one that doesn't was removed. The questions are in `eval/questions.json`. Run it yourself with:

```bash
pip install -r requirements-dev.txt
python eval/run.py --url https://maukthik-pdf-chatbot.onrender.com
```

## Run it on your computer

You need Python 3.11 or newer and a free API key from [Google AI Studio](https://aistudio.google.com/apikey), or a key from any provider with an OpenAI-compatible API.

```bash
git clone https://github.com/Maukthik/pdf-chatbot.git
cd pdf-chatbot
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
```

Put your key in `.env` as `LLM_API_KEY`, then start the app and open http://localhost:8000:

```bash
uvicorn app.main:app --reload
```

To use another provider, change `LLM_BASE_URL` and `LLM_MODEL` in `.env`.

Run the tests, which need no key:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## Put it online

`render.yaml` describes the app for [Render](https://render.com)'s free plan.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Maukthik/pdf-chatbot)

Render asks for `LLM_API_KEY` during setup. On the free plan the app sleeps after 15 minutes without visitors, and the next visit takes about a minute to wake it.

## The API

Interactive docs are at `/docs` on a running app.

| Request | What it does |
| --- | --- |
| `POST /api/documents` | Upload a PDF (form field `file`). Returns its `id`. |
| `POST /api/documents/{id}/questions` | Ask `{"question": "..."}`. Returns the answer in parts, each with its page and quote. |
| `GET /api/documents/{id}/pages/{n}.png?quote=...` | An image of a page with the quote highlighted. |
| `DELETE /api/documents/{id}` | Clear a PDF now instead of waiting an hour. |

## Limits

- Scanned PDFs have no text to search, so they are refused. Reading them would need OCR.
- In a long PDF, a question that shares no words with the answer can miss it. Embeddings would help.
- Questions about a whole long document, such as "summarize this", only see the selected pages. The app says how many it read.
- Documents and limits live in one server's memory. Running several servers would need a shared store.

## License

MIT
