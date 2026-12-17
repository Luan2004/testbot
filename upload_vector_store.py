#!/usr/bin/env python3
"""Standalone step-by-step script: upload Markdown files to Gemini File Search Store (Vector Store) and test RAG."""

from __future__ import annotations

import argparse
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

from src.config import SYSTEM_PROMPT
from src.markdown_cleaner import estimate_chunk_count

STORE_DISPLAY_NAME = "optibot-support-kb"
ARTICLES_DIR = Path("data/articles")
CHUNK_MAX_TOKENS = 500
CHUNK_OVERLAP_TOKENS = 50
FALLBACK_MODELS = ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite")


def extract_article_url(markdown_text: str) -> str:
    """Extract the 'Article URL:' header line from a scraped Markdown file."""
    match = re.search(r"^Article URL:\s*(\S+)", markdown_text, flags=re.MULTILINE)
    return match.group(1) if match else ""


def step_1_init_client() -> genai.Client:
    """Step 1: Load API_KEY from .env / environment and create Gemini client."""
    load_dotenv()
    api_key = (os.getenv("API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise ValueError("Missing API_KEY in .env or environment variables.")
    print("[Step 1] Initialized Gemini Client (API_KEY loaded from .env).")
    return genai.Client(api_key=api_key)


def step_2_get_or_create_store(client: genai.Client, display_name: str = STORE_DISPLAY_NAME) -> str:
    """Step 2: Reuse existing File Search Store by display_name, or create a new one."""
    for store in client.file_search_stores.list():
        if store.display_name == display_name and store.name:
            print(f"[Step 2] Reusing existing File Search Store '{display_name}': {store.name}")
            return store.name

    created = client.file_search_stores.create(
        config=types.CreateFileSearchStoreConfig(display_name=display_name)
    )
    if not created.name:
        raise RuntimeError("Gemini API did not return a File Search Store name.")
    print(f"[Step 2] Created new File Search Store '{display_name}': {created.name}")
    return created.name


def step_3_upload_markdown_files(
    client: genai.Client,
    store_name: str,
    articles_dir: Path = ARTICLES_DIR,
    *,
    force: bool = False,
) -> dict[str, int]:
    """Step 3 & 4: Upload .md files to File Search Store with chunking + metadata (delete old doc on --force)."""
    md_files = sorted(articles_dir.glob("*.md"))
    if not md_files:
        raise FileNotFoundError(f"No .md files found in {articles_dir}. Run `python main.py --dry-run` first.")

    # Map existing remote documents: display_name -> document resource name
    remote_docs: dict[str, str] = {}
    for doc in client.file_search_stores.documents.list(parent=store_name):
        if doc.display_name and doc.name:
            remote_docs[doc.display_name] = doc.name

    uploaded = 0
    skipped = 0
    total_chunks = 0

    for md_file in md_files:
        display_name = md_file.name
        old_doc_name = remote_docs.get(display_name)

        if old_doc_name and not force:
            skipped += 1
            continue

        # Step 4 (Delta update): delete outdated remote document before re-uploading
        if old_doc_name and force:
            client.file_search_stores.documents.delete(
                name=old_doc_name,
                config=types.DeleteDocumentConfig(force=True),
            )
            print(f"  - Deleted old doc: {display_name}")

        content = md_file.read_text(encoding="utf-8")
        article_url = extract_article_url(content)
        chunks = estimate_chunk_count(
            content,
            max_tokens=CHUNK_MAX_TOKENS,
            overlap_tokens=CHUNK_OVERLAP_TOKENS,
        )

        custom_metadata = [types.CustomMetadata(key="filename", string_value=display_name)]
        if article_url:
            custom_metadata.append(types.CustomMetadata(key="article_url", string_value=article_url))

        operation = client.file_search_stores.upload_to_file_search_store(
            file_search_store_name=store_name,
            file=str(md_file),
            config=types.UploadToFileSearchStoreConfig(
                display_name=display_name,
                mime_type="text/markdown",
                custom_metadata=custom_metadata,
                chunking_config=types.ChunkingConfig(
                    white_space_config=types.WhiteSpaceConfig(
                        max_tokens_per_chunk=CHUNK_MAX_TOKENS,
                        max_overlap_tokens=CHUNK_OVERLAP_TOKENS,
                    )
                ),
            ),
        )

        # Poll until indexing finishes
        while not operation.done:
            time.sleep(1.5)
            operation = client.operations.get(operation)

        if operation.error:
            raise RuntimeError(f"Indexing failed for {display_name}: {operation.error}")

        doc_name = getattr(operation.response, "document_name", "") if operation.response else ""
        uploaded += 1
        total_chunks += chunks
        print(f"  + Uploaded {display_name} (~{chunks} chunks) -> {doc_name}")

    print(
        f"[Step 3-4] Done | total_local={len(md_files)} | remote_existing={len(remote_docs)} "
        f"| uploaded={uploaded} | skipped={skipped} | est_chunks_uploaded={total_chunks}"
    )
    return {
        "total_local": len(md_files),
        "uploaded": uploaded,
        "skipped": skipped,
        "est_chunks_uploaded": total_chunks,
    }


def step_5_query_vector_store(client: genai.Client, store_name: str, question: str) -> str:
    """Step 5: Query Gemini using the FileSearch tool grounded on the uploaded Vector Store."""
    preferred = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip()
    models_to_try = list(dict.fromkeys([preferred, *FALLBACK_MODELS]))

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
            print(f"[Step 5] Query succeeded with model '{model_name}':\n")
            return response.text or "(No response text)"
        except errors.APIError as exc:
            last_error = exc
            print(f"  [warn] Model '{model_name}' failed ({exc.code}), trying fallback...")

    raise RuntimeError(f"All models failed: {last_error}") from last_error


def main() -> int:
    parser = argparse.ArgumentParser(description="Step-by-step Gemini Vector Store uploader & tester.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Delete existing remote documents and re-upload all local Markdown files.",
    )
    parser.add_argument(
        "--question",
        default="How do I add a YouTube video?",
        help="Sanity-check question to ask after upload.",
    )
    args = parser.parse_args()

    client = step_1_init_client()
    store_name = step_2_get_or_create_store(client)
    step_3_upload_markdown_files(client, store_name, force=args.force)
    answer = step_5_query_vector_store(client, store_name, args.question)
    print(f"Question: {args.question}\n")
    print(answer)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
