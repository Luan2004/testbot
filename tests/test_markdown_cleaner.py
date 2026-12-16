"""Unit tests for HTML-to-Markdown cleaning and normalization."""

from src.markdown_cleaner import (
    build_article_markdown,
    compute_content_hash,
    estimate_chunk_count,
    html_to_clean_markdown,
    slug_from_article,
)


def test_preserves_headings_code_blocks_and_relative_links():
    html = """
    <nav class="navbar">Top Nav</nav>
    <div class="advertisement">Buy Now!</div>
    <article>
      <h2>Getting Started</h2>
      <p>Read the <a href="/hc/en-us/articles/123-setup">Setup Guide</a>.</p>
      <pre><code class="language-bash">curl -s https://example.com</code></pre>
    </article>
    <footer>Copyright 2026</footer>
    """
    md = html_to_clean_markdown(html)

    assert "Top Nav" not in md
    assert "Buy Now!" not in md
    assert "Copyright 2026" not in md
    assert "## Getting Started" in md
    assert "[Setup Guide](/hc/en-us/articles/123-setup)" in md
    assert "```bash\ncurl -s https://example.com\n```" in md


def test_build_article_markdown_includes_citation_url():
    md = build_article_markdown(
        article_id=360051014713,
        title="How to Use YouTube with OptiSigns",
        html_url="https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns",
        updated_at="2026-01-01T00:00:00Z",
        body_html="<p>Paste the YouTube URL into the YouTube app.</p>",
    )
    assert "# How to Use YouTube with OptiSigns" in md
    assert "Article URL: https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns" in md
    assert "Paste the YouTube URL into the YouTube app." in md


def test_slug_from_zendesk_url():
    slug = slug_from_article(
        360051014713,
        "How to Use YouTube with OptiSigns",
        "https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns",
    )
    assert slug == "how-to-use-youtube-with-optisigns"


def test_hash_and_chunk_estimator():
    text = "word " * 800
    assert compute_content_hash(text) == compute_content_hash(text)
    assert estimate_chunk_count(text, max_tokens=500, overlap_tokens=50) >= 2
    assert estimate_chunk_count("", max_tokens=500, overlap_tokens=50) == 0
