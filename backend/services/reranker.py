"""Reranking: read the query and each candidate together before deciding order.

Hybrid retrieval scores a candidate two ways that never see the query and the text
side by side. The vector is a single point compressed from the whole chunk before
any query existed, so it has to guess in advance what will matter; the full-text
rank counts term overlap and cannot tell "how do I cancel" from "cancellation is not
possible". Both are good at *finding* the right handful of candidates out of
thousands and mediocre at ordering that handful.

So retrieval stays as it is and returns more than the caller asked for, and this
orders the shortlist by reading each candidate against the query.

It is deliberately advisory. Any failure -- no key, timeout, malformed answer, a
score for a candidate that does not exist -- leaves the original order untouched.
A search that returns slightly worse-ordered results is a far better outcome than
a search that returns an error.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..core.config import settings
from ..core.deadline import clip, enough_for

logger = logging.getLogger("holycow.reranker")

# Less than this left of the request's time budget and reranking is not attempted: the
# retrieval order is returned in time instead of a better order too late.
MIN_SECONDS = 1.0

# Enough of a candidate for a judgement without paying for whole articles.
SNIPPET_CHARS = 500
# Reranking a long tail costs more than it can repay: the tail is rarely the answer.
MAX_CANDIDATES = 20


def _candidate_text(row: Dict[str, Any]) -> str:
    name = str(row.get("product_name") or row.get("title") or "").strip()
    body = str(row.get("description") or row.get("product_description") or "").strip()
    heading = ""
    raw = row.get("raw_data")
    if isinstance(raw, dict):
        heading = str(raw.get("heading") or "").strip()
    parts = [part for part in (name, heading, body[:SNIPPET_CHARS]) if part]
    return " — ".join(parts)


def _parse_scores(payload: str, count: int) -> Dict[int, float]:
    """Reads {"scores": [{"i": 0, "score": 7}, ...]} defensively: the model may wrap
    it in a fence, invent indexes, or return them out of order."""
    cleaned = re.sub(r"^```(?:json)?\s*", "", str(payload).strip())
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    match = re.search(r"\{.*\}", cleaned, re.S)
    if match:
        cleaned = match.group(0)
    try:
        parsed = json.loads(cleaned)
    except ValueError:
        return {}
    entries = parsed.get("scores") if isinstance(parsed, dict) else None
    if not isinstance(entries, list):
        return {}
    scores: Dict[int, float] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        try:
            index = int(entry.get("i"))
            score = float(entry.get("score"))
        except (TypeError, ValueError):
            continue
        if 0 <= index < count:
            scores[index] = max(0.0, min(10.0, score))
    return scores


def rerank(query: str, candidates: Sequence[Dict[str, Any]]) -> Optional[List[int]]:
    """The order the candidates should be in, as indexes into `candidates`.
    None means "no opinion" and the caller keeps its own order."""
    query = str(query or "").strip()
    if not query or len(candidates) < 2:
        return None
    if not getattr(settings, "RERANK_ENABLED", True):
        return None
    if not enough_for(MIN_SECONDS):
        return None

    shortlist = list(candidates)[:MAX_CANDIDATES]
    try:
        from .gemini_service import gemini_service
    except Exception:
        return None
    key = gemini_service.get_api_key()
    if not key:
        return None

    listing = "\n".join(
        f"{index}. {_candidate_text(row)}" for index, row in enumerate(shortlist) if _candidate_text(row)
    )
    if not listing:
        return None

    prompt = (
        "Score how well each numbered item answers the user's question. "
        "The question and the items may be in Hebrew, English, or both.\n"
        "10 = directly answers it. 5 = related but does not answer it. "
        "0 = unrelated.\n"
        "Judge only the text shown. Do not invent items or indexes.\n"
        'Return ONLY JSON: {"scores": [{"i": <item number>, "score": <0-10>}]}\n\n'
        f"Question: {query}\n\nItems:\n{listing}"
    )
    try:
        import httpx
        model = settings.GEMINI_MODEL or "gemini-3.8-flash"
        endpoint = f"{gemini_service.base_url}/{model}:generateContent"
        with httpx.Client(timeout=clip(getattr(settings, "RERANK_TIMEOUT", 8.0), 0.5)) as client:
            response = client.post(
                endpoint,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    # Ordering is a judgement, not a reasoning task; thinking tokens
                    # would spend the budget before any output is produced.
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "temperature": 0.0,
                        "maxOutputTokens": 1024,
                        "thinkingConfig": {"thinkingBudget": 0},
                    },
                },
                headers={"x-goog-api-key": key},
            )
        if response.status_code != 200:
            logger.info("rerank unavailable (HTTP %s); keeping retrieval order", response.status_code)
            return None
        parts = ((response.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
        raw = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
    except Exception as exc:
        logger.info("rerank unavailable (%s); keeping retrieval order", exc)
        return None

    scores = _parse_scores(raw, len(shortlist))
    # A reply that scored almost nothing is not a usable opinion.
    if len(scores) < max(2, len(shortlist) // 2):
        return None

    # Retrieval rank breaks ties, so an unscored or equally-scored candidate keeps
    # the position hybrid search gave it rather than being shuffled arbitrarily.
    ranked: List[Tuple[float, int, int]] = [
        (-scores.get(index, 0.0), index, index) for index in range(len(shortlist))
    ]
    ranked.sort()
    order = [index for _, index, _ in ranked]
    order.extend(range(len(shortlist), len(candidates)))
    return order
