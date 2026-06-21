from __future__ import annotations

from datetime import date, datetime
import os
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Dict, List

from langgraph.graph import END, StateGraph

from backend.logger import get_logger
from backend.agent.state import AgentState
from backend.agent.tools.credibility import filter_credible
from backend.agent.tools.ddg_search import search_ddg_news
from backend.agent.tools.dedup import deduplicate
from backend.agent.tools.export_pdf import export_outputs
from backend.agent.tools.fetch_url import enrich_articles_with_content
from backend.agent.tools.llm_analysis import analyze_articles_with_llm
from backend.agent.tools.newsletter import build_newsletter
from backend.agent.tools.relevance import filter_relevant
from backend.agent.tools.rss_search import search_rss_news


logger = get_logger(__name__)


def _parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _within_date_range(published_at: str, date_from: str | None, date_to: str | None) -> bool:
    article_date = _parse_iso_date(published_at)
    if article_date is None:
        return True
    from_date = _parse_iso_date(date_from)
    to_date = _parse_iso_date(date_to)
    if from_date and article_date < from_date:
        return False
    if to_date and article_date > to_date:
        return False
    return True


def ingest_news(state: AgentState) -> AgentState:
    try:
        logger.info("Ingestion started | query=%s", state.get("query", ""))
        ingestion_timeout_sec = int(os.getenv("INGESTION_TIMEOUT_SEC", "18"))

        pool = ThreadPoolExecutor(max_workers=2)
        try:
            ddg_future = pool.submit(
                search_ddg_news,
                user_query=state.get("query", ""),
                regions=state.get("regions", []),
                max_items=state.get("max_items", 30),
                date_from=state.get("date_from"),
                date_to=state.get("date_to"),
            )
            rss_future = pool.submit(
                search_rss_news,
                user_query=state.get("query", ""),
                regions=state.get("regions", []),
                max_items=state.get("max_items", 30),
                date_from=state.get("date_from"),
                date_to=state.get("date_to"),
            )

            ddg_articles = []
            rss_articles = []
            done, not_done = wait([ddg_future, rss_future], timeout=ingestion_timeout_sec)

            if ddg_future in done:
                try:
                    ddg_articles = ddg_future.result()
                except Exception as exc:
                    state.setdefault("warnings", []).append(f"DuckDuckGo ingestion error: {exc}")
            else:
                state.setdefault("warnings", []).append("DuckDuckGo ingestion timed out.")

            if rss_future in done:
                try:
                    rss_articles = rss_future.result()
                except Exception as exc:
                    state.setdefault("warnings", []).append(f"RSS ingestion error: {exc}")
            else:
                state.setdefault("warnings", []).append("RSS ingestion timed out.")

            for future in not_done:
                future.cancel()
        finally:
            # Do not block app shutdown waiting for hung network calls.
            pool.shutdown(wait=False, cancel_futures=True)

        articles = ddg_articles + rss_articles
        state["raw_articles"] = articles
        state.setdefault("metadata", {})["ingestion_stats"] = {
            "ddg_count": len(ddg_articles),
            "rss_count": len(rss_articles),
            "combined_count": len(articles),
        }
        logger.info(
            "Ingestion completed | ddg=%s rss=%s combined=%s",
            len(ddg_articles),
            len(rss_articles),
            len(articles),
        )

        if not articles:
            state.setdefault("warnings", []).append(
                "No results found from DuckDuckGo and RSS feeds for this query. Try broader terms or a larger date range."
            )
    except Exception as exc:  # pragma: no cover
        logger.exception("Ingestion failed: %s", exc)
        state.setdefault("errors", []).append(f"Ingestion failed: {exc}")
        state["raw_articles"] = []
    return state


def dedup_news(state: AgentState) -> AgentState:
    records = state.get("raw_articles", [])
    clean, stats = deduplicate(records)
    state["clean_articles"] = clean
    state.setdefault("metadata", {})["dedup_stats"] = stats
    logger.info("Dedup completed | stats=%s", stats)
    return state


def score_news(state: AgentState) -> AgentState:
    clean_articles = state.get("clean_articles", [])
    dated_articles = [
        row
        for row in clean_articles
        if _within_date_range(
            published_at=row.get("published_at", ""),
            date_from=state.get("date_from"),
            date_to=state.get("date_to"),
        )
    ]
    score_stats = {
        "clean_count": len(clean_articles),
        "date_filtered_count": len(dated_articles),
        "strict_relevant_count": 0,
        "strict_credible_count": 0,
        "relaxed_relevant_count": 0,
        "relaxed_credible_count": 0,
        "fallback_ranked_count": 0,
        "stage_used": "strict",
    }

    # Primary strict pass.
    relevant = filter_relevant(dated_articles, threshold=0.65)
    credible = filter_credible(relevant, threshold=0.5)
    score_stats["strict_relevant_count"] = len(relevant)
    score_stats["strict_credible_count"] = len(credible)

    # Fallback pass to avoid empty newsletters when source recall is low.
    if not credible and dated_articles:
        relaxed_relevant = filter_relevant(dated_articles, threshold=0.5)
        credible = filter_credible(relaxed_relevant, threshold=0.4)
        score_stats["relaxed_relevant_count"] = len(relaxed_relevant)
        score_stats["relaxed_credible_count"] = len(credible)
        if credible:
            score_stats["stage_used"] = "relaxed"
            state.setdefault("warnings", []).append(
                "No items passed strict filters; used relaxed relevance/credibility thresholds."
            )

    # Last-resort ranking pass: keep top scored items even if credibility is low.
    if not credible and dated_articles:
        ranked = sorted(
            [
                row
                for row in filter_credible(filter_relevant(dated_articles, threshold=0.0), threshold=0.0)
                if row.get("fmcg_relevance_score", 0.0) >= 0.5
            ],
            key=lambda r: (
                r.get("fmcg_relevance_score", 0.0),
                r.get("credibility_score", 0.0),
            ),
            reverse=True,
        )
        credible = ranked[:5]
        score_stats["fallback_ranked_count"] = len(credible)
        if credible:
            score_stats["stage_used"] = "ranked_fallback"
            state.setdefault("warnings", []).append(
                "No items passed credibility checks; showing top relevance-ranked candidates."
            )

    selected = sorted(
        credible,
        key=lambda r: (r.get("fmcg_relevance_score", 0.0), r.get("credibility_score", 0.0)),
        reverse=True,
    )[:15]

    state["selected_articles"] = selected
    state.setdefault("metadata", {})["score_stats"] = score_stats
    state["summary"] = (
        f"Fetched {len(state.get('raw_articles', []))} items, "
        f"kept {len(state.get('clean_articles', []))} after dedup, "
        f"selected {len(selected)} final newsletter items."
    )
    logger.info("Scoring completed | score_stats=%s", score_stats)
    return state


def create_newsletter(state: AgentState) -> AgentState:
    selected = state.get("selected_articles", [])
    enriched_selected = enrich_articles_with_content(
        selected,
        max_articles=int(os.getenv("ARTICLE_FETCH_MAX", "12")),
    )

    analyzed_selected, analysis_meta = analyze_articles_with_llm(
        records=enriched_selected,
        query=state.get("query", ""),
        date_from=state.get("date_from"),
        date_to=state.get("date_to"),
        max_articles=int(os.getenv("LLM_ANALYSIS_MAX", "12")),
    )
    analyzed_selected = sorted(
        analyzed_selected,
        key=lambda r: (
            r.get("final_rank_score", 0.0),
            r.get("fmcg_relevance_score", 0.0),
            r.get("credibility_score", 0.0),
        ),
        reverse=True,
    )
    state["summary"] = (
        f"Fetched {len(state.get('raw_articles', []))} items, "
        f"kept {len(state.get('clean_articles', []))} after dedup, "
        f"verified {len(analyzed_selected)} current deal items for newsletter output."
    )
    if analysis_meta.get("filter_stats"):
        fs = analysis_meta.get("filter_stats", {})
        state.setdefault("warnings", []).append(
            "Verification filter: "
            f"kept={fs.get('kept', 0)} dropped_stale={fs.get('dropped_stale', 0)} "
            f"dropped_not_deal={fs.get('dropped_not_deal', 0)} dropped_unknown_type={fs.get('dropped_unknown_type', 0)}"
        )

    state["selected_articles"] = analyzed_selected
    state.setdefault("metadata", {})["llm_article_analysis"] = analysis_meta
    if analysis_meta.get("llm_attempted") and not analysis_meta.get("llm_used"):
        state.setdefault("warnings", []).append(
            f"LLM article analysis not used: {analysis_meta.get('reason', 'unknown')}"
        )

    newsletter_markdown, llm_meta = build_newsletter(
        records=analyzed_selected,
        query=state.get("query", ""),
        date_from=state.get("date_from"),
        date_to=state.get("date_to"),
    )
    state["newsletter_markdown"] = newsletter_markdown
    state.setdefault("metadata", {})["llm"] = llm_meta
    if not llm_meta.get("llm_used", False):
        state.setdefault("warnings", []).append(
            f"LLM refinement not used: {llm_meta.get('reason', 'unknown')}"
        )
    logger.info("Newsletter generated | llm_meta=%s", llm_meta)
    return state


def export_newsletter(state: AgentState) -> AgentState:
    output_dir = os.getenv("OUTPUT_DIR", "outputs")
    artifacts = export_outputs(
        run_id=state.get("run_id", "run"),
        markdown_text=state.get("newsletter_markdown", ""),
        raw_articles=state.get("raw_articles", []),
        selected_articles=state.get("selected_articles", []),
        base_output_dir=output_dir,
    )
    state["artifacts"] = artifacts
    logger.info("Artifacts exported | paths=%s", artifacts)
    return state


def build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("ingest_news", ingest_news)
    graph.add_node("dedup_news", dedup_news)
    graph.add_node("score_news", score_news)
    graph.add_node("create_newsletter", create_newsletter)
    graph.add_node("export_newsletter", export_newsletter)

    graph.set_entry_point("ingest_news")
    graph.add_edge("ingest_news", "dedup_news")
    graph.add_edge("dedup_news", "score_news")
    graph.add_edge("score_news", "create_newsletter")
    graph.add_edge("create_newsletter", "export_newsletter")
    graph.add_edge("export_newsletter", END)

    return graph.compile()
