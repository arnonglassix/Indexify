"""Company-scoped product browsing and comparison for PGVector and local catalogs."""

import logging
from typing import Dict, List, Optional
from fastapi import APIRouter, HTTPException, Query, Request

from ..core.database import db_manager
from ..services.search_service import search_service, _to_product_item

router = APIRouter(tags=["Products & Catalog Explorer"])
logger = logging.getLogger("holycow.products")


def _products(company_id: str, *, vendor=None, category=None, query=None, identifiers=None, skip=0, limit=100):
    clauses, params = [], []
    if company_id:
        clauses.append("company_id = %s")
        params.append(company_id)
    if vendor:
        clauses.append("lower(vendor) = lower(%s)")
        params.append(vendor)
    if category:
        clauses.append("category = %s")
        params.append(category)
    if query:
        clauses.append("concat_ws(' ', product_name, sku, catalog_number, description) ILIKE %s")
        params.append(f"%{query}%")
    if identifiers:
        clauses.append("(doc_id = ANY(%s) OR sku = ANY(%s) OR mpn = ANY(%s) OR catalog_number = ANY(%s))")
        params.extend([identifiers] * 4)
    where = " AND ".join(clauses) or "TRUE"
    if db_manager.is_connected() or db_manager.connect():
        try:
            with db_manager.get_connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(f"SELECT count(*) AS total FROM products WHERE {where}", params)
                    total = int(cursor.fetchone()["total"])
                    cursor.execute(f"SELECT * FROM products WHERE {where} ORDER BY updated_at DESC, doc_id LIMIT %s OFFSET %s", [*params, limit, skip])
                    return list(cursor.fetchall()), total
        except Exception as exc:
            logger.warning("Product browsing uses local catalog after database failure: %s", type(exc).__name__)
    search_service._ensure_index_loaded()
    filtered = []
    for row in search_service.local_index.products:
        if company_id and str(row.get("company_id") or "").lower() != company_id:
            continue
        if vendor and str(row.get("vendor") or "").lower() != vendor.lower():
            continue
        if category and row.get("category") != category:
            continue
        if identifiers and not any(str(row.get(key) or "") in identifiers for key in ("doc_id", "url", "sku", "mpn", "catalog_number")):
            continue
        if query and query.casefold() not in " ".join(str(row.get(k) or "") for k in ("product_name", "title", "sku", "catalog_number", "description", "product_description")).casefold():
            continue
        filtered.append(row)
    return filtered[skip:skip + limit], len(filtered)


@router.get("/api/v1/products/list")
def list_products(
    request: Request,
    vendor: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    rows, total = _products(request.state.company_id, vendor=vendor, category=category, query=q, skip=skip, limit=limit)
    items = [_to_product_item(row, 100).model_dump() for row in rows]

    return {
        "ok": True,
        "total": total,
        "items": items,
        "skip": skip,
        "limit": limit,
    }


@router.get("/api/v1/products/{doc_id}")
@router.get("/v1/product/{doc_id}")
def get_product(request: Request, doc_id: str):
    rows, _ = _products(request.state.company_id, identifiers=[doc_id], limit=1)
    if not rows:
        raise HTTPException(status_code=404, detail="Product not found")
    return {"ok": True, "product": _to_product_item(rows[0], 100).model_dump()}


@router.post("/api/v1/products/compare")
def compare_products(request: Request, payload: Dict[str, List[str]]):
    doc_ids = payload.get("doc_ids", [])
    if not doc_ids or len(doc_ids) > 100:
        raise HTTPException(status_code=400, detail="doc_ids must contain between 1 and 100 identifiers")
    docs, _ = _products(request.state.company_id, identifiers=doc_ids, limit=100)
    items = [_to_product_item(row, 100).model_dump() for row in docs]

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
