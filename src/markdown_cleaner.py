"""HTML-to-Markdown cleaner for Zendesk Help Center articles."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Comment
from markdownify import MarkdownConverter

# Tags that carry navigation, ads, or non-content noise.
NOISE_TAGS = (
    "nav",
    "header",
    "footer",
    "aside",
    "script",
    "style",
    "noscript",
    "iframe",
    "form",
    "button",
)

# Class/ID patterns typically used for ads, banners, navbars, and breadcrumbs.
NOISE_ATTR_PATTERN = re.compile(
    r"(^|[-_\s])(ad|ads|advert|advertisement|banner|promo|nav|navbar|sidebar|breadcrumb|cookie|social-share)($|[-_\s])",
    re.IGNORECASE,
)


class CleanMarkdownConverter(MarkdownConverter):
    """Markdownify converter tuned to preserve headings, code blocks, and relative links."""

    def convert_pre(self, el, text, parent_tags):  # type: ignore[override]
        code_el = el.find("code")
        lang = ""
        if code_el and code_el.get("class"):
            for cls in code_el.get("class", []):
                if cls.startswith("language-"):
                    lang = cls.removeprefix("language-")
                    break
                if cls.startswith("lang-"):
                    lang = cls.removeprefix("lang-")
                    break
        raw_code = (code_el.get_text() if code_el else el.get_text()).strip("\n")
        return f"\n\n```{lang}\n{raw_code}\n```\n\n"

    def convert_img(self, el, text, parent_tags):  # type: ignore[override]
        # Keep meaningful alt text without noisy base64 data URIs.
        alt = (el.get("alt") or "").strip()
        src = (el.get("src") or "").strip()
        if not src or src.startswith("data:"):
            return f"*{alt}*" if alt else ""
        return f"![{alt}]({src})"


def slugify(text: str, fallback: str = "article") -> str:
    """Create a filesystem-safe lowercase slug from a title or URL path."""
    cleaned = text.strip().lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", cleaned)
    cleaned = cleaned.strip("-")
    return cleaned[:100] if cleaned else fallback


def slug_from_article(article_id: int, title: str, html_url: str) -> str:
    """Derive a stable `<slug>` filename stem from the Zendesk URL or article title."""
    path = urlparse(html_url).path.rstrip("/")
    last_segment = path.split("/")[-1] if path else ""
    # Zendesk URLs look like: /hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns
    if "-" in last_segment and last_segment.split("-", 1)[0].isdigit():
        slug_part = last_segment.split("-", 1)[1]
        return slugify(slug_part, fallback=f"article-{article_id}")
    return slugify(title, fallback=f"article-{article_id}")


def strip_noise_elements(soup: BeautifulSoup) -> BeautifulSoup:
    """Remove nav, ads, scripts, comments, and empty wrapper noise from HTML."""
    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()

    for tag_name in NOISE_TAGS:
        for el in soup.find_all(tag_name):
            el.decompose()

    # Collect first to avoid mutating the tree while iterating.
    to_remove = []
    for el in soup.find_all(True):
        if el.attrs is None:
            continue
        classes = " ".join(el.get("class") or [])
        el_id = str(el.get("id") or "")
        role = str(el.get("role") or "").lower()
        if role in {"navigation", "banner", "complementary", "contentinfo"}:
            to_remove.append(el)
            continue
        if NOISE_ATTR_PATTERN.search(classes) or NOISE_ATTR_PATTERN.search(el_id):
            to_remove.append(el)

    for el in to_remove:
        el.decompose()

    return soup


def html_to_clean_markdown(html: str) -> str:
    """Convert raw HTML body into normalized, clean Markdown."""
    if not html or not html.strip():
        return ""

    soup = BeautifulSoup(html, "lxml")
    strip_noise_elements(soup)

    body = soup.body if soup.body else soup
    converter = CleanMarkdownConverter(
        heading_style="ATX",
        bullets="-",
        escape_asterisks=False,
        escape_underscores=False,
    )
    md = converter.convert_soup(body)

    # Normalize non-breaking spaces, trailing whitespace, and excessive blank lines.
    md = md.replace("\u00a0", " ")
    lines = [line.rstrip() for line in md.splitlines()]
    md = "\n".join(lines)
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip()


def build_article_markdown(
    *,
    article_id: int,
    title: str,
    html_url: str,
    updated_at: str,
    body_html: str,
) -> str:
    """Build the final Markdown document with explicit Article URL header for citation."""
    clean_body = html_to_clean_markdown(body_html)
    header = (
        f"# {title.strip()}\n\n"
        f"Article URL: {html_url.strip()}\n"
        f"Article ID: {article_id}\n"
        f"Last Updated: {updated_at.strip()}\n\n"
        f"---\n\n"
    )
    return f"{header}{clean_body}\n"


def compute_content_hash(content: str) -> str:
    """Compute a deterministic SHA-256 hash of normalized article content."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def estimate_chunk_count(text: str, max_tokens: int = 500, overlap_tokens: int = 50) -> int:
    """Estimate chunk count using a whitespace/token heuristic matching WhiteSpaceConfig."""
    words = text.split()
    if not words:
        return 0
    # Rough approximation: 1 word ~= 1.3 tokens in English technical docs.
    approx_tokens = max(1, int(len(words) * 1.3))
    if approx_tokens <= max_tokens:
        return 1
    step = max(1, max_tokens - overlap_tokens)
    return 1 + (approx_tokens - max_tokens + step - 1) // step
