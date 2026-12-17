"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Verbatim system prompt required by the take-home specification.
SYSTEM_PROMPT = """You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply."""


@dataclass(frozen=True)
class Settings:
    api_key: str
    store_name: str
    store_display_name: str
    gemini_model: str
    zendesk_base_url: str
    zendesk_locale: str
    max_articles: int
    chunk_max_tokens: int
    chunk_overlap_tokens: int
    data_dir: Path
    articles_dir: Path
    state_file: Path
    logs_dir: Path


def load_settings() -> Settings:
    """Load settings from .env (if present) and environment variables."""
    load_dotenv()

    # Accept API_KEY (per Dockerfile spec), falling back to GEMINI_API_KEY / GOOGLE_API_KEY.
    api_key = (
        os.getenv("API_KEY")
        or os.getenv("GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
        or ""
    ).strip()

    data_dir = Path(os.getenv("DATA_DIR", "data"))
    articles_dir = Path(os.getenv("ARTICLES_DIR", str(data_dir / "articles")))
    state_file = Path(os.getenv("STATE_FILE", str(data_dir / "state.json")))
    logs_dir = Path(os.getenv("LOGS_DIR", "logs"))

    return Settings(
        api_key=api_key,
        store_name=os.getenv("GEMINI_STORE_NAME", "").strip(),
        store_display_name=os.getenv("GEMINI_STORE_DISPLAY_NAME", "optibot-support-kb").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip(),
        zendesk_base_url=os.getenv("ZENDESK_BASE_URL", "https://support.optisigns.com").rstrip("/"),
        zendesk_locale=os.getenv("ZENDESK_LOCALE", "en-us").strip(),
        max_articles=max(30, int(os.getenv("MAX_ARTICLES", "40"))),
        chunk_max_tokens=int(os.getenv("CHUNK_MAX_TOKENS", "500")),
        chunk_overlap_tokens=int(os.getenv("CHUNK_OVERLAP_TOKENS", "50")),
        data_dir=data_dir,
        articles_dir=articles_dir,
        state_file=state_file,
        logs_dir=logs_dir,
    )
