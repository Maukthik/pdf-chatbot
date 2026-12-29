"""Settings, all from environment variables (see .env.example)."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    api_key: str = os.getenv("LLM_API_KEY", "")
    base_url: str = os.getenv("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
    model: str = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
    fallback_model: str = os.getenv("LLM_FALLBACK_MODEL", "gemini-3.1-flash-lite")
    reasoning_effort: str = os.getenv("LLM_REASONING_EFFORT", "low")
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "10"))
    max_pages: int = int(os.getenv("MAX_PAGES", "300"))
    context_chars: int = int(os.getenv("CONTEXT_CHARS", "60000"))
    questions_per_day: int = int(os.getenv("QUESTIONS_PER_DAY", "200"))
    questions_per_visitor_hour: int = int(os.getenv("QUESTIONS_PER_VISITOR_HOUR", "30"))
    uploads_per_visitor_hour: int = int(os.getenv("UPLOADS_PER_VISITOR_HOUR", "20"))


settings = Settings()
