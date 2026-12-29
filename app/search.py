"""Choose which pages the model reads.

Short documents are sent whole. For longer ones, pages are split into passages,
ranked against the question with BM25, and the best passages' pages are sent.
"""
import math
import re
from collections import Counter

PASSAGE_WORDS = 180
PASSAGE_STEP = 120  # passages overlap, so a sentence is never only seen cut in half
K1, B = 1.5, 0.75
_STOP = set("""a an and any are as at be been by can could did do does for from had has have how i if in
into is it its may me my of on or our shall should so than that the their them then there these they this
those to was we were what when where which who whom why will with would you your about document pdf page
tell explain describe give say says""".split())


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[^\W_]+", text.lower())
    return [_stem(w) for w in words if w not in _STOP]


def _stem(word: str) -> str:
    """Small suffix stripper, so "refunds" finds "refund" and "cancelled" finds "cancel"."""
    if len(word) < 5 or not word.isascii() or word.isdigit():
        return word
    for suffix in ("ations", "ation", "ments", "ment", "ings", "ing", "ies", "ied", "ers", "er",
                   "ed", "es", "ly", "s", "e", "y"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            if word.endswith("ss"):
                return word
            word = word[: -len(suffix)]
            break
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "aeiou":
        word = word[:-1]
    return word


class PageIndex:
    def __init__(self, pages: list[str]):
        self.pages = pages
        self.passages: list[tuple[int, Counter, int]] = []  # page number, term counts, length
        for number, text in enumerate(pages, 1):
            words = text.split()
            for start in range(0, max(len(words), 1), PASSAGE_STEP):
                terms = tokenize(" ".join(words[start:start + PASSAGE_WORDS]))
                if terms:
                    self.passages.append((number, Counter(terms), len(terms)))
                if start + PASSAGE_WORDS >= len(words):
                    break
        self.average = sum(p[2] for p in self.passages) / max(len(self.passages), 1)
        self.seen_in = Counter(term for p in self.passages for term in p[1])

    def rank_pages(self, query: str) -> list[int]:
        """Page numbers with any match, best first."""
        best: dict[int, float] = {}
        terms = set(tokenize(query))
        total = len(self.passages)
        for number, counts, length in self.passages:
            score = 0.0
            for term in terms & counts.keys():
                n = self.seen_in[term]
                idf = math.log(1 + (total - n + 0.5) / (n + 0.5))
                tf = counts[term]
                score += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * length / self.average))
            if score > best.get(number, 0.0):
                best[number] = score
        return sorted(best, key=lambda n: -best[n])

    def select(self, query: str, budget_chars: int) -> list[int]:
        """Page numbers to send, in reading order: all of them if they fit, else
        page 1 (usually says what the document is) plus the best matches."""
        if sum(map(len, self.pages)) <= budget_chars:
            return [n for n, text in enumerate(self.pages, 1) if text]
        chosen, used = [], 0
        for number in dict.fromkeys([1, *self.rank_pages(query)]):
            size = min(len(self.pages[number - 1]), budget_chars)
            if size and used + size <= budget_chars:
                chosen.append(number)
                used += size
        return sorted(chosen)
