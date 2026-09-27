"""Search and recommendation schemas for Glassix and Admin Portal."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: Optional[str] = None
    q: Optional[str] = None
    brand_hint: Optional[str] = None
    vendors: Optional[List[str]] = None
    limit: int = 10
    include_related: bool = False
    related_k: int = 4
    company_id: Optional[str] = None
    # Restrict to catalog products or to crawled content pages. Empty returns both,
    # which is the default so one question can be answered from either.
    doc_type: Optional[str] = None
    # Simulator requests must use published PGVector rows, never a local fallback.
    require_vector: bool = False


class ProductItem(BaseModel):
    doc_id: str
    product_name: str
    vendor: str
    catalog_number: Optional[str] = None
    sku: Optional[str] = None
    mpn: Optional[str] = None
    gtin: Optional[str] = None
    url: Optional[str] = None
    image_url: Optional[str] = None
    description: Optional[str] = None
    snippet: Optional[str] = None
    specs: Optional[Dict[str, Any]] = None
    category: Optional[str] = None
    score: Optional[float] = None
    matched_fields: Optional[List[str]] = None
    # "product" for a catalog row, "page" for a crawled content page.
    doc_type: str = "product"
    media: List[Dict[str, Any]] = Field(default_factory=list)
    citations: List[Dict[str, Any]] = Field(default_factory=list)


class SearchResponse(BaseModel):
    ok: bool = True
    count: int = 0
    total: int = 0
    results: List[ProductItem] = Field(default_factory=list)
    related: List[ProductItem] = Field(default_factory=list)
    vendors_searched: List[str] = Field(default_factory=list)
    query: str = ""
    request_id: Optional[str] = None


class RecommendRequest(BaseModel):
    query: str
    brand_hint: Optional[str] = None
    company_id: Optional[str] = None
    limit: int = 5
    include_related: bool = True
    related_k: int = 3
