"""One JSON answer from the company's configured AI model.

Used by the quality checks: the grader that scores an answer against its key facts,
and the writer that proposes test questions. The provider, model and key are the
company's own (ai_gateway); nothing here is sent anywhere else. Every failure --
no key, a provider error, output that is not the requested JSON -- returns None, so
a caller can fall back to what it can measure without AI.
"""

import json
import logging
from typing import Any, Optional

import httpx

from ..schemas.ai import AiProvider
from .ai_gateway import ai_gateway

logger = logging.getLogger("holycow.ai_text")


def available(company_id: str) -> bool:
    config = ai_gateway.get_company_ai_config(company_id)
    return bool(ai_gateway.resolve_api_key(config.provider, config.api_key))


def _parse(text: str) -> Any:
    cleaned = str(text or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else ""
        cleaned = cleaned.rsplit("```", 1)[0]
    return json.loads(cleaned.strip())


def complete_json(company_id: str, system: str, user: str, *, max_tokens: int = 800,
                  temperature: float = 0.2, timeout: float = 30.0) -> Optional[Any]:
    """The model's reply parsed as JSON, or None. `user` is data for the model; the
    system text must say so, since it can hold retrieved, untrusted content."""
    config = ai_gateway.get_company_ai_config(company_id)
    key = ai_gateway.resolve_api_key(config.provider, config.api_key)
    if not key:
        return None
    try:
        with httpx.Client(timeout=timeout) as client:
            if config.provider == AiProvider.GEMINI:
                response = client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{config.model}:generateContent",
                    headers={"x-goog-api-key": key},
                    json={"systemInstruction": {"parts": [{"text": system}]},
                          "contents": [{"role": "user", "parts": [{"text": user}]}],
                          "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature,
                                               "responseMimeType": "application/json"}},
                )
                response.raise_for_status()
                text = "".join(part.get("text", "") for candidate in response.json().get("candidates", [])[:1]
                               for part in candidate.get("content", {}).get("parts", []))
            elif config.provider == AiProvider.CLAUDE:
                response = client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                    json={"model": config.model, "max_tokens": max_tokens, "temperature": temperature,
                          "system": system, "messages": [{"role": "user", "content": user}]},
                )
                response.raise_for_status()
                text = "".join(part.get("text", "") for part in response.json().get("content", [])
                               if part.get("type") == "text")
            elif config.provider == AiProvider.OPENAI:
                response = client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}"},
                    json={"model": config.model, "max_tokens": max_tokens, "temperature": temperature,
                          "response_format": {"type": "json_object"},
                          "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                )
                response.raise_for_status()
                text = response.json()["choices"][0]["message"]["content"] or ""
            else:
                return None
        return _parse(text)
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError):
        # Provider errors can carry URLs or headers; log the kind only, never the text.
        logger.info("AI text request for %s failed", company_id)
        return None
