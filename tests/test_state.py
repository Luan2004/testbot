"""Unit tests for delta detection (added / updated / skipped) and state persistence."""

from pathlib import Path

from src.scraper import ScrapedArticle
from src.state import classify_delta, load_state, save_state


def _make_article(article_id: int, content_hash: str, updated_at: str = "2026-01-01T00:00:00Z") -> ScrapedArticle:
    return ScrapedArticle(
        article_id=article_id,
        title=f"Article {article_id}",
        slug=f"article-{article_id}",
        html_url=f"https://support.optisigns.com/hc/en-us/articles/{article_id}-article-{article_id}",
        updated_at=updated_at,
        markdown=f"# Article {article_id}\n",
        content_hash=content_hash,
    )


def test_classify_delta_added_updated_skipped():
    state = {
        "store_name": "fileSearchStores/demo",
        "articles": {
            "1": {"content_hash": "hash-1", "updated_at": "2026-01-01T00:00:00Z"},
            "2": {"content_hash": "hash-2-old", "updated_at": "2026-01-01T00:00:00Z"},
        },
    }
    scraped = [
        _make_article(1, "hash-1", "2026-01-01T00:00:00Z"),       # unchanged -> skipped
        _make_article(2, "hash-2-new", "2026-01-02T00:00:00Z"),   # modified  -> updated
        _make_article(3, "hash-3", "2026-01-03T00:00:00Z"),       # new       -> added
    ]

    delta = classify_delta(scraped, state)
    assert [a.article_id for a in delta.added] == [3]
    assert [a.article_id for a in delta.updated] == [2]
    assert [a.article_id for a in delta.skipped] == [1]


def test_state_round_trip(tmp_path: Path):
    state_file = tmp_path / "state.json"
    assert load_state(state_file) == {"store_name": "", "articles": {}}

    payload = {"store_name": "fileSearchStores/abc", "articles": {"10": {"content_hash": "xyz"}}}
    save_state(state_file, payload)
    assert load_state(state_file) == payload
