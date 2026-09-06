"""Tests for Multi-Provider AI Gateway & Model Selection (Gemini 3.8 Flash, Claude, GPT)."""

import pytest
import shutil
import tempfile
from backend.services.ai_gateway import AiGatewayService
from backend.schemas.ai import AiProvider, CompanyAiConfigSaveRequest


@pytest.fixture
def temp_ai_gateway():
    tmp_dir = tempfile.mkdtemp()
    svc = AiGatewayService(base_dir=tmp_dir)
    yield svc
    shutil.rmtree(tmp_dir, ignore_errors=True)


def test_list_available_models(temp_ai_gateway):
    models = temp_ai_gateway.get_available_models()
    assert len(models) >= 10

    # Ensure Gemini 3.8 Flash is present and marked as recommended
    gemini_38 = next((m for m in models if m.model_id == "gemini-3.8-flash"), None)
    assert gemini_38 is not None
    assert gemini_38.provider == AiProvider.GEMINI
    assert gemini_38.recommended is True

    # Ensure Claude and GPT models are also present
    claude_37 = next((m for m in models if m.model_id == "claude-3-7-sonnet"), None)
    assert claude_37 is not None
    assert claude_37.provider == AiProvider.CLAUDE

    gpt_4o = next((m for m in models if m.model_id == "gpt-4o"), None)
    assert gpt_4o is not None
    assert gpt_4o.provider == AiProvider.OPENAI


def test_company_ai_config_lifecycle(temp_ai_gateway):
    cid = "test_hospital_co"

    # Default should be Gemini 3.8 Flash
    initial = temp_ai_gateway.get_company_ai_config(cid)
    assert initial.company_id == cid
    assert initial.provider == AiProvider.GEMINI
    assert initial.model == "gemini-3.8-flash"
    assert initial.has_custom_key is False

    # Switch to Claude 3.7 Sonnet with custom key
    saved = temp_ai_gateway.save_company_ai_config(
        cid,
        CompanyAiConfigSaveRequest(
            provider=AiProvider.CLAUDE,
            model="claude-3-7-sonnet",
            api_key="sk-ant-test12345",
        ),
    )
    assert saved.provider == AiProvider.CLAUDE
    assert saved.model == "claude-3-7-sonnet"
    assert saved.has_custom_key is True

    # Reload from disk
    reloaded = temp_ai_gateway.get_company_ai_config(cid)
    assert reloaded.provider == AiProvider.CLAUDE
    assert reloaded.model == "claude-3-7-sonnet"
    assert reloaded.api_key == "sk-ant-test12345"
    assert reloaded.has_custom_key is True


def test_test_connection_without_key(temp_ai_gateway):
    res = temp_ai_gateway.test_connection(
        provider=AiProvider.CLAUDE,
        model="claude-3-7-sonnet",
        api_key="",
    )
    assert res.ok is False
    assert "No API key" in res.error
