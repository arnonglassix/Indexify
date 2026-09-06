"""Schemas for Multi-Provider AI Gateway & Model Selection (Gemini 3.8 Flash, Claude, GPT)."""

import enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class AiProvider(str, enum.Enum):
    GEMINI = "gemini"
    CLAUDE = "claude"
    OPENAI = "openai"


class AiModelOption(BaseModel):
    model_id: str
    provider: AiProvider
    name: str
    badge: str
    description: str
    recommended: bool = False


class CompanyAiConfig(BaseModel):
    company_id: str
    provider: AiProvider = AiProvider.GEMINI
    model: str = "gemini-3.8-flash"
    api_key: Optional[str] = None  # None means use system default key
    has_custom_key: bool = False
    updated_at: int = 0


class CompanyAiConfigSaveRequest(BaseModel):
    provider: AiProvider = AiProvider.GEMINI
    model: str = "gemini-3.8-flash"
    api_key: Optional[str] = None


class AiTestConnectionRequest(BaseModel):
    provider: AiProvider
    model: str
    api_key: Optional[str] = None
    company_id: Optional[str] = None


class AiTestConnectionResponse(BaseModel):
    ok: bool
    provider: str
    model: str
    latency_ms: float = 0.0
    message: str = ""
    error: Optional[str] = None
