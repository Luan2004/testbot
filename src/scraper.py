"""Zendesk Help Center API scraper for support.optisigns.com."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Iterable

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from src.markdown_cleaner import build_article_markdown, compute_content_hash, slug_from_article

logger = logging.getLogger(__name__)

# Core help article IDs to always include so sanity-check queries (e.g. YouTube) are guaranteed present.
PINNED_ARTICLE_IDS = (
    360051014713,  # How to Use YouTube with OptiSigns
)


@dataclass(frozen=True)
class ScrapedArticle:
    article_id: int
    title: str
    slug: str
    html_url: str
    updated_at: str
    markdown: str
    content_hash: str


def _create_session() -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": "OptiBot-KnowledgeSync/1.0"})
    return session


def _normalize_article(raw: dict) -> ScrapedArticle | None:
    if raw.get("draft"):
        return None
    body_html = (raw.get("body") or "").strip()
    if not body_html:
        return None

    article_id = int(raw["id"])
    title = str(raw.get("title") or f"Article {article_id}").strip()
    html_url = str(raw.get("html_url") or "").strip()
    updated_at = str(raw.get("updated_at") or raw.get("edited_at") or "").strip()
    slug = slug_from_article(article_id, title, html_url)

    markdown = build_article_markdown(
        article_id=article_id,
        title=title,
        html_url=html_url,
        updated_at=updated_at,
        body_html=body_html,
    )
    content_hash = compute_content_hash(markdown)

    return ScrapedArticle(
        article_id=article_id,
        title=title,
        slug=slug,
        html_url=html_url,
        updated_at=updated_at,
        markdown=markdown,
        content_hash=content_hash,
    )


def fetch_articles(
    base_url: str,
    locale: str = "en-us",
    max_articles: int = 40,
    pinned_ids: Iterable[int] = PINNED_ARTICLE_IDS,
    timeout: int = 20,
) -> list[ScrapedArticle]:
    """Fetch >= 30 published articles from Zendesk Help Center API and convert to Markdown."""
    session = _create_session()
    collected: dict[int, ScrapedArticle] = {}

    # 1. Fetch pinned articles first so essential support topics are always included.
    for article_id in pinned_ids:
        url = f"{base_url}/api/v2/help_center/{locale}/articles/{article_id}.json"
        try:
            resp = session.get(url, timeout=timeout)
            if resp.status_code == 200:
                article = _normalize_article(resp.json().get("article", {}))
                if article:
                    collected[article.article_id] = article
            else:
                logger.warning("Pinned article %s returned HTTP %s", article_id, resp.status_code)
        except requests.RequestException as exc:
            logger.warning("Could not fetch pinned article %s: %s", article_id, exc)

    # 2. Paginate through Zendesk articles sorted by most recently updated.
    per_page = min(100, max(30, max_articles))
    next_url: str | None = (
        f"{base_url}/api/v2/help_center/{locale}/articles.json"
        f"?per_page={per_page}&sort_by=updated_at&sort_order=desc"
    )

    while next_url and len(collected) < max_articles:
        logger.info("Fetching Zendesk articles page: %s", next_url)
        resp = session.get(next_url, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()

        for raw in payload.get("articles", []):
            if len(collected) >= max_articles:
                break
            article = _normalize_article(raw)
            if article and article.article_id not in collected:
                collected[article.article_id] = article

        next_url = payload.get("next_page")

    articles = list(collected.values())
    logger.info("Scraped %d clean Markdown articles from %s", len(articles), base_url)
    return articles
