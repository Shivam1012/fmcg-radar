from __future__ import annotations

import os
import re
from typing import Dict, List

import requests
from bs4 import BeautifulSoup


def _clean_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _extract_main_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")

    # Prefer article paragraphs when available, then fallback to page paragraphs.
    article = soup.find("article")
    candidates = article.find_all("p") if article else []
    if not candidates:
        candidates = soup.find_all("p")

    chunks: List[str] = []
    for p in candidates:
        text = _clean_text(p.get_text(" ", strip=True))
        if len(text) >= 40:
            chunks.append(text)

    return "\n".join(chunks)


def _extract_key_points(text: str, max_points: int = 3) -> List[str]:
    if not text:
        return []
    sentences = re.split(r"(?<=[.!?])\s+", text)
    out: List[str] = []
    for sentence in sentences:
        cleaned = _clean_text(sentence)
        if 40 <= len(cleaned) <= 280:
            out.append(cleaned)
        if len(out) >= max_points:
            break
    return out


def enrich_articles_with_content(rows: List[Dict], max_articles: int = 8) -> List[Dict]:
    timeout_sec = int(os.getenv("ARTICLE_FETCH_TIMEOUT_SEC", "5"))
    max_chars = int(os.getenv("ARTICLE_MAX_CHARS", "3500"))

    enriched: List[Dict] = []
    for idx, row in enumerate(rows):
        rec = dict(row)

        if idx >= max_articles:
            rec["full_text"] = rec.get("full_text", "")
            rec["key_points"] = rec.get("key_points", [])
            enriched.append(rec)
            continue

        url = rec.get("url", "")
        snippet = rec.get("snippet", "")
        try:
            response = requests.get(
                url,
                timeout=timeout_sec,
                headers={"User-Agent": "Mozilla/5.0 (compatible; FMCG-Radar/1.0)"},
            )
            response.raise_for_status()
            body = _extract_main_text(response.text)
            body = body[:max_chars]
            rec["full_text"] = body
            rec["key_points"] = _extract_key_points(body or snippet)
            rec["content_status"] = "fetched"
        except Exception:
            rec["full_text"] = ""
            rec["key_points"] = _extract_key_points(snippet)
            rec["content_status"] = "snippet_fallback"

        enriched.append(rec)

    return enriched
