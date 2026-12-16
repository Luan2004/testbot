#!/usr/bin/env python3
"""Sanity-check CLI to query OptiBot using the Gemini File Search Store."""

from __future__ import annotations

import argparse
import sys

from google import genai
from google.genai import types

from src.config import SYSTEM_PROMPT, load_settings
from src.state import load_state
from src.vector_store import GeminiVectorStore


def ask_optibot(question: str) -> str:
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
    response = client.models.generate_content(
        model=settings.gemini_model,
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
    return response.text or "(No response text returned)"


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask OptiBot a sanity-check question.")
    parser.add_argument(
        "question",
        nargs="?",
        default="How do I add a YouTube video?",
        help="Question to ask OptiBot.",
    )
    args = parser.parse_args()

    print(f"Question: {args.question}\n")
    print(ask_optibot(args.question))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
