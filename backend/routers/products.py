"""Products explorer, details, and comparison router."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Query

from ..core.database import db_manager
from ..schemas.search import ProductItem
from ..services.search_service import search_service

router = APIRouter(tags=["Products & Catalog Explorer"])


@router.get("/api/v1/products/list")
def list_products(
    vendor: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    db = db_manager.get_db()
    if db is None:
        # Fallback to search service
        from ..schemas.search import SearchRequest
        vendors = [vendor] if vendor else None
        res = search_service.search(SearchRequest(q=q, vendors=vendors, limit=limit))
        return {
            "ok": True,
            "total": res.total,
            "items": [item.model_dump() for item in res.results],
            "skip": skip,
            "limit": limit,
        }

    collection = db["products"]
    filter_query: Dict[str, Any] = {}
    if vendor:
        filter_query["vendor"] = vendor
    if category:
        filter_query["category"] = category
    if q:
        filter_query["$or"] = [
            {"product_name": {"$regex": q, "$options": "i"}},
            {"sku": {"$regex": q, "$options": "i"}},
            {"description": {"$regex": q, "$options": "i"}},
        ]

    total = collection.count_documents(filter_query)
    cursor = collection.find(filter_query).skip(skip).limit(limit)
    items = []
    for doc in cursor:
        items.append(search_service._doc_to_product_item(doc, query=q or "").model_dump())

    return {
        "ok": True,
        "total": total,
        "items": items,
        "skip": skip,
        "limit": limit,
    }


@router.get("/api/v1/products/{doc_id}")
@router.get("/v1/product/{doc_id}")
def get_product(doc_id: str):
    db = db_manager.get_db()
    if db is not None:
        doc = db["products"].find_one({"$or": [{"doc_id": doc_id}, {"sku": doc_id}, {"mpn": doc_id}]})
        if doc:
            return {"ok": True, "product": search_service._doc_to_product_item(doc, "").model_dump()}

    raise HTTPException(status_code=404, detail="Product not found")


@router.post("/api/v1/products/compare")
def compare_products(payload: Dict[str, List[str]]):
    doc_ids = payload.get("doc_ids", [])
    if not doc_ids:
        raise HTTPException(status_code=400, detail="doc_ids list is required")

    db = db_manager.get_db()
    if db is None:
        raise HTTPException(status_code=500, detail="Database not available")

    docs = list(db["products"].find({"doc_id": {"$in": doc_ids}}))
    items = [search_service._doc_to_product_item(d, "").model_dump() for d in docs]

    # Collect all unique spec keys across products
    all_spec_keys = set()
    for item in items:
        specs = item.get("specs") or {}
        if isinstance(specs, dict):
            all_spec_keys.update(specs.keys())

    return {
        "ok": True,
        "products": items,
        "spec_matrix": sorted(list(all_spec_keys)),
    }
