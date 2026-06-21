# Architecture

The application uses a single LangGraph pipeline driven by Streamlit UI inputs.

## Stack

- UI: Streamlit
- Orchestration: LangGraph state graph
- Ingestion: DuckDuckGo news search + RSS feeds
- Enrichment: article fetch + key point extraction
- Verification: LLM-assisted deal extraction with deterministic fallback
- Export: reportlab PDF + CSV artifacts (timestamped files + retention cleanup)

## Pipeline

1. Ingest candidate news from DuckDuckGo and RSS in parallel.
2. Normalize and deduplicate records (exact + near duplicate reduction).
3. Score FMCG deal relevance and source credibility.
4. Fetch article content for selected items and extract key points.
5. Verify deal facts (type/status/date/value) and generate concise editorial fields.
6. Apply hard quality gates:
	- drop stale items (max age config)
	- drop non-deal items
	- drop unknown deal types
7. Draft the structured newsletter text.
8. Export artifacts to:
	- newsletter_YYYYMMDD_HHMMSS_mmm.pdf
	- processed_data_YYYYMMDD_HHMMSS_mmm.csv

PDF rendering includes section hierarchy, citation tags, and visual highlighting for deal keywords and money mentions.

See diagram in [docs/architecture.mmd](docs/architecture.mmd).
