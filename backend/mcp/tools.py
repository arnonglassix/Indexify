"""MCP Tools implementation for Glassix AI integration.

Features interactive diagnostic part-finding & SKU disambiguation.
"""

import json
import logging
from collections import Counter
from typing import Any, Dict, List, Optional, Set

from ..schemas.search import SearchRequest
from ..services.company_service import company_service
from ..services.search_service import search_service
from ..services.domain_reasoner import domain_reasoner
from ..core.database import db_manager

logger = logging.getLogger("holycow.mcp.tools")

MCP_TOOLS_DEFINITIONS = [
    {
        "name": "holycow_hybrid_search",
        "description": "Search a company's catalog and its crawled content pages using PGVector hybrid dense vector + full-text search. Returns products with specs, compliance standards and image links, and pages such as guides, help articles, installation instructions, presentation slides and separately labeled speaker notes. Each result carries doc_type: 'product', 'page' or 'media'; citations include source links, slide numbers and video timestamps when available. Leave doc_type unset to search both, which is usually what answers a customer question best.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural language search query or keywords describing the needed product, symptom, or application."
                },
                "brand_hint": {
                    "type": "string",
                    "description": "Optional brand or vendor name to prioritize."
                },
                "sources": {
                    "type": "array", "items": {"type": "string"},
                    "description": "Optional exact index or knowledge-source names to search. Omit to search all company sources."
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of products to return (default: 5, max: 20).",
                    "default": 5
                },
                "company_id": {
                    "type": "string",
                    "description": "Optional company ID to scope the search to authorized vendor catalogs only."
                },
                "doc_type": {
                    "type": "string",
                    "enum": ["product", "page", "media"],
                    "description": "Optional. 'product' searches only catalog items, 'page' only crawled content such as guides and help articles. Omit to search both."
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "holycow_guided_finder",
        "description": "Universal finder for a company's catalog and its knowledge pages. A question answered by a page (pricing, terms, how-to) returns status ANSWER_FOUND with the passages and page links; a product need returns EXACT_MATCH_FOUND or DISAMBIGUATION_REQUIRED with the NEXT BEST DIAGNOSTIC QUESTION (doctors by symptom, auto parts by issue, industrial safety, SKUs). Every status also carries 'answers' (pages) and 'products' when the company keeps both.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "part_or_category": {
                    "type": "string",
                    "description": "The customer's question, part type, category, or symptom (e.g. 'כמה עולה מנוי', 'כואב לי ביד', 'Safety Glove', 'רפידות בלם')."
                },
                "user_message": {
                    "type": "string",
                    "description": "Optional. The customer's latest message, accepted as an alias of latest_user_utterance."
                },
                "known_attributes": {
                    "type": "object",
                    "description": "Key-value pairs of attributes already gathered from the customer (e.g. {'brand': 'uvex', 'cut_level': '5'} or {'vehicle': 'Toyota Corolla 2021'} or {'location': 'מרכז'})."
                },
                "sources": {
                    "type": "array", "items": {"type": "string"},
                    "description": "Optional exact index or knowledge-source names to search. Omit to search all company sources."
                },
                "latest_user_utterance": {
                    "type": "string",
                    "description": "The most recent sentence or symptom description provided by the customer."
                },
                "company_id": {
                    "type": "string",
                    "description": "Optional company ID to scope the search."
                }
            },
            "required": ["part_or_category"]
        }
    },
    {
        "name": "holycow_guided_sku_finder",
        "description": "Alias for holycow_guided_finder for backwards compatibility with Glassix bot configurations.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "part_or_category": {
                    "type": "string",
                    "description": "The part type, category, or symptom."
                },
                "known_attributes": {
                    "type": "object",
                    "description": "Attributes already gathered."
                },
                "sources": {
                    "type": "array", "items": {"type": "string"},
                    "description": "Optional exact index or knowledge-source names to search."
                },
                "latest_user_utterance": {
                    "type": "string",
                    "description": "Recent sentence from user."
                },
                "company_id": {
                    "type": "string",
                    "description": "Optional company ID."
                }
            },
            "required": ["part_or_category"]
        }
    },
    {
        "name": "holycow_get_product_details",
        "description": "Retrieve full product details, technical specifications, certifications (ANSI, EN, CE), brochure links, and image URLs for a specific product ID, model number, or SKU.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "doc_id_or_sku": {
                    "type": "string",
                    "description": "The exact SKU, MPN, or product ID."
                },
                "company_id": {
                    "type": "string",
                    "description": "Optional company context."
                }
            },
            "required": ["doc_id_or_sku"]
        }
    },
    {
        "name": "holycow_recommend_alternatives",
        "description": "Recommend alternative or complementary safety and industrial products from the catalogs based on customer needs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "product_or_need": {
                    "type": "string",
                    "description": "The product or requirement for which alternatives or related items are needed."
                },
                "brand_hint": {
                    "type": "string",
                    "description": "Optional brand hint."
                },
                "limit": {
                    "type": "integer",
                    "description": "Number of recommendations to return (default: 3).",
                    "default": 3
                }
            },
            "required": ["product_or_need"]
        }
    },
    {
        "name": "holycow_compare_products",
        "description": "Compare 2 to 4 products side-by-side across their specifications, features, and safety standards.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "doc_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of 2 to 4 product doc_ids or SKUs to compare."
                }
            },
            "required": ["doc_ids"]
        }
    }
]


def _page_answers(pages: List[Any], limit: int = 3) -> List[Dict[str, Any]]:
    """The best passage of each distinct page, in ranked order."""
    answers: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for item in pages:
        page = item.doc_id if item.doc_type == "media" else (item.url or item.doc_id or "").split("#", 1)[0]
        if page in seen:
            continue
        seen.add(page)
        answers.append({
            "title": item.product_name,
            "url": item.url,
            "passage": str(item.description or item.snippet or "")[:1500],
            "score": item.score, "media": item.media, "citations": item.citations,
        })
        if len(answers) == limit:
            break
    return answers


def _product_summary(products: List[Any], limit: int = 4) -> List[Dict[str, Any]]:
    return [
        {"id_or_sku": c.catalog_number or c.sku or c.doc_id, "catalog_number": c.catalog_number or c.sku,
         "name": c.product_name, "vendor": c.vendor, "url": c.url, "image_url": c.image_url, "key_specs": c.specs}
        for c in products[:limit]
    ]


def _requested_sources(arguments: Dict[str, Any]) -> Optional[List[str]]:
    """An explicit empty/invalid scope must never silently become an all-source search."""
    if "sources" not in arguments:
        return None
    raw = arguments["sources"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= 50:
        raise ValueError("sources must contain 1 to 50 source names")
    if any(not isinstance(item, str) or not item.strip() or len(item) > 200 for item in raw):
        raise ValueError("sources must contain non-empty source names")
    return list(dict.fromkeys(item.strip() for item in raw))


def execute_mcp_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Execute an MCP tool call by name and arguments."""
    logger.info("Executing MCP tool: %s with args: %s", name, arguments)

    if name in ("holycow_guided_finder", "holycow_guided_sku_finder"):
        part_type = str(arguments.get("part_or_category") or "").strip()
        known_attrs = arguments.get("known_attributes") or {}
        # "user_message" is what a chat client naturally sends; without it the search
        # ran on an empty query and the customer's question was never asked.
        latest_text = str(arguments.get("latest_user_utterance") or arguments.get("user_message") or "").strip()
        company_id = arguments.get("company_id")

        # Multi-Domain Intent & Symptom Reasoning
        domain_res = domain_reasoner.reason_query(f"{part_type} {latest_text}", company_id=company_id)
        detected_domain = domain_res.domain
        detected_entities = domain_res.detected_entities

        # Build compound search query from part type + domain entities + attributes + user text
        attr_tokens = [f"{k}: {v}" for k, v in known_attrs.items() if v]
        entities_str = " ".join(detected_entities[:3])
        compound_query = f"{part_type} {entities_str} {' '.join(attr_tokens)} {latest_text}".strip()

        req = SearchRequest(query=compound_query, limit=10, company_id=company_id,
                            vendors=_requested_sources(arguments),
                            require_vector=bool(arguments.get("_require_vector")))
        res = search_service.search(req)

        candidates = res.results
        # One company may keep a catalog, knowledge pages, or both, and one question can
        # touch both. Pages answer; products are triaged. Neither is dropped for the other.
        pages = [c for c in candidates if getattr(c, "doc_type", "product") in {"page", "media"}]
        products = [c for c in candidates if getattr(c, "doc_type", "product") not in {"page", "media"}]
        answers = _page_answers(pages)
        product_summary = _product_summary(products)
        total_matched = len(products)

        if not candidates:
            clarify = f"Ask the customer to clarify their specific requirement or location for {', '.join(detected_entities[:2]) or 'this category'}."
            return {
                "status": "NO_MATCH",
                "domain": detected_domain,
                "detected_entities": detected_entities,
                "message": f"No specific items matched '{compound_query}'.",
                "recommended_next_question": domain_res.recommended_question,
                "suggestion_for_agent": clarify,
                "answers": [],
                "products": [],
                # Keep the agent_instruction key present in every branch for a stable contract.
                "agent_instruction": clarify,
            }

        # The best match is a page ("how much is a subscription"): there is no SKU to
        # pinpoint and no attribute to disambiguate, so hand over the passages.
        if answers and (not products or candidates[0] is pages[0]):
            return {
                "status": "ANSWER_FOUND",
                "domain": detected_domain,
                "detected_entities": detected_entities,
                "answers": answers,
                "products": product_summary,
                "agent_instruction": "Answer the customer in their own language using only these passages, and give the page link."
                                     + (" Related products are listed if the customer is looking for one." if product_summary else ""),
            }

        # If exactly 1 match or top match has very high dominance (>90% score and >15% higher than 2nd)
        if total_matched == 1 or ((products[0].score or 0) >= 88 and (len(products) > 1 and (products[0].score or 0) - (products[1].score or 0) > 15)):
            p = products[0]
            entity_label = "Specialist / Doctor" if detected_domain == "medical" else ("Part Number" if detected_domain == "automotive" else "Product SKU")
            return {
                "status": "EXACT_MATCH_FOUND",
                "domain": detected_domain,
                "pinpointed_entity_type": entity_label,
                "pinpointed_sku": p.sku,
                "catalog_number": p.catalog_number or p.sku,
                "product_name": p.product_name,
                "vendor": p.vendor,
                "specs": p.specs,
                "url": p.url,
                "image_url": p.image_url,
                "confidence": f"{p.score}%",
                "reasoning": domain_res.reasoning,
                "answers": answers,
                "agent_instruction": f"Present the exact {entity_label} ({p.product_name}) to the customer and confirm if this meets their need.",
            }

        # Multiple candidates found -> Analyze differentiating attributes
        spec_diffs: Dict[str, Set[str]] = {}
        for cand in products[:6]:
            if isinstance(cand.specs, dict):
                for k, v in cand.specs.items():
                    if k not in known_attrs and v:
                        v_str = str(v).strip()
                        if v_str:
                            spec_diffs.setdefault(k, set()).add(v_str)

        # Find the attribute with the highest discrimination power
        best_discriminator = None
        best_options = []
        for attr_key, distinct_vals in spec_diffs.items():
            if 2 <= len(distinct_vals) <= 6:
                best_discriminator = attr_key
                best_options = sorted(list(distinct_vals))
                break

        if best_discriminator:
            question_hint = f"Ask the customer to specify their required '{best_discriminator}' (Options found: {', '.join(best_options[:4])})."
        else:
            question_hint = domain_res.recommended_question

        return {
            "status": "DISAMBIGUATION_REQUIRED",
            "domain": detected_domain,
            "detected_entities": detected_entities,
            "candidates_count": total_matched,
            "top_candidates": product_summary,
            "products": product_summary,
            "answers": answers,
            "differentiating_attribute": best_discriminator,
            "possible_options": best_options[:5],
            "recommended_next_question": question_hint,
            "reasoning": domain_res.reasoning,
            "agent_instruction": f"Ask the customer the recommended triage question to narrow down to the single right match.",
        }

    elif name == "holycow_hybrid_search":
        query = str(arguments.get("query") or "").strip()
        brand_hint = arguments.get("brand_hint")
        limit = min(int(arguments.get("limit") or 5), 20)
        company_id = arguments.get("company_id")

        doc_type = str(arguments.get("doc_type") or "").strip().lower()
        req = SearchRequest(query=query, brand_hint=brand_hint, limit=limit, company_id=company_id,
                            vendors=_requested_sources(arguments),
                            doc_type=doc_type if doc_type in {"product", "page", "media"} else None)
        res = search_service.search(req)

        formatted_items = []
        for p in res.results:
            formatted_items.append({
                "doc_id": p.doc_id,
                "product_name": p.product_name,
                "vendor": p.vendor,
                "catalog_number": p.catalog_number or p.sku,
                "sku": p.sku,
                "description": p.snippet or p.description,
                "specs": p.specs,
                "url": p.url,
                "image_url": p.image_url,
                "similarity_score": f"{p.score}%",
                "matched_signals": p.matched_fields,
                "doc_type": p.doc_type, "media": p.media, "citations": p.citations,
            })

        return {
            "total_found": res.total,
            "query": query,
            # The key stays "products" so existing bot configurations keep working;
            # each entry says what it is through doc_type.
            "products": formatted_items,
        }

    elif name == "holycow_get_product_details":
        key = str(arguments.get("doc_id_or_sku") or "").strip()
        req = SearchRequest(query=key, limit=1)
        res = search_service.search(req)
        if res.results:
            p = res.results[0]
            return {
                "found": True,
                "product": {
                    "doc_id": p.doc_id,
                    "product_name": p.product_name,
                    "vendor": p.vendor,
                    "catalog_number": p.catalog_number or p.sku,
                    "sku": p.sku,
                    "description": p.description,
                    "specs": p.specs,
                    "category": p.category,
                    "url": p.url,
                    "image_url": p.image_url,
                }
            }
        return {"found": False, "message": f"Product '{key}' not found in catalogs."}

    elif name == "holycow_recommend_alternatives":
        need = str(arguments.get("product_or_need") or "").strip()
        brand_hint = arguments.get("brand_hint")
        limit = min(int(arguments.get("limit") or 3), 10)

        req = SearchRequest(query=need, brand_hint=brand_hint, limit=limit, include_related=True, related_k=limit)
        res = search_service.search(req)

        recs = []
        for p in (res.related or res.results):
            recs.append({
                "doc_id": p.doc_id,
                "product_name": p.product_name,
                "vendor": p.vendor,
                "catalog_number": p.catalog_number or p.sku,
                "sku": p.sku,
                "snippet": p.snippet or p.description,
                "image_url": p.image_url,
                "url": p.url,
            })

        return {"recommendations": recs, "based_on": need}

    elif name == "holycow_compare_products":
        doc_ids = arguments.get("doc_ids", [])
        if not isinstance(doc_ids, list):
            doc_ids = [str(doc_ids)]

        compared = []
        all_specs_keys = set()
        for doc_id in doc_ids[:4]:
            req = SearchRequest(query=str(doc_id), limit=1)
            res = search_service.search(req)
            if res.results:
                p = res.results[0]
                specs = p.specs if isinstance(p.specs, dict) else {}
                all_specs_keys.update(specs.keys())
                compared.append({
                    "doc_id": p.doc_id,
                    "product_name": p.product_name,
                    "vendor": p.vendor,
                    "catalog_number": p.catalog_number or p.sku,
                    "sku": p.sku,
                    "specs": specs,
                    "image_url": p.image_url,
                })

        return {
            "products_compared": compared,
            "common_specifications": sorted(list(all_specs_keys)),
        }

    else:
        raise ValueError(f"Unknown MCP tool: {name}")
