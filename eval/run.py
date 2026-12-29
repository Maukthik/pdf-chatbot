"""Measure the chatbot on 25 questions about a real 75-page paper.

    python eval/run.py                              page selection only, no AI key needed
    python eval/run.py --url https://your-app       full answers from a running app

The paper is downloaded on first use. Answerable questions list the pages that hold
the answer; the other five can't be answered from the paper and should be declined.
"""
import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))
from app.config import settings  # noqa: E402
from app.pdf import contains_quote, extract_pages  # noqa: E402
from app.search import PageIndex  # noqa: E402

HERE = Path(__file__).parent
DATA = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))


def paper() -> bytes:
    path = HERE / "paper.pdf"
    if not path.exists():
        print("Downloading the paper...")
        response = httpx.get(DATA["source"], follow_redirects=True, timeout=120)
        response.raise_for_status()
        path.write_bytes(response.content)
    return path.read_bytes()


def check_questions(pages):
    """Fail loudly if a listed page doesn't actually hold the answer."""
    for item in DATA["answerable"]:
        if not all(re.search(item["evidence"], pages[n - 1]) for n in item["pages"]):
            sys.exit(f"Bad question, evidence isn't on pages {item['pages']}: {item['q']}")


def selection(pages):
    index = PageIndex(pages)
    top1 = top5 = read = 0
    counts = []
    for item in DATA["answerable"]:
        ranked, shown = index.rank_pages(item["q"]), index.select(item["q"], settings.context_chars)
        gold = set(item["pages"])
        top1 += bool(gold & set(ranked[:1]))
        top5 += bool(gold & set(ranked[:5]))
        read += bool(gold & set(shown))
        counts.append(len(shown))
        if not gold & set(shown):
            print(f"  missed: {item['q']} (answer on {item['pages']}, ranked "
                  f"{[ranked.index(g) + 1 if g in ranked else None for g in item['pages']]})")
    n = len(DATA["answerable"])
    print(f"Page with the answer is ranked first:       {top1}/{n}")
    print(f"Page with the answer is in the top five:    {top5}/{n}")
    print(f"Page with the answer is sent to the model:  {read}/{n}  (about {statistics.mean(counts):.0f} of {len(pages)} pages sent)")


def full(url, data, pages, pause):
    correct = cited = declined = citations = genuine = unsourced = 0
    times, log = [], []
    with httpx.Client(base_url=url, timeout=200) as http:
        response = http.post("/api/documents", files={"file": ("paper.pdf", data, "application/pdf")})
        response.raise_for_status()
        ask_url = f"/api/documents/{response.json()['id']}/questions"
        questions = [*DATA["answerable"], *({"q": q} for q in DATA["unanswerable"])]
        for item in questions:
            time.sleep(pause)  # free AI tiers allow only a few requests a minute
            started = time.time()
            response = http.post(ask_url, json={"question": item["q"]})
            if response.status_code != 200:
                sys.exit(f"The app returned {response.status_code}: {response.text}")
            times.append(time.time() - started)
            result = response.json()
            text = " ".join(p["text"] for p in result["parts"])
            found = [c for p in result["parts"] for c in p["citations"]]
            citations += len(found)
            genuine += sum(contains_quote(pages[c["page"] - 1], c["quote"]) for c in found)
            unsourced += sum(not p["citations"] for p in result["parts"])
            if "pages" in item:
                right = bool(result["found"] and re.search(item["answer"], text, re.I))
                on_page = bool({c["page"] for c in found} & set(item["pages"]))
                correct += right
                cited += on_page
                verdict = f"answer {'ok' if right else 'WRONG'}, page {'ok' if on_page else 'WRONG'}"
            else:
                declined += not result["found"]
                verdict = "declined" if not result["found"] else "SHOULD HAVE DECLINED"
            print(f"  {verdict}: {item['q']}")
            log.append({"question": item["q"], "verdict": verdict, "seconds": round(times[-1], 1), **result})
    n = len(DATA["answerable"])
    print(f"Answer matches the expected fact:      {correct}/{n}")
    print(f"Cites a page that holds the answer:    {cited}/{n}")
    print(f"Declines when the paper has no answer: {declined}/{len(DATA['unanswerable'])}")
    print(f"Shown quotes that are on their page:   {genuine}/{citations}")
    print(f"Statements shown without a source:     {unsourced}")
    print(f"Median response time:                  {statistics.median(times):.1f} s")
    (HERE / "last_run.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", help="address of a running app")
    parser.add_argument("--pause", type=float, default=7, help="seconds between questions")
    args = parser.parse_args()
    content = paper()
    page_texts = extract_pages(content, 300)
    check_questions(page_texts)
    print(DATA["title"])
    selection(page_texts)
    if args.url:
        full(args.url, content, page_texts, args.pause)
