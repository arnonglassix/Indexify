"""Vendor configuration and scraper sandbox schemas."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class VendorConfigRecord(BaseModel):
    name: str
    start_urls: List[str] = Field(default_factory=list)
    allowed_hosts: List[str] = Field(default_factory=list)
    catalog_keywords: Optional[List[str]] = None
    product_keywords: Optional[List[str]] = None
    max_pages: Optional[int] = 2500
    max_depth: Optional[int] = 4
    use_playwright: bool = False
    js_fallback: bool = True
    delay_range_sec: Optional[List[float]] = None


class VendorUpdateRequest(BaseModel):
    vendors: List[VendorConfigRecord]


class ScraperTestRequest(BaseModel):
    url: str
    use_playwright: bool = False
    custom_selectors: Optional[Dict[str, str]] = None


class ScraperTestResponse(BaseModel):
    ok: bool = True
    url: str
    status_code: int
    title: Optional[str] = None
    product_name: Optional[str] = None
    sku: Optional[str] = None
    image_url: Optional[str] = None
    description: Optional[str] = None
    specs: Dict[str, Any] = Field(default_factory=dict)
    links_found: int = 0
    sample_links: List[str] = Field(default_factory=list)
    elapsed_sec: float = 0.0
