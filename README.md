# Support Knowledge Base Sync & AI Assistant

Automated pipeline that scrapes ≥ 30 help center articles via the Zendesk API, converts them into clean Markdown (`<slug>.md`), programmatically uploads only new/updated deltas to a **Google Gemini File Search Store**, and runs on a daily schedule.

## 1. Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.sample .env
```

Set `API_KEY` in `.env` with your Google AI Studio key (`https://aistudio.google.com/apikey`).

## 2. Run Locally & with Docker

```bash
# Dry run (scrape + clean + delta check without calling Gemini API)
python main.py --dry-run

# Full sync (scrape -> clean -> API upload to Gemini File Search Store)
python main.py

# Sanity-check the assistant with citations
python ask_bot.py "How do I add a YouTube video?"

# Run unit tests
pytest
```

**Docker (runs once and exits 0):**
```bash
docker build -t kb-sync .
docker run --rm -e API_KEY="$API_KEY" -v "$(pwd)/data:/app/data" -v "$(pwd)/logs:/app/logs" kb-sync main.py
```

## 3. Chunking Strategy & Delta Sync

- **Chunking:** Uses Gemini File Search `WhiteSpaceConfig(max_tokens_per_chunk=500, max_overlap_tokens=50)` (configurable via `.env`). 500-token chunks keep step-by-step instructions together while 50-token overlap preserves context across section boundaries. Each document also attaches `custom_metadata` (`article_url`, `title`, `article_id`) plus an `Article URL:` header so every retrieved chunk stays traceable to its exact source URL.
- **Delta detection:** `data/state.json` tracks each article's SHA-256 content hash and Zendesk `updated_at`. On re-runs, unchanged articles are `skipped`, updated articles delete their outdated remote document before re-uploading, and new articles are `added`. Every run logs `added`, `updated`, `skipped`, `files_embedded`, and `chunks_embedded` to `logs/sync.log` and `logs/last_run.json`.

## 4. Daily Job Logs

- Scheduled daily via `.github/workflows/daily_sync.yml` (or deploy the `Dockerfile` as a daily Cron Job on Render / Railway / DigitalOcean).
- **Daily job logs:** https://github.com/Luan2004/testbot/actions/workflows/daily_sync.yml

## 5. Assistant Sanity Check Screenshot

Prompt: *"How do I add a YouTube video?"*

> **Note:** Google Gemini File Search Store was chosen over OpenAI because Gemini offers a free-tier API for programmatic vector store uploads and queries. Because the Google AI Studio Playground UI does not currently expose a picker for API-created File Search Stores (and UI drag-and-drop upload is prohibited), this sanity check is run via `ask_bot.py` directly against `fileSearchStores/optibotsupportkb-7v0hn4ekytav`.

![OptiBot Sanity Check](docs/sanity-check.jpg)
