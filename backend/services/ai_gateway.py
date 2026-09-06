"""Multi-Provider AI Gateway Service supporting Gemini (including 3.8 Flash), Claude, and GPT."""

import json
import logging
import os
import threading
import time
from typing import Any, Dict, List, Optional
import httpx

from ..core.config import settings
from ..schemas.ai import (
    AiModelOption,
    AiProvider,
    AiTestConnectionResponse,
    CompanyAiConfig,
    CompanyAiConfigSaveRequest,
)

logger = logging.getLogger("holycow.ai_gateway")

# Curated catalog of the latest high-performance models
AVAILABLE_MODELS: List[AiModelOption] = [
    # Google Gemini Models
    AiModelOption(
        model_id="gemini-3.8-flash",
        provider=AiProvider.GEMINI,
        name="Gemini 3.8 Flash",
        badge="✨ Latest 2026/2028",
        description="The newest high-speed Gemini flagship. Exceptional DOM parsing and real-time structured data extraction.",
        recommended=True,
    ),
    AiModelOption(
        model_id="gemini-3.7-flash",
        provider=AiProvider.GEMINI,
        name="Gemini 3.7 Flash",
        badge="🧠 Hybrid Reasoning",
        description="High speed with integrated thinking tokens for complex catalog schema inference.",
        recommended=False,
    ),
    AiModelOption(
        model_id="gemini-2.5-pro",
        provider=AiProvider.GEMINI,
        name="Gemini 2.5 Pro",
        badge="🔬 Deep Context",
        description="Massive context window ideal for whole-catalog analysis and deep technical specifications.",
        recommended=False,
    ),
    AiModelOption(
        model_id="gemini-2.5-flash",
        provider=AiProvider.GEMINI,
        name="Gemini 2.5 Flash",
        badge="⚡ Fast & Efficient",
        description="Fast and lightweight model for high-throughput product page crawling.",
        recommended=False,
    ),
    # Anthropic Claude Models
    AiModelOption(
        model_id="claude-3-7-sonnet",
        provider=AiProvider.CLAUDE,
        name="Claude 3.7 Sonnet",
        badge="🎭 Hybrid Thinking",
        description="State-of-the-art reasoning, code extraction, and complex XPath selector generation.",
        recommended=False,
    ),
    AiModelOption(
        model_id="claude-3-5-sonnet",
        provider=AiProvider.CLAUDE,
        name="Claude 3.5 Sonnet",
        badge="🌟 Top Accuracy",
        description="Industry-leading precision in vision and structured document extraction.",
        recommended=False,
    ),
    AiModelOption(
        model_id="claude-3-5-haiku",
        provider=AiProvider.CLAUDE,
        name="Claude 3.5 Haiku",
        badge="⚡ Ultra Fast",
        description="Instantaneous responses for rapid catalog paging and title parsing.",
        recommended=False,
    ),
    # OpenAI GPT Models
    AiModelOption(
        model_id="gpt-4o",
        provider=AiProvider.OPENAI,
        name="GPT-4o (Omni)",
        badge="🌐 Flagship Omni",
        description="Multimodal intelligence for high-accuracy product specs and description enhancement.",
        recommended=False,
    ),
    AiModelOption(
        model_id="gpt-4o-mini",
        provider=AiProvider.OPENAI,
        name="GPT-4o Mini",
        badge="🚀 Cost-Efficient",
        description="Affordable and fast for batch crawling millions of SKU pages.",
        recommended=False,
    ),
    AiModelOption(
        model_id="o3-mini",
        provider=AiProvider.OPENAI,
        name="o3-mini",
        badge="🧠 STEM Reasoning",
        description="STEM reasoning model designed for complex industrial product attributes.",
        recommended=False,
    ),
]


class AiGatewayService:
    def __init__(self, base_dir: str = "") -> None:
        self.base_dir = base_dir or os.path.join(str(settings.STATE_ROOT), "companies_ai")
        os.makedirs(self.base_dir, exist_ok=True)
        self._lock = threading.Lock()
        self._cache: Dict[str, CompanyAiConfig] = {}

    def get_available_models(self) -> List[AiModelOption]:
        """Returns the list of all available AI models across Gemini, Claude, and GPT."""
        return AVAILABLE_MODELS

    def _get_tenant_file(self, company_id: str) -> str:
        cid = str(company_id or "").strip().lower()
        return os.path.join(self.base_dir, f"{cid}_ai.json")

    def get_company_ai_config(self, company_id: str) -> CompanyAiConfig:
        cid = str(company_id or "").strip().lower()
        if not cid:
            return CompanyAiConfig(company_id="")

        with self._lock:
            if cid in self._cache:
                return self._cache[cid]

            file_path = self._get_tenant_file(cid)
            if os.path.exists(file_path):
                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        cfg = CompanyAiConfig(
                            company_id=cid,
                            provider=AiProvider(data.get("provider", "gemini")),
                            model=data.get("model", "gemini-3.8-flash"),
                            api_key=data.get("api_key"),
                            has_custom_key=bool(data.get("api_key")),
                            updated_at=data.get("updated_at", 0),
                        )
                        self._cache[cid] = cfg
                        return cfg
                except Exception as exc:
                    logger.error("Failed loading AI config for %s: %s", cid, exc)

            # Default configuration: Gemini 3.8 Flash
            default_cfg = CompanyAiConfig(
                company_id=cid,
                provider=AiProvider.GEMINI,
                model="gemini-3.8-flash",
                api_key=None,
                has_custom_key=False,
                updated_at=int(time.time()),
            )
            self._cache[cid] = default_cfg
            return default_cfg

    def save_company_ai_config(self, company_id: str, payload: CompanyAiConfigSaveRequest) -> CompanyAiConfig:
        cid = str(company_id or "").strip().lower()
        if not cid:
            raise ValueError("company_id is required")

        with self._lock:
            now = int(time.time())
            custom_key = payload.api_key.strip() if payload.api_key else None
            cfg = CompanyAiConfig(
                company_id=cid,
                provider=payload.provider,
                model=payload.model,
                api_key=custom_key,
                has_custom_key=bool(custom_key),
                updated_at=now,
            )
            file_path = self._get_tenant_file(cid)
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "company_id": cid,
                        "provider": cfg.provider.value,
                        "model": cfg.model,
                        "api_key": cfg.api_key,
                        "updated_at": now,
                    },
                    f,
                    indent=2,
                )
            self._cache[cid] = cfg
            return cfg

    def resolve_api_key(self, provider: AiProvider, custom_key: Optional[str] = None) -> str:
        """Resolves the API key: custom key first, then provider system environment variable."""
        if custom_key and custom_key.strip():
            return custom_key.strip()

        if provider == AiProvider.GEMINI:
            settings.load_ai_config()
            return settings.GEMINI_API_KEY or os.environ.get("GEMINI_API_KEY", "")
        elif provider == AiProvider.CLAUDE:
            return os.environ.get("ANTHROPIC_API_KEY", "")
        elif provider == AiProvider.OPENAI:
            return os.environ.get("OPENAI_API_KEY", "")
        return ""

    def test_connection(
        self,
        provider: AiProvider,
        model: str,
        api_key: Optional[str] = None,
        company_id: Optional[str] = None,
    ) -> AiTestConnectionResponse:
        """Tests the connectivity and latency to the specified AI model."""
        key = (api_key or "").strip()
        if not key and company_id:
            cfg = self.get_company_ai_config(company_id)
            if cfg.api_key:
                key = cfg.api_key

        key = self.resolve_api_key(provider, key)
        if not key:
            return AiTestConnectionResponse(
                ok=False,
                provider=provider.value,
                model=model,
                error=f"No API key configured for {provider.value.upper()}.",
            )

        start = time.time()
        try:
            if provider == AiProvider.GEMINI:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
                body = {"contents": [{"parts": [{"text": "Answer in 3 words: HOLYCOW AI connected."}]}]}
                with httpx.Client(timeout=10.0) as client:
                    resp = client.post(url, json=body)
                    latency = round((time.time() - start) * 1000, 1)
                    if resp.status_code == 200:
                        return AiTestConnectionResponse(
                            ok=True,
                            provider=provider.value,
                            model=model,
                            latency_ms=latency,
                            message=f"Successfully connected to Google {model} ({latency}ms)!",
                        )
                    else:
                        err = resp.json().get("error", {}).get("message", resp.text)
                        return AiTestConnectionResponse(
                            ok=False,
                            provider=provider.value,
                            model=model,
                            latency_ms=latency,
                            error=f"Google API Error ({resp.status_code}): {err}",
                        )

            elif provider == AiProvider.CLAUDE:
                url = "https://api.anthropic.com/v1/messages"
                headers = {
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                }
                body = {
                    "model": model,
                    "max_tokens": 20,
                    "messages": [{"role": "user", "content": "Ping: Answer in 3 words: HOLYCOW Claude ready."}],
                }
                with httpx.Client(timeout=10.0) as client:
                    resp = client.post(url, headers=headers, json=body)
                    latency = round((time.time() - start) * 1000, 1)
                    if resp.status_code == 200:
                        return AiTestConnectionResponse(
                            ok=True,
                            provider=provider.value,
                            model=model,
                            latency_ms=latency,
                            message=f"Successfully connected to Anthropic {model} ({latency}ms)!",
                        )
                    else:
                        err = resp.json().get("error", {}).get("message", resp.text)
                        return AiTestConnectionResponse(
                            ok=False,
                            provider=provider.value,
                            model=model,
                            latency_ms=latency,
                            error=f"Anthropic API Error ({resp.status_code}): {err}",
                        )

            elif provider == AiProvider.OPENAI:
                url = "https://api.openai.com/v1/chat/completions"
                headers = {
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                }
                body = {
                    "model": model,
                    "max_tokens": 20,
                    "messages": [{"role": "user", "content": "Ping: Answer in 3 words: HOLYCOW GPT ready."}],
                }
                with httpx.Client(timeout=10.0) as client:
                    resp = client.post(url, headers=headers, json=body)
                    latency = round((time.time() - start) * 1000, 1)
                    if resp.status_code == 200:
                        return AiTestConnectionResponse(
                            ok=True,
                            provider=provider.value,
                            model=model,
                            latency_ms=latency,
                            message=f"Successfully connected to OpenAI {model} ({latency}ms)!",
                        )
                    else:
                        err = resp.json().get("error", {}).get("message", resp.text)
                        return AiTestConnectionResponse(
                            ok=False,
                            provider=provider.value,
                            model=model,
                            latency_ms=latency,
                            error=f"OpenAI API Error ({resp.status_code}): {err}",
                        )

        except Exception as exc:
            latency = round((time.time() - start) * 1000, 1)
            return AiTestConnectionResponse(
                ok=False,
                provider=provider.value,
                model=model,
                latency_ms=latency,
                error=f"Connection failure: {str(exc)}",
            )

        return AiTestConnectionResponse(ok=False, provider=provider.value, model=model, error="Unsupported provider")


ai_gateway = AiGatewayService()
