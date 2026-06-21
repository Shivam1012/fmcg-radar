from __future__ import annotations

import hashlib
import re
from typing import Dict, List, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

try:
    import faiss  # type: ignore
except Exception:  # pragma: no cover
    faiss = None


def _normalize_text(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _canonical_url(url: str) -> str:
    parsed = urlparse(url)
    query_pairs = [(k, v) for k, v in parse_qsl(parsed.query) if not k.startswith("utm_")]
    clean_query = urlencode(query_pairs)
    return urlunparse((parsed.scheme, parsed.netloc.lower(), parsed.path, "", clean_query, ""))


def _title_hash(title: str) -> str:
    return hashlib.sha1(_normalize_text(title).encode("utf-8")).hexdigest()


def exact_dedup(records: List[Dict]) -> List[Dict]:
    seen_urls = set()
    seen_titles = set()
    output = []
    for rec in records:
        canon = _canonical_url(rec.get("url", ""))
        t_hash = _title_hash(rec.get("title", ""))
        if canon in seen_urls or t_hash in seen_titles:
            continue
        seen_urls.add(canon)
        seen_titles.add(t_hash)
        rec["url"] = canon
        output.append(rec)
    return output


def _token_vector(text: str, dim: int = 256) -> List[float]:
    vec = [0.0] * dim
    for token in _normalize_text(text).split():
        idx = int(hashlib.md5(token.encode("utf-8")).hexdigest(), 16) % dim
        vec[idx] += 1.0
    norm = sum(v * v for v in vec) ** 0.5
    if norm == 0:
        return vec
    return [v / norm for v in vec]


def near_dedup(records: List[Dict], threshold: float = 0.92) -> Tuple[List[Dict], int]:
    if len(records) < 2 or faiss is None:
        return records, 0

    vectors = [_token_vector((r.get("title", "") + " " + r.get("snippet", "")).strip()) for r in records]
    import numpy as np

    matrix = np.array(vectors, dtype="float32")
    faiss.normalize_L2(matrix)

    index = faiss.IndexFlatIP(matrix.shape[1])
    index.add(matrix)
    scores, neighbors = index.search(matrix, 2)

    keep = [True] * len(records)
    removed = 0
    for i in range(len(records)):
        sim = float(scores[i][1])
        j = int(neighbors[i][1])
        if sim >= threshold and i < j and keep[j]:
            keep[j] = False
            removed += 1

    return [rec for idx, rec in enumerate(records) if keep[idx]], removed


def deduplicate(records: List[Dict]) -> Tuple[List[Dict], Dict[str, int]]:
    stage1 = exact_dedup(records)
    stage2, near_removed = near_dedup(stage1)
    stats = {
        "input_count": len(records),
        "after_exact": len(stage1),
        "after_near": len(stage2),
        "near_removed": near_removed,
    }
    return stage2, stats
