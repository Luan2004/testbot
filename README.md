# Support Knowledge Base Sync & AI Assistant

Scrapes ≥ 30 help center articles via the Zendesk API into clean Markdown (`<slug>.md`), programmatically uploads only new/updated deltas to a **Google Gemini File Search Store**, and runs daily in Docker via GitHub Actions.

## 1. Setup & Run Locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && cp .env.sample .env   # set API_KEY (Google AI Studio key)
python main.py --dry-run                                 # scrape + clean + delta check (no API call)
python main.py                                           # full sync -> Gemini File Search Store
python ask_bot.py "How do I add a YouTube video?"        # sanity-check assistant with citations
pytest                                                   # 8 unit tests (cleaner, delta state, metadata)
```

**Docker (runs once and exits 0):**
```bash
docker build -t kb-sync . && docker run --rm -e API_KEY="$API_KEY" -v "$(pwd)/data:/app/data" -v "$(pwd)/logs:/app/logs" kb-sync main.py
```

*Key files:* `main.py`, `ask_bot.py`, `upload_vector_store.py`, `src/` (`scraper`, `markdown_cleaner`, `state`, `vector_store`, `config`), `Dockerfile`, `.github/workflows/daily_sync.yml`, `tests/`.

## 2. Chunking Strategy & Delta Sync

- **Chunking:** Gemini File Search `WhiteSpaceConfig(max_tokens_per_chunk=500, max_overlap_tokens=50)` keeps step-by-step guides intact while preserving cross-boundary context. Each doc carries an `Article URL:` header and `custom_metadata` (`article_url`, `title`, `article_id`) for source citation.
- **Delta detection:** `data/state.json` tracks SHA-256 `content_hash` + Zendesk `updated_at`; unchanged docs are `skipped`, updated docs replace their old remote copy, and new docs are `added`. Every run logs `added`, `updated`, `skipped`, `files_embedded`, and `chunks_embedded` to stdout, `logs/sync.log`, and `logs/last_run.json`.

## 3. Daily Job Logs

- Runs daily at **10:30 UTC (17:30 ICT)** in Docker via `.github/workflows/daily_sync.yml` (`actions/cache@v4` persists `data/state.json`, logs uploaded as run artifacts).
- **Workflow logs:** https://github.com/Luan2004/testbot/actions/workflows/daily_sync.yml
- **Latest passing run & artifact (`daily-sync-logs-6`):** https://github.com/Luan2004/testbot/actions/runs/50269798762

## 4. Assistant Sanity Check

Prompt: *"How do I add a YouTube video?"* — queried via `ask_bot.py` against `fileSearchStores/optibotsupportkb-7v0hn4ekytav` (Gemini free-tier API; AI Studio's default Chat UI does not expose a picker for API-created File Search Stores and UI drag-and-drop is prohibited).

<img src="docs/sanity-check.jpg" alt="OptiBot Sanity Check" width="720" />
