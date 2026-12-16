"""Unit tests for Gemini Vector Store helper utilities."""

from src.vector_store import GeminiVectorStore


def test_build_custom_metadata_handles_strings_and_numbers():
    result = GeminiVectorStore.build_custom_metadata(
        {
            "article_url": "https://support.optisigns.com/hc/en-us/articles/360051014713",
            "title": "How to Use YouTube with OptiSigns",
            "article_id": 360051014713,
        }
    )
    assert result is not None
    by_key = {item.key: item for item in result}
    assert by_key["article_url"].string_value == "https://support.optisigns.com/hc/en-us/articles/360051014713"
    assert by_key["title"].string_value == "How to Use YouTube with OptiSigns"
    assert by_key["article_id"].numeric_value == 360051014713


def test_build_custom_metadata_empty():
    assert GeminiVectorStore.build_custom_metadata(None) is None
    assert GeminiVectorStore.build_custom_metadata({}) is None
