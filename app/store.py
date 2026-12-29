"""Open documents and usage limits. All in memory: nothing is written to disk,
and a restart clears everything. That suits one small server; running several
would need a shared store such as Redis."""
import secrets
import threading
import time
from collections import OrderedDict, defaultdict, deque
from dataclasses import dataclass, field

from .search import PageIndex


@dataclass
class Document:
    name: str
    data: bytes
    pages: list[str]
    index: PageIndex
    last_used: float = field(default_factory=time.monotonic)


class DocumentStore:
    def __init__(self, ttl_seconds=3600, max_bytes=120 * 1024 * 1024, max_documents=50):
        self.ttl, self.max_bytes, self.max_documents = ttl_seconds, max_bytes, max_documents
        self._documents: OrderedDict[str, Document] = OrderedDict()  # least recently used first
        self._lock = threading.Lock()

    def add(self, document: Document) -> str:
        key = secrets.token_urlsafe(16)  # unguessable: having the id is what grants access
        with self._lock:
            self._documents[key] = document
            self._evict()
        return key

    def get(self, key: str) -> Document | None:
        with self._lock:
            self._evict()
            document = self._documents.get(key)
            if document:
                document.last_used = time.monotonic()
                self._documents.move_to_end(key)
            return document

    def remove(self, key: str) -> None:
        with self._lock:
            self._documents.pop(key, None)

    def _evict(self) -> None:
        cutoff = time.monotonic() - self.ttl
        while self._documents:
            oldest = next(iter(self._documents.values()))
            too_big = sum(len(d.data) for d in self._documents.values()) > self.max_bytes
            if oldest.last_used < cutoff or len(self._documents) > self.max_documents or too_big:
                self._documents.popitem(last=False)
            else:
                return


class RateLimit:
    """At most `limit` events per key in a sliding window."""

    def __init__(self, limit: int, window_seconds: int):
        self.limit, self.window = limit, window_seconds
        self._events: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._events) > 10_000:
                self._events = defaultdict(deque, {k: v for k, v in self._events.items()
                                                   if v and v[-1] > now - self.window})
            events = self._events[key]
            while events and events[0] <= now - self.window:
                events.popleft()
            if len(events) >= self.limit:
                return False
            events.append(now)
            return True
