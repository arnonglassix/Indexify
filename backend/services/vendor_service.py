"""Vendor service: global templates plus company-scoped crawl indexes."""

import json
import logging
import os
import time
from typing import Any, Dict, List, Optional

import requests
from ..core.http_safety import public_http_get
from bs4 import BeautifulSoup

from ..core.config import settings
from ..schemas.vendor import ScraperTestRequest, ScraperTestResponse, VendorConfigRecord
from pipeline.config import load_vendor_definitions, save_vendor_definitions
from .index_service import index_service

logger = logging.getLogger("gamida.backend.vendor_service")


class VendorService:
    def __init__(self) -> None:
        self.vendors_file = str(settings.VENDORS_FILE)

    def get_all_vendors(self) -> List[Dict[str, Any]]:
        try:
            return load_vendor_definitions(self.vendors_file)
        except Exception as exc:
            logger.error("Failed to load vendor definitions: %s", exc)
            return []

    def save_vendors(self, records: List[Dict[str, Any]]) -> None:
        try:
            save_vendor_definitions(records, self.vendors_file)
        except Exception as exc:
            logger.error("Failed to save vendor definitions: %s", exc)
            raise

    def get_company_vendors(self, company_id: str) -> List[Dict[str, Any]]:
        return index_service.get_indexes(company_id)

    def save_company_vendors(self, company_id: str, records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return index_service.save_indexes(company_id, records)

    def test_scraper(self, req: ScraperTestRequest) -> ScraperTestResponse:
        start_time = time.time()
        url = req.url.strip()
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,he;q=0.8",
        }

        try:
            resp = public_http_get(url, headers=headers, timeout=15)
            status_code = resp.status_code
            html = resp.text
        except Exception as exc:
            return ScraperTestResponse(
                ok=False,
                url=url,
                status_code=0,
                description=f"HTTP Request failed: {exc}",
                elapsed_sec=round(time.time() - start_time, 2),
            )

        soup = BeautifulSoup(html, "html.parser")

        title = soup.title.string.strip() if soup.title and soup.title.string else ""
        h1 = soup.find("h1")
        product_name = h1.get_text().strip() if h1 else title

        og_img = soup.find("meta", property="og:image") or soup.find("meta", attrs={"name": "og:image"})
        image_url = og_img.get("content", "").strip() if og_img else ""
        if not image_url:
            first_img = soup.find("img", src=True)
            if first_img:
                image_url = first_img["src"]

        meta_desc = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", property="og:description")
        description = meta_desc.get("content", "").strip() if meta_desc else ""

        specs: Dict[str, Any] = {}
        for row in soup.find_all("tr"):
            th = row.find("th")
            td = row.find("td")
            if th and td:
                k = th.get_text().strip()
                v = td.get_text().strip()
                if k and v:
                    specs[k] = v

        all_links = [a.get("href") for a in soup.find_all("a", href=True)]
        valid_links = [l for l in all_links if l and not l.startswith(("#", "javascript:", "mailto:"))]

        return ScraperTestResponse(
            ok=True,
            url=url,
            status_code=status_code,
            title=title,
            product_name=product_name,
            image_url=image_url,
            description=description,
            specs=specs,
            links_found=len(valid_links),
            sample_links=valid_links[:10],
            elapsed_sec=round(time.time() - start_time, 2),
        )


vendor_service = VendorService()
