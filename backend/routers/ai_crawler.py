"""AI-assisted adaptive crawler & Gemini auto-healing router."""

import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
import requests
from bs4 import BeautifulSoup

from ..core.config import settings
from ..core.http_safety import public_http_get, public_address, UnsafeURL
from ..services.gemini_service import gemini_service
from ..services.vendor_service import vendor_service
from ..services.ai_crawler_service import ai_crawler_service, AuthConfig, SiteCalibrationRecipe
from ..services.ai_gateway import ai_gateway
from ..services.chat_simulator import generate_reply
from ..mcp.tools import execute_mcp_tool
from ..services.catalog_storage import publication_pending
from ..core.database import db_manager
from ..schemas.ai import (
    AiModelOption,
    CompanyAiConfig,
    CompanyAiConfigSaveRequest,
    AiTestConnectionRequest,
    AiTestConnectionResponse,
)

logger = logging.getLogger("holycow.ai_crawler_router")
router = APIRouter(tags=["AI Smart Crawler & Gemini"])


class AiConfigPayload(BaseModel):
    gemini_api_key: str
    gemini_model: str = "gemini-3.8-flash"
    auto_heal_enabled: bool = True


class TestKeyPayload(BaseModel):
    gemini_api_key: Optional[str] = None
    gemini_model: Optional[str] = None


class PreCrawlProbePayload(BaseModel):
    url: str
    vendor_name: str
    domain_type: Optional[str] = None
    auth_config: Optional[AuthConfig] = None
    gemini_api_key: Optional[str] = None
    # "content" or "catalog" for an index that is not saved yet; an existing index's
    # own kind is used otherwise.
    kind: Optional[str] = None


class TestLoginPayload(BaseModel):
    vendor_name: str = "custom"
    auth_config: AuthConfig


class ApplyRecipePayload(BaseModel):
    vendor_name: str
    target_url: str
    recipe: SiteCalibrationRecipe
    company_id: Optional[str] = None


class DiagnoseUrlPayload(BaseModel):
    vendor_name: str
    url: str
    use_playwright: bool = False
    gemini_api_key: Optional[str] = None
    company_id: Optional[str] = None


class ApplyHealPayload(BaseModel):
    vendor_name: str
    start_urls: Optional[List[str]] = None
    use_playwright: Optional[bool] = None
    product_keywords: Optional[List[str]] = None
    custom_selectors: Optional[Dict[str, str]] = None
    company_id: Optional[str] = None


@router.get("/v1/admin/ai/config")
def get_ai_config():
    cfg = settings.load_ai_config()
    key = cfg.get("gemini_api_key", "")
    masked_key = f"{key[:6]}...{key[-4:]}" if len(key) > 10 else ("***" if key else "")
    return {
        "ok": True,
        "is_configured": bool(key),
        "masked_key": masked_key,
        "gemini_model": cfg.get("gemini_model", "gemini-3.8-flash"),
        "auto_heal_enabled": cfg.get("auto_heal_enabled", True),
    }


@router.post("/v1/admin/ai/config")
def save_ai_config(payload: AiConfigPayload):
    settings.save_ai_config(
        key=payload.gemini_api_key,
        model=payload.gemini_model,
        auto_heal=payload.auto_heal_enabled,
    )
    return {"ok": True, "message": "Gemini AI settings saved successfully"}


@router.post("/v1/admin/ai/test-key")
def test_gemini_key(payload: Optional[TestKeyPayload] = None):
    key = payload.gemini_api_key if payload else None
    model = payload.gemini_model if payload else None
    res = gemini_service.test_api_key(api_key=key, model=model)
    return res


@router.post("/v1/admin/ai/diagnose-url")
def diagnose_url_with_gemini(payload: DiagnoseUrlPayload):
    url = payload.url.strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Invalid URL scheme. Must start with http:// or https://")

    # Fetch live HTML
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,he;q=0.8",
    }

    try:
        resp = public_http_get(url, headers=headers, timeout=18)
        html = resp.text
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to fetch {url}: {exc}")

    # Extract sample links from HTML
    soup = BeautifulSoup(html, "html.parser")
    sample_links = [a.get("href") for a in soup.find_all("a", href=True) if a.get("href")]

    # Run diagnosis through Gemini
    res = gemini_service.diagnose_and_heal_vendor(
        vendor_name=payload.vendor_name,
        target_url=url,
        raw_html=html,
        sample_links=sample_links,
        api_key=payload.gemini_api_key,
    )

    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Diagnosis failed"))

    return res


@router.post("/v1/admin/ai/heal-vendor")
def apply_healed_vendor_rules(request: Request, payload: ApplyHealPayload):
    """Save the AI-generated rules into the company index (or global templates)."""
    payload.company_id = request.state.company_id or None
    all_vendors = (
        vendor_service.get_company_vendors(payload.company_id)
        if payload.company_id
        else vendor_service.get_all_vendors()
    )
    target_name = payload.vendor_name.strip()

    updated = False
    for v in all_vendors:
        if v.get("name", "").lower() == target_name.lower():
            if payload.start_urls:
                v["start_urls"] = payload.start_urls
            if payload.use_playwright is not None:
                v["use_playwright"] = payload.use_playwright
            if payload.product_keywords:
                v["product_keywords"] = payload.product_keywords
            if payload.custom_selectors:
                v["custom_selectors"] = payload.custom_selectors
            updated = True
            break

    if not updated:
        # Add new vendor entry
        new_entry = {
            "name": target_name,
            "start_urls": payload.start_urls or [],
            "allowed_hosts": [],
            "use_playwright": payload.use_playwright or False,
            "product_keywords": payload.product_keywords or ["/products/", "/item/"],
            "custom_selectors": payload.custom_selectors or {},
        }
        all_vendors.append(new_entry)

    try:
        if payload.company_id:
            vendor_service.save_company_vendors(payload.company_id, all_vendors)
            saved_msg = f"Healed rules applied for '{target_name}' in company {payload.company_id}"
        else:
            vendor_service.save_vendors(all_vendors)
            saved_msg = f"Healed rules permanently applied for vendor '{target_name}' in state/vendors.json"
        return {
            "ok": True,
            "message": saved_msg,
            "vendor_name": target_name,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed saving healed config: {exc}")


def _company_index(company_id: Optional[str], name: str) -> Optional[Dict[str, Any]]:
    if not company_id:
        return None
    from ..services.index_service import index_service
    wanted = str(name or "").strip().lower()
    return next((row for row in index_service.get_indexes(company_id) if row["name"].lower() == wanted), None)


@router.post("/v1/admin/ai/pre-crawl-probe")
def pre_crawl_probe_site(request: Request, payload: PreCrawlProbePayload):
    """Probes the target site, detects login/pagination/links, and generates an optimized AI recipe with Gemini 3.7 Flash."""
    try:
        public_address(payload.url)
        if payload.auth_config and payload.auth_config.login_url:
            public_address(payload.auth_config.login_url)
        company_id = request.state.company_id or None
        index = _company_index(company_id, payload.vendor_name)
        recipe = ai_crawler_service.probe_and_calibrate_site(
            url=payload.url,
            vendor_name=payload.vendor_name,
            domain_hint=payload.domain_type,
            auth_config=payload.auth_config,
            gemini_api_key=payload.gemini_api_key,
            company_id=company_id,
            kind=payload.kind,
            index=index,
        )
        return {"ok": True, "recipe": recipe.model_dump()}
    except UnsafeURL as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Pre-crawl probe error on %s: %s", payload.url, exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"AI Probing failed: {exc}")


@router.post("/v1/admin/ai/test-login")
def execute_test_site_login(payload: TestLoginPayload):
    """Tests automated form login on a password-protected site and stores session cookies."""
    res = ai_crawler_service.auth_manager.execute_login(
        auth=payload.auth_config,
        vendor_name=payload.vendor_name,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("message", "Authentication failed"))
    return res


@router.post("/v1/admin/ai/apply-recipe")
def apply_site_recipe(request: Request, payload: ApplyRecipePayload):
    """Saves the AI-calibrated recipe directly into the vendor profile in vendors.yaml/state."""
    payload.company_id = request.state.company_id or None
    all_vendors = (
        vendor_service.get_company_vendors(payload.company_id)
        if payload.company_id
        else vendor_service.get_all_vendors()
    )
    target_name = payload.vendor_name.strip()
    recipe = payload.recipe

    from ..services.content_calibration import apply_content_plan
    from pipeline.crawler.politeness import POLITE_FIELDS

    updated = False
    for position, v in enumerate(all_vendors):
        if v.get("name", "").lower() == target_name.lower():
            if recipe.content_plan is not None or v.get("kind") == "content":
                # A content source takes the crawl plan and keeps its catalog fields
                # untouched: writing product patterns into it was the old behaviour.
                v["start_urls"] = [payload.target_url]
                if recipe.content_plan is not None:
                    v = apply_content_plan(v, recipe.content_plan)
                v["recipe"] = recipe.model_dump()
                all_vendors[position] = v
                updated = True
                break
            v["start_urls"] = [payload.target_url]
            v["use_playwright"] = recipe.stealth_settings.get("force_playwright", False)
            v.update({field: recipe.stealth_settings[field] for field in POLITE_FIELDS if field in recipe.stealth_settings})
            if recipe.product_link_patterns:
                v["product_keywords"] = recipe.product_link_patterns
            if recipe.extraction_selectors:
                v["custom_selectors"] = recipe.extraction_selectors
            v["domain_type"] = recipe.domain_type
            v["recipe"] = recipe.model_dump() if hasattr(recipe, "model_dump") else recipe
            updated = True
            break

    if not updated and recipe.content_plan is not None:
        all_vendors.append(apply_content_plan({
            "name": target_name,
            "start_urls": [payload.target_url],
            "allowed_hosts": [],
            "recipe": recipe.model_dump(),
        }, recipe.content_plan))
    elif not updated:
        new_entry = {
            "name": target_name,
            "start_urls": [payload.target_url],
            "allowed_hosts": [],
            "use_playwright": recipe.stealth_settings.get("force_playwright", False),
            "product_keywords": recipe.product_link_patterns or ["/product/", "/item/"],
            "custom_selectors": recipe.extraction_selectors or {},
            "domain_type": recipe.domain_type,
            "recipe": recipe.model_dump() if hasattr(recipe, "model_dump") else recipe,
        }
        new_entry.update({field: recipe.stealth_settings[field] for field in POLITE_FIELDS if field in recipe.stealth_settings})
        all_vendors.append(new_entry)

    try:
        if payload.company_id:
            vendor_service.save_company_vendors(payload.company_id, all_vendors)
        else:
            vendor_service.save_vendors(all_vendors)
        return {
            "ok": True,
            "message": f"Recipe applied and saved permanently for '{target_name}'",
            "vendor_name": target_name,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed saving recipe: {exc}")


class CalibratePayload(BaseModel):
    vendor_name: str
    url: Optional[str] = None
    kind: Optional[str] = None
    # What the operator says the last crawl missed, in their own words.
    note: Optional[str] = Field(default=None, max_length=2000)
    domain_type: Optional[str] = None
    gemini_api_key: Optional[str] = None


@router.post("/v1/admin/ai/calibrate")
def calibrate_index(request: Request, payload: CalibratePayload):
    """Calibrate an index or content source -- optionally from a note on what the last
    crawl missed -- and save the result immediately."""
    company_id = request.state.company_id or None
    if not company_id:
        raise HTTPException(status_code=400, detail="Open a company to calibrate its indexes")
    name = payload.vendor_name.strip()
    index = _company_index(company_id, name)
    url = (payload.url or ((index or {}).get("start_urls") or [""])[0] or "").strip()
    if not name or not url:
        raise HTTPException(status_code=400, detail="An index name and a start URL are required")
    try:
        public_address(url)
        recipe = ai_crawler_service.probe_and_calibrate_site(
            url=url, vendor_name=name, domain_hint=payload.domain_type, gemini_api_key=payload.gemini_api_key,
            company_id=company_id, kind=payload.kind, index=index,
        )
    except UnsafeURL as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Calibration failed for %s/%s: %s", company_id, name, exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Calibration failed: {exc}")
    from ..services.calibration_preview import preview_calibrated_page
    try:
        preview = preview_calibrated_page(url, recipe, index)
    except Exception as exc:
        logger.warning("One-page calibration preview failed for %s/%s: %s", company_id, name, exc)
        preview = {"kind": "content" if recipe.content_plan is not None else "catalog",
                   "status": "error", "url": url, "reason": "preview_failed", "title": "",
                   "excerpt": "", "word_count": 0, "fields": {}}
    apply_site_recipe(request, ApplyRecipePayload(vendor_name=name, target_url=url, recipe=recipe, company_id=company_id))

    note_record = None
    if (payload.note or "").strip():
        from ..services.calibration_notes import calibrate_with_note
        rows = vendor_service.get_company_vendors(company_id)
        position = next((i for i, row in enumerate(rows) if str(row.get("name") or "").lower() == name.lower()), None)
        if position is None:
            raise HTTPException(status_code=500, detail="The calibrated index could not be found to attach the note")
        principal = getattr(request.state, "principal", None)
        author = str(getattr(principal, "email", "") or getattr(principal, "user_id", "") or getattr(principal, "role", "") or "")
        try:
            rows[position], note_record = calibrate_with_note(company_id, rows[position], payload.note or "", author=author)
            vendor_service.save_company_vendors(company_id, rows)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            logger.error("Calibration note failed for %s/%s: %s", company_id, name, exc, exc_info=True)
            raise HTTPException(status_code=500, detail=f"Could not apply the note: {exc}")

    summary = " · ".join(part for part in (recipe.ai_recommendations, (note_record or {}).get("explanation")) if part)
    return {"ok": True, "vendor_name": name, "recipe": recipe.model_dump(), "summary": summary,
            "preview": preview,
            "note": note_record, "index": _company_index(company_id, name)}


# ===== MULTI-PROVIDER AI GATEWAY & COMPANY MODEL SELECTION =====

class ChatTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    text: str = Field(max_length=3000)


class ChatSimulationPayload(BaseModel):
    history: List[ChatTurn] = Field(min_length=1, max_length=12)
    agent_prompt: str = Field(min_length=1, max_length=3000)
    sources: Optional[List[str]] = Field(default=None, max_length=50)


def _vector_search_ready(company_id: str) -> bool:
    return not publication_pending(settings.OUT_ROOT, company_id) and (db_manager.is_connected() or db_manager.connect())


@router.post("/v1/admin/companies/{company_id}/chat-simulation")
def simulate_company_chat(company_id: str, payload: ChatSimulationPayload):
    """Search tenant content and let the configured AI model ask or answer from evidence."""
    if payload.history[-1].role != "user":
        raise HTTPException(status_code=400, detail="The latest turn must be from the customer")
    if payload.sources is not None and (not payload.sources or any(not s.strip() or len(s) > 200 for s in payload.sources)):
        raise HTTPException(status_code=400, detail="Choose at least one valid source")
    if not _vector_search_ready(company_id):
        raise HTTPException(status_code=503, detail="Vector database is unavailable; the chat simulation cannot search company knowledge")
    user_turns = [turn.text.strip() for turn in payload.history if turn.role == "user" and turn.text.strip()]
    if not user_turns:
        raise HTTPException(status_code=400, detail="A customer question is required")
    query = user_turns[-1] if len(user_turns) == 1 else f"{user_turns[0]} {user_turns[-1]}"
    args: Dict[str, Any] = {"part_or_category": query[:3000], "company_id": company_id,
                            "_require_vector": True}
    if payload.sources is not None:
        args["sources"] = payload.sources
    try:
        finder = execute_mcp_tool("holycow_guided_finder", args)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Vector search is temporarily unavailable") from exc
    agent = generate_reply(company_id, payload.agent_prompt,
                           [turn.model_dump() for turn in payload.history], finder)
    return {"mcp_tool": "holycow_guided_finder", "mcp_arguments": args,
            "mcp_result": finder, "agent": agent}

@router.get("/v1/admin/ai/models", response_model=List[AiModelOption])
def list_ai_models():
    """Returns available AI models across Google Gemini (including 3.8 Flash), Anthropic Claude, and OpenAI GPT."""
    return ai_gateway.get_available_models()


@router.get("/v1/admin/companies/{company_id}/ai-config", response_model=CompanyAiConfig)
def get_company_ai_config(company_id: str):
    """Gets the active AI provider and model configuration for the specified company workspace."""
    return ai_gateway.get_company_ai_config(company_id)


@router.post("/v1/admin/companies/{company_id}/ai-config", response_model=CompanyAiConfig)
def save_company_ai_config(company_id: str, payload: CompanyAiConfigSaveRequest):
    """Saves the AI provider, model selection, and optional custom API key for the company workspace."""
    try:
        return ai_gateway.save_company_ai_config(company_id, payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/v1/admin/ai/test-connection", response_model=AiTestConnectionResponse)
def test_ai_connection(request: Request, payload: AiTestConnectionRequest):
    """Tests latency and connectivity to any selected model (Gemini 3.8 Flash, Claude, GPT)."""
    return ai_gateway.test_connection(
        provider=payload.provider,
        model=payload.model,
        api_key=payload.api_key,
        company_id=request.state.company_id or None,
    )
