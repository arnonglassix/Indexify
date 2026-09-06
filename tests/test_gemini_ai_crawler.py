"""Unit tests for Google Gemini AI Adaptive Scraper & Auto-Healing."""

import json
from unittest.mock import MagicMock, patch
import pytest
from bs4 import BeautifulSoup

from backend.core.config import settings
from backend.services.gemini_service import GeminiService
from pipeline.crawler.parse import parse_product_page
from pipeline.config import SiteConfig, normalize_vendor_definitions


def test_clean_html_for_llm():
    service = GeminiService()
    raw_html = """
    <html>
        <head><title>Test Store</title><script>var x = 123;</script><style>.body{color:red}</style></head>
        <body>
            <div class="product-header" id="main-prod" data-sku="ROBO-990">
                <h1>Roborock S8 Pro Ultra</h1>
                <p class="price">$999.99</p>
                <img src="/img/s8.jpg" alt="Roborock">
            </div>
            <svg><path d="M0 0"></path></svg>
        </body>
    </html>
    """
    cleaned = service.clean_html_for_llm(raw_html)
    assert "<script" not in cleaned
    assert "<style" not in cleaned
    assert "<svg" not in cleaned
    assert "Roborock S8 Pro Ultra" in cleaned
    assert 'data-sku="ROBO-990"' in cleaned


def test_parse_product_page_with_custom_selectors():
    html = """
    <div class="custom-container">
        <h2 class="my-special-title">Custom Drone Controller V2</h2>
        <span class="my-part-no" data-sku="CTRL-V2-88">SKU: CTRL-V2-88</span>
        <div class="price-box">9,499.00 ILS</div>
        <img class="hero-pic" src="https://example.com/assets/controller.png" />
        <div class="desc-content">High performance industrial flight controller.</div>
    </div>
    """
    custom_sel = {
        "product_name": ".my-special-title",
        "sku": ".my-part-no",
        "price": ".price-box",
        "image_url": "img.hero-pic",
        "description": ".desc-content",
    }
    
    result = parse_product_page("https://example.com/drone-ctrl", html, custom_selectors=custom_sel)
    
    assert result["product_name"] == "Custom Drone Controller V2"
    assert result["sku"] == "CTRL-V2-88"
    assert result["price"] == "9,499.00 ILS"
    assert "controller.png" in result["image_url"]
    assert "High performance industrial flight controller." in result["product_description"]
    assert result["is_product_detail"] is True


def test_vendor_config_custom_selectors_preservation():
    vendor_raw = [
        {
            "name": "TestAIBrand",
            "start_urls": ["https://brand.com/shop"],
            "allowed_hosts": ["brand.com"],
            "use_playwright": True,
            "custom_selectors": {
                "product_name": "h1.prod-title",
                "sku": ".sku-code",
            }
        }
    ]
    normalized = normalize_vendor_definitions(vendor_raw)
    assert len(normalized) == 1
    assert normalized[0]["custom_selectors"]["product_name"] == "h1.prod-title"
    assert normalized[0]["use_playwright"] is True


def test_gemini_diagnose_mocked():
    service = GeminiService()
    
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps({
                                "analysis": "Shopify dynamic storefront",
                                "is_product_detail_page": True,
                                "use_playwright": True,
                                "recommended_start_urls": ["https://brand.com/collections/all"],
                                "product_keywords": ["/products/"],
                                "custom_selectors": {
                                    "product_name": "h1.product-title",
                                    "sku": "[data-product-sku]",
                                    "price": ".price__regular"
                                }
                            })
                        }
                    ]
                }
            }
        ]
    }
    
    with patch("httpx.Client.post", return_value=mock_response):
        res = service.diagnose_and_heal_vendor(
            vendor_name="BrandAI",
            target_url="https://brand.com/products/item-1",
            raw_html="<html><body><h1>Test Item</h1></body></html>",
            api_key="mock-api-key"
        )
        assert res["ok"] is True
        assert res["diagnosis"]["use_playwright"] is True
        assert res["diagnosis"]["custom_selectors"]["product_name"] == "h1.product-title"
