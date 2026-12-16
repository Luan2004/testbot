"""State persistence and delta detection (added / updated / skipped)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.scraper import ScrapedArticle


@dataclass(frozen=True)
class DeltaResult:
    added: list[ScrapedArticle]
    updated: list[ScrapedArticle]
    skipped: list[ScrapedArticle]


def load_state(state_file: Path) -> dict[str, Any]:
    """Load persisted sync state, or return an empty structure if not found."""
    if not state_file.exists():
        return {"store_name": "", "articles": {}}
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"store_name": "", "articles": {}}
        data.setdefault("store_name", "")
        data.setdefault("articles", {})
        return data
    except (OSError, json.JSONDecodeError):
        return {"store_name": "", "articles": {}}


def save_state(state_file: Path, state: dict[str, Any]) -> None:
    """Persist sync state to disk atomically."""
    state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = state_file.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    tmp_path.replace(state_file)


def classify_delta(articles: list[ScrapedArticle], state: dict[str, Any]) -> DeltaResult:
    """Compare scraped articles against persisted state to identify delta uploads."""
    prev_articles: dict[str, dict[str, Any]] = state.get("articles", {})
    added: list[ScrapedArticle] = []
    updated: list[ScrapedArticle] = []
    skipped: list[ScrapedArticle] = []

    for article in articles:
        key = str(article.article_id)
        prev = prev_articles.get(key)
        if prev is None:
            added.append(article)
        elif (
            prev.get("content_hash") != article.content_hash
            or prev.get("updated_at") != article.updated_at
        ):
            updated.append(article)
        else:
            skipped.append(article)

    return DeltaResult(added=added, updated=updated, skipped=skipped)
