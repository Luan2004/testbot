#!/usr/bin/env python3
"""Sanity-check CLI to query OptiBot using the Gemini File Search Store."""

from __future__ import annotations

import argparse
import re
import sys

from google import genai
from google.genai import errors, types

from src.config import SYSTEM_PROMPT, load_settings
from src.state import load_state
from src.vector_store import GeminiVectorStore

FALLBACK_MODELS = ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite")
ARTICLE_URL_PATTERN = re.compile(r"https://support\.optisigns\.com/hc/[^\s)\]>\"']+")


def _extract_cited_urls(response: types.GenerateContentResponse, text: str, state: dict) -> list[str]:
    """Collect up to 3 real OptiSigns article URLs from grounding metadata or response text."""
    urls: list[str] = []

    # 1. Check grounding chunks returned by Gemini File Search and map filename -> html_url
    filename_to_url = {
        entry.get("filename"): entry.get("html_url")
        for entry in state.get("articles", {}).values()
        if entry.get("filename") and entry.get("html_url")
    }
    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        grounding = getattr(cand, "grounding_metadata", None)
        chunks = getattr(grounding, "grounding_chunks", None) or []
        for chunk in chunks:
            ctx = getattr(chunk, "retrieved_context", None)
            title = getattr(ctx, "title", None) if ctx else None
            if title and title in filename_to_url:
                url = filename_to_url[title]
                if url not in urls:
                    urls.append(url)

    # 2. Also collect any support.optisigns.com article URLs already cited in the model text
    for match in ARTICLE_URL_PATTERN.findall(text):
        cleaned = match.rstrip(".,;:")
        if cleaned not in urls:
            urls.append(cleaned)

    return urls[:3]


def _ensure_article_url_lines(
    text: str, response: types.GenerateContentResponse, state: dict
) -> str:
    """Ensure the reply includes explicit 'Article URL:' citation lines per the system prompt."""
    if re.search(r"(?im)^Article URL:\s*https?://", text):
        return text

    urls = _extract_cited_urls(response, text, state)
    if not urls:
        return text

    citation_block = "\n".join(f"Article URL: {url}" for url in urls)
    return f"{text.rstrip()}\n\n{citation_block}"


def ask_optibot(question: str) -> tuple[str, str, str]:
    settings = load_settings()
    if not settings.api_key:
        raise ValueError("Missing API_KEY (or GEMINI_API_KEY) environment variable.")

    state = load_state(settings.state_file)
    store_name = settings.store_name or state.get("store_name", "")
    if not store_name:
        store_name = GeminiVectorStore(api_key=settings.api_key).ensure_store(
            display_name=settings.store_display_name
        )

    client = genai.Client(api_key=settings.api_key)
    models_to_try = list(dict.fromkeys([settings.gemini_model, *FALLBACK_MODELS]))

    last_error: Exception | None = None
    for model_name in models_to_try:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=question,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    tools=[
                        types.Tool(
                            file_search=types.FileSearch(file_search_store_names=[store_name])
                        )
                    ],
                    temperature=0.2,
                ),
            )
            raw_text = response.text or "(No response text returned)"
            formatted = _ensure_article_url_lines(raw_text, response, state)
            return formatted, store_name, model_name
        except errors.APIError as exc:
            last_error = exc
            print(
                f"[warn] Model '{model_name}' failed ({exc.code}), trying fallback...",
                file=sys.stderr,
            )

    raise RuntimeError(f"All Gemini models failed: {last_error}") from last_error


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask OptiBot a sanity-check question.")
    parser.add_argument(
        "question",
        nargs="?",
        default="How do I add a YouTube video?",
        help="Question to ask OptiBot.",
    )
    args = parser.parse_args()

    answer, store_name, model_name = ask_optibot(args.question)
    print(f"Store: {store_name}")
    print(f"Model: {model_name}")
    print(f"Question: {args.question}\n")
    print(answer)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
