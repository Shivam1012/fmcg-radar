from __future__ import annotations

from typing import Any, Dict, List, Optional, TypedDict


class ArticleRecord(TypedDict, total=False):
    id: str
    query_id: str
    title: str
    url: str
    source_domain: str
    published_at: str
    snippet: str
    full_text: str
    companies_mentioned: List[str]
    deal_type: str
    regions: List[str]
    fmcg_relevance_score: float
    credibility_score: float
    dedup_cluster_id: str
    is_selected: bool
    key_points: List[str]
    content_status: str
    llm_keep: bool
    llm_relevance_score: float
    llm_credibility_score: float
    llm_deal_summary: str
    llm_why_it_matters: str
    llm_primary_fact: str
    llm_deal_type: str
    deal_status: str
    deal_event_date: str
    deal_value: str
    is_verified_deal: bool
    is_current_deal: bool
    editorial_summary: str
    editorial_why_it_matters: str
    editorial_primary_fact: str
    verification_reason: str
    final_rank_score: float


class AgentState(TypedDict, total=False):
    run_id: str
    query: str
    date_from: Optional[str]
    date_to: Optional[str]
    regions: List[str]
    max_items: int
    raw_articles: List[ArticleRecord]
    clean_articles: List[ArticleRecord]
    selected_articles: List[ArticleRecord]
    newsletter_markdown: str
    summary: str
    artifacts: Dict[str, str]
    warnings: List[str]
    errors: List[str]
    metadata: Dict[str, Any]
