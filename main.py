#!/usr/bin/env python3
"""Main entrypoint: scrape OptiSigns Help Center -> clean Markdown -> delta upload to Gemini File Search Store."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.config import load_settings
from src.markdown_cleaner import estimate_chunk_count
from src.scraper import ScrapedArticle, fetch_articles
from src.state import classify_delta, load_state, save_state
from src.vector_store import GeminiVectorStore


def _setup_logging(logs_dir: Path) -> logging.Logger:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "sync.log"

    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    return logging.getLogger("optibot.sync")


def _write_markdown_files(articles: list[ScrapedArticle], articles_dir: Path) -> dict[int, Path]:
    """Write normalized Markdown files as <slug>.md, disambiguating duplicate slugs."""
    articles_dir.mkdir(parents=True, exist_ok=True)
    used_names: set[str] = set()
    written: dict[int, Path] = {}

    for article in articles:
        filename = f"{article.slug}.md"
        if filename in used_names:
            filename = f"{article.slug}-{article.article_id}.md"
        used_names.add(filename)

        path = articles_dir / filename
        path.write_text(article.markdown, encoding="utf-8")
        written[article.article_id] = path

    return written


def run_sync(*, dry_run: bool = False, max_articles_override: int | None = None) -> dict:
    settings = load_settings()
    logger = _setup_logging(settings.logs_dir)

    max_articles = max_articles_override or settings.max_articles
    started_at = datetime.now(timezone.utc).isoformat()
    logger.info("Starting OptiBot knowledge sync (max_articles=%d, dry_run=%s)", max_articles, dry_run)

    # 1. Scrape & convert to clean Markdown
    articles = fetch_articles(
        base_url=settings.zendesk_base_url,
        locale=settings.zendesk_locale,
        max_articles=max_articles,
    )
    if len(articles) < 30:
        logger.warning("Expected >= 30 articles, but fetched %d.", len(articles))

    file_map = _write_markdown_files(articles, settings.articles_dir)
    logger.info("Saved %d Markdown files to %s", len(file_map), settings.articles_dir)

    # 2. Detect delta (added, updated, skipped)
    state = load_state(settings.state_file)
    delta = classify_delta(articles, state)
    to_upload = delta.added + delta.updated

    logger.info(
        "Delta detection complete: added=%d, updated=%d, skipped=%d",
        len(delta.added),
        len(delta.updated),
        len(delta.skipped),
    )

    store_name = settings.store_name or state.get("store_name", "")
    files_embedded = 0
    chunks_embedded = 0

    # 3. Programmatically upload only the delta to Gemini File Search Store
    if not dry_run:
        vector_store = GeminiVectorStore(api_key=settings.api_key)
        store_name = vector_store.ensure_store(
            store_name=store_name,
            display_name=settings.store_display_name,
        )
        state["store_name"] = store_name
        remote_docs = vector_store.list_documents_by_display_name(store_name)

        for article in to_upload:
            file_path = file_map[article.article_id]
            display_name = file_path.name
            prev_entry = state["articles"].get(str(article.article_id), {})
            old_doc_name = prev_entry.get("document_name") or remote_docs.get(display_name)

            chunks = estimate_chunk_count(
                article.markdown,
                max_tokens=settings.chunk_max_tokens,
                overlap_tokens=settings.chunk_overlap_tokens,
            )

            logger.info("Uploading %s (%d est. chunks) to %s ...", display_name, chunks, store_name)
            doc_name = vector_store.upload_markdown_file(
                store_name=store_name,
                file_path=file_path,
                display_name=display_name,
                chunk_max_tokens=settings.chunk_max_tokens,
                chunk_overlap_tokens=settings.chunk_overlap_tokens,
                custom_metadata={
                    "article_url": article.html_url,
                    "title": article.title,
                    "article_id": article.article_id,
                },
                old_document_name=old_doc_name,
            )

            state["articles"][str(article.article_id)] = {
                "slug": article.slug,
                "filename": display_name,
                "title": article.title,
                "html_url": article.html_url,
                "updated_at": article.updated_at,
                "content_hash": article.content_hash,
                "document_name": doc_name,
                "chunks": chunks,
            }
            files_embedded += 1
            chunks_embedded += chunks

        save_state(settings.state_file, state)
    else:
        for article in to_upload:
            chunks = estimate_chunk_count(
                article.markdown,
                max_tokens=settings.chunk_max_tokens,
                overlap_tokens=settings.chunk_overlap_tokens,
            )
            files_embedded += 1
            chunks_embedded += chunks
        logger.info(
            "[DRY RUN] Would upload %d files (~%d chunks). Skipped API calls and state update.",
            files_embedded,
            chunks_embedded,
        )

    summary = {
        "started_at": started_at,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "dry_run": dry_run,
        "store_name": store_name,
        "total_scraped": len(articles),
        "added": len(delta.added),
        "updated": len(delta.updated),
        "skipped": len(delta.skipped),
        "files_embedded": files_embedded,
        "chunks_embedded": chunks_embedded,
        "chunking": {
            "strategy": "whitespace",
            "max_tokens_per_chunk": settings.chunk_max_tokens,
            "max_overlap_tokens": settings.chunk_overlap_tokens,
        },
    }

    last_run_path = settings.logs_dir / "last_run.json"
    last_run_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    logger.info(
        "Sync finished | added=%d | updated=%d | skipped=%d | files_embedded=%d | chunks_embedded=%d",
        summary["added"],
        summary["updated"],
        summary["skipped"],
        summary["files_embedded"],
        summary["chunks_embedded"],
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="OptiSigns support scraper & Gemini Vector Store sync.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scrape and clean articles locally without calling the Gemini API.",
    )
    parser.add_argument(
        "--max-articles",
        type=int,
        default=None,
        help="Override maximum number of articles to scrape (minimum 30).",
    )
    args = parser.parse_args()

    run_sync(dry_run=args.dry_run, max_articles_override=args.max_articles)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
