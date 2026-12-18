# Support Knowledge Base Sync & AI Assistant

Automated pipeline that scrapes ≥ 30 help center articles via the Zendesk API, converts them into clean Markdown (`<slug>.md`), programmatically uploads only new/updated deltas to a **Google Gemini File Search Store**, and runs daily in Docker via GitHub Actions.

## 1. Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.sample .env
```

Set `API_KEY` in `.env` with your Google AI Studio key (`https://aistudio.google.com/apikey`). Optionally set `GEMINI_STORE_NAME` to reuse an existing store (defaults to creating/reusing `optibot-support-kb`).

## 2. Run Locally & with Docker

```bash
# Dry run (scrape + clean + delta check without calling Gemini API)
python main.py --dry-run

# Full sync (scrape -> clean -> delta upload to Gemini File Search Store)
python main.py

# Sanity-check the assistant with citations (uses verbatim system prompt in src/config.py)
python ask_bot.py "How do I add a YouTube video?"

# Run unit tests (8 tests covering Markdown cleaning, delta state, and vector store)
pytest
```

**Docker (runs once and exits 0):**
```bash
docker build -t kb-sync .
docker run --rm -e API_KEY="$API_KEY" -v "$(pwd)/data:/app/data" -v "$(pwd)/logs:/app/logs" kb-sync main.py
```

**Key files:** `main.py` (daily sync entrypoint), `ask_bot.py` (assistant CLI with model fallback & citations), `upload_vector_store.py` (standalone upload/RAG helper), `src/` (`scraper.py`, `markdown_cleaner.py`, `state.py`, `vector_store.py`, `config.py`), `Dockerfile`, `.github/workflows/daily_sync.yml`, `tests/`.

## 3. Chunking Strategy & Delta Sync

- **Chunking:** Uses Gemini File Search `WhiteSpaceConfig(max_tokens_per_chunk=500, max_overlap_tokens=50)` (configurable via `.env`). 500-token chunks keep step-by-step instructions intact while 50-token overlap preserves context across boundaries. Each uploaded document includes an `Article URL:` header and `custom_metadata` (`article_url`, `title`, `article_id`) so every retrieved chunk stays traceable to its source URL.
- **Delta detection:** `data/state.json` tracks each article's SHA-256 `content_hash` and Zendesk `updated_at`. On re-runs, unchanged articles are `skipped`, updated articles delete their outdated remote document before re-uploading, and new articles are `added`. Every run logs `added`, `updated`, `skipped`, `files_embedded`, and `chunks_embedded` to stdout, `logs/sync.log`, and `logs/last_run.json`.

## 4. Daily Job Deployment & Logs

- Deployed as a scheduled Docker job on **GitHub Actions** (`.github/workflows/daily_sync.yml`), running daily at **10:30 UTC (17:30 ICT)** plus manual `workflow_dispatch`.
- Persists `data/state.json` between runs via `actions/cache@v4`, builds and runs `kb-sync:latest main.py`, prints `logs/last_run.json`, and uploads `logs/last_run.json` + `logs/sync.log` as a downloadable run artifact.
- **Workflow history & daily logs:** https://github.com/Luan2004/testbot/actions/workflows/daily_sync.yml
- **Latest passing run & artifact (`daily-sync-logs-5`):** https://github.com/Luan2004/testbot/actions/runs/50260126681

## 5. Assistant Sanity Check Screenshot

Prompt: *"How do I add a YouTube video?"*

> **Note:** Google Gemini File Search Store was chosen over OpenAI because Gemini provides a free-tier API for programmatic vector store uploads and RAG queries. Because Google AI Studio's default Chat Playground does not expose a picker for API-created File Search Stores (and UI drag-and-drop upload is prohibited), this sanity check is run via `ask_bot.py` directly against `fileSearchStores/optibotsupportkb-7v0hn4ekytav`.

![OptiBot Sanity Check](docs/sanity-check.jpg)
