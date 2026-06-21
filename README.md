# FMCG Radar

FMCG Radar is a Streamlit + LangGraph application that builds a short FMCG deal intelligence brief focused on current M&A, investment, divestiture, and restructuring activity.

## What It Produces

Each run generates:
- newsletter_YYYYMMDD_HHMMSS_mmm.pdf
- processed_data_YYYYMMDD_HHMMSS_mmm.csv

## Core Features

- Streamlit UI for query/date/region inputs
- LangGraph pipeline orchestration
- Free ingestion from DuckDuckGo + RSS feeds
- Deduplication:
  - exact URL/title normalization
  - near-duplicate pruning
- Relevance and credibility scoring
- Article content enrichment (fetch + key points)
- LLM-assisted verification and extraction (when GROQ_API_KEY is set):
  - is real deal vs non-deal
  - deal type/status/value/date
  - short editorial summary fields
- Hard quality gates before newsletter drafting:
  - drop stale items (configurable max age)
  - drop non-deal items
  - drop unknown deal type
- PDF export (reportlab-based)
- Styled PDF rendering (section hierarchy, citations, highlighted deal keywords and money values)

## Architecture

- UI: Streamlit
- API/entry: backend/api.py
- Orchestration: backend/agent/graph.py
- Tools:
  - ddg_search.py
  - rss_search.py
  - dedup.py
  - relevance.py
  - credibility.py
  - fetch_url.py
  - llm_analysis.py
  - newsletter.py
  - export_pdf.py

Diagram files:
- [docs/architecture.md](docs/architecture.md)
- [docs/architecture.mmd](docs/architecture.mmd)

## Project Structure

```text
fmcg-radar/
  app/streamlit_app.py
  backend/api.py
  backend/agent/graph.py
  backend/agent/state.py
  backend/agent/tools/
  docs/
  tests/
  requirements.txt
```

## Local Setup

1. Create and activate a virtual environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Configure environment variables:

```bash
copy .env.example .env
```

Useful optional keys:
- GROQ_API_KEY
- GROQ_MODEL
- DEAL_MAX_AGE_DAYS
- NEWSLETTER_ONE_PAGE_MODE
- NEWSLETTER_MAX_DEALS
- OUTPUT_DIR
- OUTPUT_KEEP_RUNS

## Run

```bash
streamlit run app/streamlit_app.py
```

## Deploy To Streamlit Community Cloud

- Main file path: app/streamlit_app.py
- Add secrets in Streamlit App Settings -> Secrets (do not upload .env)
- See full guide: [docs/streamlit_community_cloud_deploy.md](docs/streamlit_community_cloud_deploy.md)

## Output Artifacts

Artifacts are written directly under `outputs/` with a run timestamp suffix:
- newsletter_YYYYMMDD_HHMMSS_mmm.pdf
- processed_data_YYYYMMDD_HHMMSS_mmm.csv

By default, old run artifact sets are cleaned automatically and only the latest run is kept.
Use `OUTPUT_KEEP_RUNS` to keep the last N recent runs.

## Pipeline Summary

1. Ingest from DuckDuckGo + RSS
2. Normalize and deduplicate records
3. Score relevance and credibility
4. Enrich article content
5. Verify and extract deal facts (LLM when available, deterministic fallback otherwise)
6. Apply hard filters (stale, non-deal, unknown type)
7. Draft structured newsletter text
8. Export PDF + data artifacts
9. Keep only the latest N run artifact sets via retention cleanup

## Tests

```bash
pytest -q
```

## Notes

- Bing search tool is removed; ingestion is DDG + RSS only.
- HTML artifact output is removed; export is PDF + CSV only.
- If GROQ_API_KEY is missing, the app still runs with deterministic fallback logic.
