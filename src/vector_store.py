"""Programmatic Google Gemini File Search Store uploader (Vector Store API)."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)


class GeminiVectorStore:
    """Manages a Gemini File Search Store and programmatic Markdown document uploads."""

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise ValueError(
                "Missing API key. Set API_KEY (or GEMINI_API_KEY) in the environment or .env file."
            )
        self.client = genai.Client(api_key=api_key)

    def ensure_store(self, store_name: str = "", display_name: str = "optibot-support-kb") -> str:
        """Return an existing File Search Store resource name or create a new one."""
        if store_name:
            store = self.client.file_search_stores.get(name=store_name)
            logger.info("Using configured File Search Store: %s", store.name)
            return store.name

        for existing in self.client.file_search_stores.list():
            if existing.display_name == display_name and existing.name:
                logger.info(
                    "Reusing existing File Search Store '%s': %s", display_name, existing.name
                )
                return existing.name

        created = self.client.file_search_stores.create(
            config=types.CreateFileSearchStoreConfig(display_name=display_name)
        )
        if not created.name:
            raise RuntimeError("Gemini API did not return a File Search Store name.")
        logger.info("Created new File Search Store '%s': %s", display_name, created.name)
        return created.name

    def list_documents_by_display_name(self, store_name: str) -> dict[str, str]:
        """Map display_name -> document resource name for documents currently in the store."""
        mapping: dict[str, str] = {}
        try:
            for doc in self.client.file_search_stores.documents.list(parent=store_name):
                if doc.display_name and doc.name:
                    mapping[doc.display_name] = doc.name
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not list remote documents for %s: %s", store_name, exc)
        return mapping

    def delete_document(self, document_name: str) -> None:
        """Delete an outdated document from the File Search Store before re-uploading."""
        if not document_name:
            return
        try:
            self.client.file_search_stores.documents.delete(
                name=document_name,
                config=types.DeleteDocumentConfig(force=True),
            )
            logger.info("Deleted outdated remote document: %s", document_name)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not delete remote document %s: %s", document_name, exc)

    @staticmethod
    def build_custom_metadata(
        metadata: dict[str, str | int] | None,
    ) -> list[types.CustomMetadata] | None:
        """Convert a plain dict into Gemini CustomMetadata entries."""
        if not metadata:
            return None
        entries: list[types.CustomMetadata] = []
        for key, value in metadata.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                entries.append(types.CustomMetadata(key=key, numeric_value=value))
            elif value is not None:
                entries.append(types.CustomMetadata(key=key, string_value=str(value)))
        return entries or None

    def upload_markdown_file(
        self,
        *,
        store_name: str,
        file_path: Path,
        display_name: str,
        chunk_max_tokens: int = 500,
        chunk_overlap_tokens: int = 50,
        custom_metadata: dict[str, str | int] | None = None,
        old_document_name: str | None = None,
        poll_interval_seconds: float = 1.5,
        timeout_seconds: float = 180.0,
    ) -> str:
        """Upload and index a Markdown file into the Gemini File Search Store via API."""
        if old_document_name:
            self.delete_document(old_document_name)

        upload_config = types.UploadToFileSearchStoreConfig(
            display_name=display_name,
            mime_type="text/markdown",
            custom_metadata=self.build_custom_metadata(custom_metadata),
            chunking_config=types.ChunkingConfig(
                white_space_config=types.WhiteSpaceConfig(
                    max_tokens_per_chunk=chunk_max_tokens,
                    max_overlap_tokens=chunk_overlap_tokens,
                )
            ),
        )

        operation = self.client.file_search_stores.upload_to_file_search_store(
            file_search_store_name=store_name,
            file=str(file_path),
            config=upload_config,
        )

        deadline = time.monotonic() + timeout_seconds
        while not operation.done:
            if time.monotonic() > deadline:
                raise TimeoutError(f"Timed out waiting for indexing of {display_name}")
            time.sleep(poll_interval_seconds)
            operation = self.client.operations.get(operation)

        if operation.error:
            raise RuntimeError(f"Indexing failed for {display_name}: {operation.error}")

        doc_name = ""
        if operation.response and getattr(operation.response, "document_name", None):
            doc_name = str(operation.response.document_name)
        return doc_name
