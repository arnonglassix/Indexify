"""Google Gemini AI Service for Smart Adaptive Crawling & Self-Healing."""

import json
import logging
import re
import time
from typing import Any, Dict, List, Optional
import httpx
from bs4 import BeautifulSoup

from ..core.config import settings

logger = logging.getLogger("holycow.gemini_service")


class GeminiService:
    def __init__(self) -> None:
        self.base_url = "https://generativelanguage.googleapis.com/v1beta/models"

    def get_api_key(self) -> str:
        settings.load_ai_config()
        return settings.GEMINI_API_KEY

    def test_api_key(self, api_key: Optional[str] = None, model: Optional[str] = None) -> Dict[str, Any]:
        key = (api_key or self.get_api_key()).strip()
        if not key:
            return {"ok": False, "error": "No Gemini API key provided"}

        selected_model = (model or settings.GEMINI_MODEL or "gemini-3.8-flash").strip()
        endpoint = f"{self.base_url}/{selected_model}:generateContent?key={key}"

        start_time = time.time()
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": "Hello, answer in 3 words: HOLYCOW AI ready."}
                    ]
                }
            ]
        }

        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.post(endpoint, json=payload)
                elapsed = round((time.time() - start_time) * 1000, 1)

                if resp.status_code != 200:
                    err_msg = resp.json().get("error", {}).get("message", resp.text)
                    return {
                        "ok": False,
                        "status_code": resp.status_code,
                        "error": err_msg,
                        "latency_ms": elapsed,
                    }

                data = resp.json()
                text = ""
                candidates = data.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if parts:
                        text = parts[0].get("text", "").strip()

                return {
                    "ok": True,
                    "model": selected_model,
                    "response": text,
                    "latency_ms": elapsed,
                }
        except Exception as exc:
            return {
                "ok": False,
                "error": f"Connection error: {str(exc)}",
                "latency_ms": round((time.time() - start_time) * 1000, 1),
            }

    def clean_html_for_llm(self, raw_html: str, max_chars: int = 15000) -> str:
        """Strip non-semantic tags and keep meaningful DOM layout for diagnosis."""
        try:
            soup = BeautifulSoup(raw_html, "html.parser")
            for tag in soup(["script", "style", "svg", "noscript", "iframe", "head"]):
                tag.decompose()

            # Clean attributes except class, id, data attributes, href, src
            for tag in soup.find_all(True):
                keep_attrs = {}
                for attr, val in tag.attrs.items():
                    if attr in ["class", "id", "href", "src", "data-sku", "data-product-id", "itemprop"]:
                        keep_attrs[attr] = val
                tag.attrs = keep_attrs

            cleaned = soup.prettify()
            # Collapse excessive whitespace
            cleaned = re.sub(r"\n\s*\n", "\n", cleaned)
            return cleaned[:max_chars]
        except Exception:
            return raw_html[:max_chars]

    def diagnose_and_heal_vendor(
        self,
        vendor_name: str,
        target_url: str,
        raw_html: str,
        sample_links: Optional[List[str]] = None,
        api_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Analyze page HTML and links to synthesize optimal crawling selectors and rules."""
        key = (api_key or self.get_api_key()).strip()
        if not key:
            return {"ok": False, "error": "Gemini API Key is not configured. Please set it in AI Settings."}

        model = settings.GEMINI_MODEL or "gemini-3.8-flash"
        cleaned_dom = self.clean_html_for_llm(raw_html)

        system_instruction = (
            "You are an expert Web Scraping & Reverse-Engineering AI assistant for HOLYCOW INDEX. "
            "Your task is to analyze a website's HTML DOM structure and sample links, diagnose why crawling failed or "
            "how to extract product records accurately, and generate robust CSS selectors and URL patterns."
        )

        prompt = f"""
Analyze the following webpage for vendor: "{vendor_name}".
Target URL: {target_url}

Sample Links Discovered:
{json.dumps(sample_links[:20] if sample_links else [], indent=2)}

Cleaned DOM Structure:
```html
{cleaned_dom}
```

Return ONLY a valid JSON object matching this schema:
{{
  "analysis": "Brief diagnosis of the website structure (e.g. Shopify, Next.js SPA, custom e-commerce, pagination style, anti-bot notes)",
  "is_product_detail_page": true/false,
  "use_playwright": true/false (true if dynamic client-side JS rendering is required),
  "recommended_start_urls": ["list of 1-3 best collection or catalog start URLs"],
  "product_keywords": ["URL substrings that identify product pages, e.g. /products/, /item/, /p/"],
  "custom_selectors": {{
    "product_name": "CSS selector for product title/name",
    "sku": "CSS selector or data-attribute for SKU/Catalog Number/MPN",
    "price": "CSS selector for price if present",
    "image_url": "CSS selector for main product image (e.g. meta[property='og:image'], .product-image img)",
    "description": "CSS selector for product description or overview",
    "specs_table": "CSS selector for technical specifications table/list"
  }},
  "sample_extracted_data": {{
    "product_name": "Extracted title from this sample HTML",
    "sku": "Extracted SKU/Model from this sample HTML",
    "price": "Extracted price",
    "image_url": "Extracted image URL"
  }}
}}
"""

        models_to_try = [model]
        for fallback in ["gemini-2.5-flash", "gemini-2.0-flash"]:
            if fallback not in models_to_try:
                models_to_try.append(fallback)

        payload = {
            "contents": [{"parts": [{"text": f"{system_instruction}\n\n{prompt}"}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.2,
            }
        }

        last_error = ""
        for m in models_to_try:
            endpoint = f"{self.base_url}/{m}:generateContent?key={key}"
            try:
                with httpx.Client(timeout=30.0) as client:
                    resp = client.post(endpoint, json=payload)
                    if resp.status_code != 200:
                        try:
                            err_msg = resp.json().get("error", {}).get("message", resp.text)
                        except Exception:
                            err_msg = resp.text
                        last_error = f"Gemini Error ({resp.status_code} on {m}): {err_msg}"
                        continue

                    data = resp.json()
                    text = ""
                    candidates = data.get("candidates", [])
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts", [])
                        if parts:
                            text = parts[0].get("text", "").strip()

                    # Clean markdown fences if present
                    if text.startswith("```"):
                        text = re.sub(r"^```(?:json)?\s*", "", text)
                        text = re.sub(r"\s*```$", "", text)

                    parsed = json.loads(text)
                    return {
                        "ok": True,
                        "vendor": vendor_name,
                        "target_url": target_url,
                        "model_used": m,
                        "diagnosis": parsed,
                    }
            except json.JSONDecodeError as exc:
                last_error = f"Failed to parse Gemini response as JSON: {exc}"
            except Exception as exc:
                last_error = f"Gemini connection failed ({m}): {exc}"

        return {"ok": False, "error": last_error or "All Gemini models failed"}


gemini_service = GeminiService()
