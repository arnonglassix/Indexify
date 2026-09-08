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


@router.post("/v1/admin/ai/pre-crawl-probe")
def pre_crawl_probe_site(request: Request, payload: PreCrawlProbePayload):
    """Probes the target site, detects login/pagination/links, and generates an optimized AI recipe with Gemini 3.7 Flash."""
    try:
        public_address(payload.url)
        if payload.auth_config and payload.auth_config.login_url:
            public_address(payload.auth_config.login_url)
        recipe = ai_crawler_service.probe_and_calibrate_site(
            url=payload.url,
            vendor_name=payload.vendor_name,
            domain_hint=payload.domain_type,
            auth_config=payload.auth_config,
            gemini_api_key=payload.gemini_api_key,
            company_id=request.state.company_id or None,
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

    updated = False
    for v in all_vendors:
        if v.get("name", "").lower() == target_name.lower():
            v["start_urls"] = [payload.target_url]
            v["use_playwright"] = recipe.stealth_settings.get("force_playwright", False)
            if recipe.product_link_patterns:
                v["product_keywords"] = recipe.product_link_patterns
            if recipe.extraction_selectors:
                v["custom_selectors"] = recipe.extraction_selectors
            v["domain_type"] = recipe.domain_type
            v["recipe"] = recipe.model_dump() if hasattr(recipe, "model_dump") else recipe
            updated = True
            break

    if not updated:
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


# ===== MULTI-PROVIDER AI GATEWAY & COMPANY MODEL SELECTION =====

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
