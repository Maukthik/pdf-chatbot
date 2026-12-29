"""Everything that touches the PDF: page text, quote matching, and page images.

pdfium is not thread-safe, so every call into it goes through one lock.
"""
import ctypes
import difflib
import io
import threading
import unicodedata

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageChops, ImageDraw

_lock = threading.Lock()
MIN_QUOTE_CHARS = 8
_IGNORED = set("-\u00ad\u2010\u2011\u2012\u2013\u2014\u2212\"'\u2018\u2019\u201c\u201d\ufffe\u0002")


class PdfError(ValueError):
    """The upload can't be used. The message is shown to the user."""


def extract_pages(data: bytes, max_pages: int) -> list[str]:
    """Text of each page, in order. pages[0] is page 1."""
    if b"%PDF-" not in data[:1024]:
        raise PdfError("That file isn't a PDF.")
    with _lock:
        try:
            doc = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as e:
            if "password" in str(e).lower():
                raise PdfError("That PDF is password-protected. Remove the password and try again.")
            raise PdfError("That PDF is damaged and can't be opened.")
        try:
            if len(doc) > max_pages:
                raise PdfError(f"That PDF has {len(doc)} pages. The limit is {max_pages}.")
            pages = []
            for page in doc:
                textpage = page.get_textpage()
                pages.append(textpage.get_text_bounded().replace("\r\n", "\n").strip())
                textpage.close()
                page.close()
        except pdfium.PdfiumError:
            raise PdfError("A page in that PDF is damaged and can't be read.")
        finally:
            doc.close()
    if sum(map(len, pages)) < 50:
        raise PdfError("No text found. This looks like a scan, and scanned pages aren't supported yet.")
    return pages


def normalize(text: str) -> tuple[str, list[int]]:
    """Text reduced to what matters for matching a quote, plus where each kept
    character came from. PDFs break lines, hyphenate words and use ligatures and
    curly quotes in places a model won't reproduce, so those are ignored.
    Digits, decimal points and signs like % are kept: "1.5" must not match "15"."""
    out, origin = [], []
    for i, ch in enumerate(text):
        for c in unicodedata.normalize("NFKC", ch).lower():
            if not c.isspace() and c not in _IGNORED:
                out.append(c)
                origin.append(i)
    return "".join(out), origin


def contains_quote(page_text: str, quote: str) -> bool:
    needle = normalize(quote)[0].strip(".…")
    return len(needle) >= MIN_QUOTE_CHARS and needle in normalize(page_text)[0]


def closest_text(page_text: str, quote: str) -> str:
    """The real text around the longest run a wrong quote shares with the page,
    or "" if they have little in common. Used to help the model correct itself."""
    haystack, origin = normalize(page_text)
    needle = normalize(quote)[0]
    match = difflib.SequenceMatcher(None, haystack, needle, autojunk=False).find_longest_match()
    if match.size < 10:
        return ""
    first = max(match.a - match.b, 0)
    last = min(match.a - match.b + len(needle), len(haystack)) - 1
    start, end = origin[first], origin[last] + 1
    while start > 0 and not page_text[start - 1].isspace():
        start -= 1
    while end < len(page_text) and not page_text[end].isspace():
        end += 1
    return " ".join(page_text[start:end].split())


def render_page(data: bytes, number: int, quote: str = "") -> tuple[bytes, float | None]:
    """PNG of a page (1-based) with the quote highlighted, and how far down the
    page the highlight starts (0 to 1), or None if the quote isn't there."""
    with _lock:
        doc = pdfium.PdfDocument(data)
        try:
            page = doc[number - 1]
            width, height = page.get_size()
            scale = min(2.0, 1400 / max(width, height, 1))
            image = page.render(scale=scale).to_pil().convert("RGB")
            boxes = _quote_boxes(page, quote, image.size) if quote else []
        finally:
            doc.close()
    if boxes:
        marks = Image.new("RGB", image.size, "white")
        draw = ImageDraw.Draw(marks)
        for box in boxes:
            draw.rectangle(box, fill=(255, 225, 77))
        # Multiply, like a real highlighter: yellow on paper, text stays dark.
        image = ImageChops.multiply(image, marks)
    out = io.BytesIO()
    image.save(out, "PNG")
    top = min(box[1] for box in boxes) / image.height if boxes else None
    return out.getvalue(), top


def _quote_boxes(page, quote: str, size: tuple[int, int]) -> list[tuple[int, int, int, int]]:
    textpage = page.get_textpage()
    # Read characters by pdfium index, because the highlight boxes use those indexes.
    chars = "".join(chr(pdfium_c.FPDFText_GetUnicode(textpage, i) or 32)
                    for i in range(textpage.count_chars()))
    haystack, origin = normalize(chars)
    needle = normalize(quote)[0].strip(".…")
    at = haystack.find(needle) if len(needle) >= MIN_QUOTE_CHARS else -1
    if at < 0:
        return []
    start, end = origin[at], origin[at + len(needle) - 1]
    boxes = []
    for i in range(textpage.count_rects(start, end - start + 1)):
        left, bottom, right, top = textpage.get_rect(i)
        x1, y1 = _to_pixels(page, left, top, size)
        x2, y2 = _to_pixels(page, right, bottom, size)
        boxes.append((min(x1, x2) - 2, min(y1, y2) - 2, max(x1, x2) + 2, max(y1, y2) + 2))
    return boxes


def _to_pixels(page, x: float, y: float, size: tuple[int, int]) -> tuple[int, int]:
    """PDF points to image pixels. pdfium handles rotated and cropped pages."""
    px, py = ctypes.c_int(), ctypes.c_int()
    pdfium_c.FPDF_PageToDevice(page, 0, 0, size[0], size[1], 0, x, y, px, py)
    return px.value, py.value
