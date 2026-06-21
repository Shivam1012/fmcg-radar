from __future__ import annotations

import os
import uuid
from datetime import date
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel, Field

from backend.agent.graph import build_graph
from backend.logger import get_logger

load_dotenv()
logger = get_logger(__name__)


class NewsletterRequest(BaseModel):
    query: str = Field(..., min_length=3)
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    regions: Optional[List[str]] = None
    max_items: int = Field(default=30, ge=5, le=100)


class NewsletterResponse(BaseModel):
    run_id: str
    summary: str
    selected_items: List[Dict[str, Any]]
    file_links: Dict[str, str]
    metadata: Dict[str, Any] = {}
    warnings: List[str] = []
    errors: List[str] = []


def _normalize_request(payload: NewsletterRequest) -> Dict[str, Any]:
    today = date.today().isoformat()
    return {
        "run_id": str(uuid.uuid4()),
        "query": payload.query.strip(),
        "date_from": payload.date_from,
        "date_to": payload.date_to or today,
        "regions": payload.regions or [],
        "max_items": payload.max_items,
        "warnings": [],
        "errors": [],
        "metadata": {
            "app_env": os.getenv("APP_ENV", "dev"),
        },
    }


def run_newsletter(payload: NewsletterRequest) -> NewsletterResponse:
    logger.info(
        "Run requested | query=%s date_from=%s date_to=%s max_items=%s",
        payload.query,
        payload.date_from,
        payload.date_to,
        payload.max_items,
    )
    graph = build_graph()
    result = graph.invoke(_normalize_request(payload))
    logger.info(
        "Run completed | selected=%s warnings=%s errors=%s",
        len(result.get("selected_articles", [])),
        len(result.get("warnings", [])),
        len(result.get("errors", [])),
    )
    return NewsletterResponse(
        run_id=result.get("run_id", ""),
        summary=result.get("summary", ""),
        selected_items=result.get("selected_articles", []),
        file_links=result.get("artifacts", {}),
        metadata=result.get("metadata", {}),
        warnings=result.get("warnings", []),
        errors=result.get("errors", []),
    )


app = FastAPI(title="FMCG Radar API", version="0.1.0")


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/run-newsletter", response_model=NewsletterResponse)
def run_newsletter_endpoint(payload: NewsletterRequest) -> NewsletterResponse:
    return run_newsletter(payload)
