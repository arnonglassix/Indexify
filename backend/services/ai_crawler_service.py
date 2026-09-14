"""AI-Driven Next-Gen Autonomous Web Crawler & Site Calibration Service.

Supports:
- Authenticated site crawling with form login & session state persistence.
- Pre-crawl AI site probing & auto-tuned extraction recipes with Gemini 3.7 Flash.
- Real-time DOM self-healing and AI structured schema extraction.
"""

import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from ..core.config import settings
from ..core.http_safety import public_address, public_http_get, public_http_request, install_browser_guard, UnsafeURL
from .gemini_service import gemini_service
from .vendor_service import vendor_service

logger = logging.getLogger("holycow.ai_crawler_service")


class AuthConfig(BaseModel):
    auth_mode: str = Field(default="form", description="form | basic | cookie_session | none")
    login_url: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None
    username_selector: Optional[str] = None
    password_selector: Optional[str] = None
    submit_selector: Optional[str] = None
    success_indicator: Optional[str] = None


class SiteCalibrationRecipe(BaseModel):
    vendor_name: str
    target_url: str
    domain_type: str = "general"  # medical_doctors | auto_parts | safety_industrial | ecommerce | general
    requires_auth: bool = False
    auth_config: Optional[AuthConfig] = None
    pagination_type: str = "query_param"  # next_button | query_param | infinite_scroll | none
    pagination_selector: Optional[str] = None
    pagination_pattern: Optional[str] = None
    product_link_patterns: List[str] = Field(default_factory=list)
    extraction_selectors: Dict[str, str] = Field(default_factory=dict)
    stealth_settings: Dict[str, Any] = Field(default_factory=dict)
    sample_extracted_record: Optional[Dict[str, Any]] = None
    ai_recommendations: str = ""
    # Set for a content source: crawl settings read from the site itself.
    content_plan: Optional[Dict[str, Any]] = None


class AuthSessionManager:
    """Manages persistent authenticated sessions and cookie state."""

    def __init__(self, sessions_dir: Optional[str] = None) -> None:
        self.sessions_dir = sessions_dir or os.path.join(str(settings.STATE_ROOT), "auth_sessions")
        os.makedirs(self.sessions_dir, exist_ok=True)

    def _session_file(self, vendor_name: str) -> str:
        clean = re.sub(r"[^\w\d_-]", "_", vendor_name.lower())
        return os.path.join(self.sessions_dir, f"{clean}_session.json")

    def save_session_state(self, vendor_name: str, cookies: Dict[str, str], headers: Optional[Dict[str, str]] = None) -> None:
        path = self._session_file(vendor_name)
        data = {
            "vendor_name": vendor_name,
            "updated_at": time.time(),
            "cookies": cookies,
            "headers": headers or {},
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def load_session_state(self, vendor_name: str) -> Optional[Dict[str, Any]]:
        path = self._session_file(vendor_name)
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            logger.warning("Failed to load session for %s: %s", vendor_name, exc)
            return None

    def execute_login(self, auth: AuthConfig, vendor_name: str = "custom") -> Dict[str, Any]:
        """Perform automated login using HTTP requests (and Playwright if available)."""
        if not auth.login_url or not auth.username:
            return {"ok": False, "message": "Missing login_url or username in auth config"}

        login_url = auth.login_url.strip()
        public_address(login_url)
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }

        # First attempt: Try Playwright for dynamic/JS-based login if installed
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, args=["--force-webrtc-ip-handling-policy=disable_non_proxied_udp"])
                context = browser.new_context(user_agent=headers["User-Agent"], service_workers="block")
                install_browser_guard(context)
                page = context.new_page()
                page.goto(login_url, wait_until="networkidle", timeout=30000)

                # Determine selectors
                u_sel = auth.username_selector or "input[name='username'], input[name='email'], input[name='user'], input[type='email'], input[type='text']"
                p_sel = auth.password_selector or "input[name='password'], input[name='pass'], input[type='password']"
                sub_sel = auth.submit_selector or "button[type='submit'], input[type='submit'], button:has-text('Login'), button:has-text('Sign in'), button:has-text('כניסה')"

                page.wait_for_selector(u_sel, timeout=10000)
                page.fill(u_sel, auth.username or "")
                page.fill(p_sel, auth.password or "")
                page.click(sub_sel)
                page.wait_for_load_state("networkidle", timeout=15000)

                # Collect cookies & storage
                cookies_list = context.cookies()
                cookies_dict = {c["name"]: c["value"] for c in cookies_list}
                final_url = page.url
                browser.close()

                # Validate
                if cookies_dict:
                    self.save_session_state(vendor_name, cookies_dict, headers)
                    return {
                        "ok": True,
                        "engine": "playwright",
                        "final_url": final_url,
                        "cookies_count": len(cookies_dict),
                        "message": f"Successfully authenticated via Playwright on {final_url}",
                    }
        except Exception as pw_exc:
            logger.debug("Playwright login attempt: %s, trying requests fallback", pw_exc)

        # Second attempt: Standard HTTP session form submission
        try:
            session = requests.Session()
            session.headers.update(headers)
            r_get = public_http_get(login_url, session=session, timeout=15)
            soup = BeautifulSoup(r_get.text, "html.parser")

            # Extract CSRF tokens if present
            form_payload: Dict[str, str] = {}
            for hidden in soup.find_all("input", type="hidden"):
                name = hidden.get("name")
                val = hidden.get("value", "")
                if name:
                    form_payload[name] = val

            # Fill username/password
            user_field = auth.username_selector or "username"
            if user_field.startswith("input[name='") and user_field.endswith("']"):
                user_field = user_field[12:-2]
            pass_field = auth.password_selector or "password"
            if pass_field.startswith("input[name='") and pass_field.endswith("']"):
                pass_field = pass_field[12:-2]

            form_payload[user_field] = auth.username or ""
            form_payload[pass_field] = auth.password or ""

            # Post form
            r_post = public_http_request("POST", login_url, data=form_payload, session=session, timeout=15)
            cookies_dict = session.cookies.get_dict()

            if cookies_dict:
                self.save_session_state(vendor_name, cookies_dict, headers)
                return {
                    "ok": True,
                    "engine": "requests_session",
                    "final_url": r_post.url,
                    "cookies_count": len(cookies_dict),
                    "message": f"Successfully authenticated via HTTP session on {r_post.url}",
                }
            else:
                return {
                    "ok": False,
                    "message": f"Login executed but no session cookies were set by {login_url}",
                }
        except Exception as req_exc:
            return {"ok": False, "message": f"Login failed: {req_exc}"}


class AiCrawlerService:
    """Intelligent autonomous web scraper with pre-crawl AI probing and adaptive self-healing."""

    def __init__(self) -> None:
        self.auth_manager = AuthSessionManager()

    def probe_and_calibrate_site(
        self,
        url: str,
        vendor_name: str,
        domain_hint: Optional[str] = None,
        auth_config: Optional[AuthConfig] = None,
        gemini_api_key: Optional[str] = None,
        company_id: Optional[str] = None,
        kind: Optional[str] = None,
        index: Optional[Dict[str, Any]] = None,
    ) -> SiteCalibrationRecipe:
        """Inspects target site DOM and uses Gemini 3.7 Flash to generate an optimized extraction recipe."""
        clean_url = url.strip()
        public_address(clean_url)
        logger.info("Starting AI Pre-Crawl Probe for %s (%s)", vendor_name, clean_url)

        if str(kind or (index or {}).get("kind") or "").strip().lower() == "content":
            # A content source is calibrated from what the site publishes about itself.
            # A catalog recipe -- product link patterns, SKU selectors -- means nothing
            # for help articles or pricing pages.
            from .content_calibration import calibrate_content_source
            plan = calibrate_content_source(clean_url, scope=str((index or {}).get("scope") or "site"), current=index)
            return SiteCalibrationRecipe(
                vendor_name=vendor_name,
                target_url=clean_url,
                domain_type="content",
                pagination_type="none",
                stealth_settings={"force_playwright": plan["use_playwright"]},
                content_plan=plan,
                ai_recommendations=plan["summary"],
            )

        # 1. Handle authentication if configured
        cookies = {}
        if auth_config and auth_config.login_url and auth_config.username:
            from ..core.security import normalize_company_scope
            cid = normalize_company_scope(company_id)
            manager = AuthSessionManager(os.path.join(self.auth_manager.sessions_dir, "companies", cid)) if cid else self.auth_manager
            login_res = manager.execute_login(auth_config, vendor_name)
            if login_res.get("ok"):
                saved = manager.load_session_state(vendor_name)
                if saved and urlsplit(auth_config.login_url).hostname == urlsplit(clean_url).hostname:
                    cookies = saved.get("cookies", {})

        # 2. Fetch landing/catalog page
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,he;q=0.8",
        }
        resp = public_http_get(clean_url, headers=headers, cookies=cookies, timeout=20)
        from pipeline.crawler.politeness import POLITE_DEFAULTS, detect_protection
        protection = detect_protection(resp)
        html = resp.text
        soup = BeautifulSoup(html, "html.parser")

        # 3. Harvest links and DOM sample
        all_links = [a.get("href") for a in soup.find_all("a", href=True) if a.get("href")]
        sample_links = all_links[:40]

        # Extract textual structure snippet (stripping scripts and styles)
        for tag in soup(["script", "style", "svg", "noscript", "iframe"]):
            tag.decompose()
        dom_snippet = soup.prettify()[:14000]

        # 4. Gemini 3.7 Flash AI Site Inspection & Strategy Generation
        key = gemini_api_key or gemini_service.get_api_key()
        recipe = self._generate_recipe_with_gemini(
            url=clean_url,
            vendor_name=vendor_name,
            dom_snippet=dom_snippet,
            sample_links=sample_links,
            domain_hint=domain_hint,
            api_key=key,
        )
        if protection:
            # A protected catalog bans an address crawling at the default pace; start slow.
            recipe.stealth_settings = {**(recipe.stealth_settings or {}), **POLITE_DEFAULTS, "protection": protection}
            polite_line = (f"הופעל מצב נימוס: השהיה של {POLITE_DEFAULTS['request_delay_sec']:g} שניות, "
                           f"עד {POLITE_DEFAULTS['max_requests_per_minute']} בקשות לדקה, כיבוד robots.txt")
            if protection == "rate_limited":
                # The page we read is the block page; a recipe learned from it would
                # overwrite the index's real link patterns and selectors. Keep them.
                recipe.product_link_patterns = []
                recipe.extraction_selectors = {}
                recipe.sample_extracted_record = None
                recipe.stealth_settings["force_playwright"] = False
                recipe.ai_recommendations = (f"האתר חוסם אותנו כרגע (הגבלת קצב); {polite_line} · "
                                             "שאר ההגדרות נשארו כמו שהן. כדאי לכייל שוב אחרי שהחסימה משתחררת")
            else:
                note = f"האתר מוגן ב-Cloudflare; {polite_line}"
                recipe.ai_recommendations = " · ".join(part for part in (recipe.ai_recommendations, note) if part)

        # Try extracting a sample item from the first plausible product link
        if recipe.product_link_patterns and sample_links:
            pat = recipe.product_link_patterns[0]
            candidate_item_url = None
            for link in sample_links:
                full_link = link if link.startswith("http") else requests.compat.urljoin(clean_url, link)
                if re.search(pat, full_link, re.IGNORECASE) or any(w in full_link for w in ["product", "item", "doctor", "part", "detail"]):
                    candidate_item_url = full_link
                    break

            if candidate_item_url and candidate_item_url != clean_url:
                try:
                    item_cookies = cookies if urlsplit(candidate_item_url).hostname == urlsplit(clean_url).hostname else None
                    item_resp = public_http_get(candidate_item_url, headers=headers, cookies=item_cookies, timeout=15)
                    recipe.sample_extracted_record = self.extract_item_with_ai(
                        url=candidate_item_url,
                        html=item_resp.text,
                        domain_type=recipe.domain_type,
                        api_key=key,
                    )
                except Exception as exc:
                    logger.debug("Sample item extraction preview skipped: %s", exc)

        return recipe

    def _generate_recipe_with_gemini(
        self,
        url: str,
        vendor_name: str,
        dom_snippet: str,
        sample_links: List[str],
        domain_hint: Optional[str],
        api_key: Optional[str],
    ) -> SiteCalibrationRecipe:
        """Call Gemini 3.7 Flash to formulate the exact crawling and extraction strategy."""
        prompt = f"""
You are the HOLYCOW Autonomous AI Web Scraping Architect.
Analyze the target website structure and output an optimal, production-grade crawling recipe.

Target URL: {url}
Vendor Name: {vendor_name}
Domain Hint: {domain_hint or 'Auto-Detect (Doctors, Auto Parts, Safety, Retail, B2B)'}

Sample Links Found on Page (first 40):
{json.dumps(sample_links, indent=2)}

Cleaned DOM Structure Slice (First 14KB):
```html
{dom_snippet}
```

Return ONLY a valid JSON object matching this schema:
{{
  "domain_type": "medical_doctors | auto_parts | safety_industrial | ecommerce | general",
  "requires_auth": true | false,
  "pagination_type": "next_button | query_param | infinite_scroll | none",
  "pagination_selector": "CSS selector for Next button or page links, or null",
  "pagination_pattern": "URL parameter pattern like '?page={{page}}' or null",
  "product_link_patterns": [
    "Regex pattern for detail pages, e.g. '/product/[\\\\w-]+', '/doctor/[\\\\d]+', '/part/[\\\\w]+'"
  ],
  "extraction_selectors": {{
    "title": "CSS selector for product/doctor/part name",
    "sku": "CSS selector for SKU/license/part number",
    "price": "CSS selector for price if present",
    "description": "CSS selector for main description/bio",
    "specs_table": "CSS selector for specifications table or details container",
    "images": "CSS selector for product/profile images",
    "category": "CSS selector for breadcrumb or category",
    "specialty_or_fitment": "CSS selector for medical specialty or vehicle fitment if applicable"
  }},
  "stealth_settings": {{
    "force_playwright": true | false,
    "request_delay_seconds": 1.5,
    "concurrency": 2
  }},
  "ai_recommendations": "Detailed recommendations in Hebrew explaining how to scrape this specific site flawlessly."
}}
"""
        if not api_key:
            # Fallback offline recipe
            return SiteCalibrationRecipe(
                vendor_name=vendor_name,
                target_url=url,
                domain_type=domain_hint or "general",
                requires_auth=False,
                pagination_type="query_param",
                pagination_pattern="?page={page}",
                product_link_patterns=["/product/", "/item/", "/p/"],
                extraction_selectors={
                    "title": "h1, .product-title, .title",
                    "sku": ".sku, [itemprop='sku'], .part-number",
                    "description": ".description, #description, .product-desc",
                    "specs_table": ".specs-table, table.specifications",
                    "images": ".product-image img, .gallery img",
                },
                stealth_settings={"force_playwright": False, "request_delay_seconds": 1.0, "concurrency": 2},
                ai_recommendations="הוגדר מתכון סחיבה בסיסי (הגדר מפתח Gemini 3.7 Flash לכיול מתקדם מותאם אישית).",
            )

        try:
            model = settings.GEMINI_MODEL or "gemini-3.8-flash"
            endpoint = f"{gemini_service.base_url}/{model}:generateContent?key={api_key}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
            }
            resp = requests.post(endpoint, json=payload, timeout=20)
            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates", [])
                if candidates:
                    raw_text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                    clean_json = re.sub(r"^```(?:json)?\s*", "", raw_text.strip())
                    clean_json = re.sub(r"\s*```$", "", clean_json)
                    parsed = json.loads(clean_json)

                    return SiteCalibrationRecipe(
                        vendor_name=vendor_name,
                        target_url=url,
                        domain_type=parsed.get("domain_type", domain_hint or "general"),
                        requires_auth=parsed.get("requires_auth", False),
                        pagination_type=parsed.get("pagination_type", "query_param"),
                        pagination_selector=parsed.get("pagination_selector"),
                        pagination_pattern=parsed.get("pagination_pattern"),
                        product_link_patterns=parsed.get("product_link_patterns", []),
                        extraction_selectors=parsed.get("extraction_selectors", {}),
                        stealth_settings=parsed.get("stealth_settings", {}),
                        ai_recommendations=parsed.get("ai_recommendations", "הכיול הושלם בהצלחה עם Gemini 3.7 Flash."),
                    )
        except Exception as exc:
            logger.warning("Gemini AI pre-crawl recipe generation error: %s", exc)

        return SiteCalibrationRecipe(
            vendor_name=vendor_name,
            target_url=url,
            domain_type=domain_hint or "general",
            requires_auth=False,
            pagination_type="query_param",
            product_link_patterns=["/product/", "/item/"],
            extraction_selectors={"title": "h1", "sku": ".sku"},
            ai_recommendations="מתכון סחיבה בסיסי כגיבוי.",
        )

    def extract_item_with_ai(
        self,
        url: str,
        html: str,
        domain_type: str = "general",
        api_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Uses Gemini 3.7 Flash to extract rich structured item schema directly from raw page HTML."""
        key = api_key or gemini_service.get_api_key()
        if not key:
            return {"url": url, "title": "Sample Item", "extracted_by": "fallback_offline"}

        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "svg", "noscript", "iframe"]):
            tag.decompose()
        clean_html = soup.prettify()[:12000]

        prompt = f"""
You are the HOLYCOW AI Precision Item Extractor.
Extract the structured fields from this single product/doctor/part detail page.

Target URL: {url}
Domain Type: {domain_type}

HTML Slice:
```html
{clean_html}
```

Return ONLY a valid JSON object matching this schema:
{{
  "title": "Full product name, doctor name with title, or part description",
  "sku_or_id": "Exact SKU, MPN, doctor license, or part number",
  "vendor_or_brand": "Brand or institution",
  "price": "Price string with currency or null",
  "description": "Comprehensive description or bio",
  "category": "Primary category or medical specialty",
  "specs": {{
    "key": "value"
  }},
  "image_urls": ["List of main high-resolution image URLs"],
  "compliance_or_fitment": "Vehicle fitment, certifications (ANSI, EN, CE), or clinic locations"
}}
"""
        try:
            model = settings.GEMINI_MODEL or "gemini-3.8-flash"
            endpoint = f"{gemini_service.base_url}/{model}:generateContent?key={key}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
            }
            resp = requests.post(endpoint, json=payload, timeout=18)
            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates", [])
                if candidates:
                    raw_text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                    clean_json = re.sub(r"^```(?:json)?\s*", "", raw_text.strip())
                    clean_json = re.sub(r"\s*```$", "", clean_json)
                    parsed = json.loads(clean_json)
                    parsed["url"] = url
                    parsed["extracted_by"] = "gemini-3.8-flash"
                    return parsed
        except Exception as exc:
            logger.warning("AI structured item extraction error: %s", exc)

        return {"url": url, "title": soup.title.string if soup.title else "Item", "extracted_by": "html_title"}


ai_crawler_service = AiCrawlerService()
