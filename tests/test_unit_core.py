from pipeline.config import SiteConfig
from pipeline.crawler import (
    extract_links,
    extract_links_from_embedded_data,
    is_download_link,
    norm_url,
    parse_product_page,
    same_host,
    safe_filename,
)
from pipeline.crawler.zendesk import (
    contextual_article_title,
    is_cloudflare_challenge_html,
    is_cloudflare_challenge_response,
    list_help_center_articles,
    parse_help_center_target,
)
from pipeline.glassix import build_snippet, chunk_text, export_vendor_products_txt, fingerprint, pick_category_id
from pipeline.storage import load_jsonl, load_sync_state, save_sync_state, write_jsonl


def test_norm_url_and_download_helpers() -> None:
    assert norm_url("//example.com/a") == "https://example.com/a"
    assert is_download_link("https://a.com/file.pdf?x=1")
    assert not is_download_link("https://a.com/page")


def test_same_host() -> None:
    assert same_host("https://a.example.com/x", ["example.com"])
    assert not same_host("https://evil.com/x", ["example.com"])


def test_parse_help_center_target() -> None:
    target = parse_help_center_target(
        "https://support.roborock.com/hc/en-us/categories/360001116932?sid=360002673932&label=saros%20z70"
    )
    assert target is not None
    assert target.base_url == "https://support.roborock.com"
    assert target.locale == "en-us"
    assert target.kind == "categories"
    assert target.object_id == "360001116932"
    assert target.section_id == "360002673932"
    assert target.label_filter == "saros z70"


def test_is_cloudflare_challenge_response() -> None:
    body = "<html><title>Just a moment...</title><body>Cloudflare challenge-platform cf-ray</body></html>"
    assert is_cloudflare_challenge_html(body)
    assert is_cloudflare_challenge_response(403, body)
    assert not is_cloudflare_challenge_response(200, body)
    assert not is_cloudflare_challenge_response(403, "<html>access denied</html>")


def test_zendesk_article_listing_stays_in_category_and_host(monkeypatch) -> None:
    first = "https://help.example.com/api/v2/help_center/he/categories/123/articles.json?page[size]=100"
    second = "https://help.example.com/api/v2/help_center/he/categories/123/articles.json?page[after]=next"
    payloads = {
        first: {"articles": [{"html_url": "https://help.example.com/hc/he/articles/1", "title": "ניקוי המסנן", "body": "A", "section_id": 77},
                             {"html_url": "https://other.example.com/hc/he/articles/2", "title": "JIMMY", "body": "B"}],
                "meta": {"has_more": True}, "links": {"next": second}},
        second: {"articles": [{"html_url": "https://help.example.com/hc/he/articles/3", "title": "JIMMY", "body": "C"}],
                 "meta": {"has_more": False}, "links": {}},
        "https://help.example.com/api/v2/help_center/he/sections/77.json":
            {"section": {"name": "Jimmy H11 Pro"}},
    }

    class Response:
        status_code = 200

        def __init__(self, payload):
            self.payload = payload

        def json(self):
            return self.payload

    monkeypatch.setattr("pipeline.crawler.zendesk.fetch", lambda _session, url: Response(payloads[url]))
    articles, limited = list_help_center_articles(None, "https://help.example.com/hc/he/categories/123-JIMMY",
                                                  ["help.example.com"], 10)
    assert [row["html_url"].rsplit("/", 1)[-1] for row in articles] == ["1", "3"]
    assert not limited
    assert contextual_article_title("JIMMY", articles[0]) == "JIMMY | H11 Pro | ניקוי המסנן"


def test_zendesk_listing_marks_unsafe_pagination_as_incomplete(monkeypatch) -> None:
    class Response:
        status_code = 200

        def json(self):
            return {"articles": [{"html_url": "https://help.example.com/hc/he/articles/1", "title": "Filter"}],
                    "meta": {"has_more": True}, "links": {"next": "https://other.example.com/articles.json"}}

    monkeypatch.setattr("pipeline.crawler.zendesk.fetch", lambda *_args: Response())
    articles, limited = list_help_center_articles(None, "https://help.example.com/hc/he/categories/123-JIMMY",
                                                  ["help.example.com"], 10)
    assert len(articles) == 1
    assert limited is True


def test_extract_links_and_safe_filename() -> None:
    html = '<a href="/a">A</a><a href="mailto:x@y.com">M</a><a href="https://x.com/b">B</a>'
    links = extract_links("https://example.com/root", html)
    assert "https://example.com/a" in links
    assert "https://x.com/b" in links
    assert all(not link.startswith("mailto:") for link in links)
    assert safe_filename("a/b:c*d") == "a_b_c_d"
    assert safe_filename("CON.pdf").lower() != "con.pdf"
    assert safe_filename("..") == "file"


def test_extract_links_from_embedded_data() -> None:
    cfg = SiteConfig(name="Demo", start_urls=["https://example.com"], allowed_hosts=["example.com"])
    html = """
    <html><body>
      <script id="__NEXT_DATA__" type="application/json">
      {"props":{"pageProps":{"items":[{"url":"/products/p-100"},{"url":"https://example.com/catalog/brochure.pdf"}]}}}
      </script>
    </body></html>
    """
    links = extract_links_from_embedded_data("https://example.com/start", html, cfg)
    assert "https://example.com/products/p-100" in links
    assert "https://example.com/catalog/brochure.pdf" in links


def test_extract_links_from_embedded_data_with_escaped_quotes() -> None:
    cfg = SiteConfig(name="Demo", start_urls=["https://example.com"], allowed_hosts=["example.com"])
    html = r"""
    <html><body>
      <script>
      window.__STATE__ = "{\"cards\":[{\"link\":\"\/products\/x1c\"},{\"link\":\"\/collections\/all\"}]}";
      </script>
    </body></html>
    """
    links = extract_links_from_embedded_data("https://example.com/start", html, cfg)
    assert "https://example.com/products/x1c" in links


def test_parse_product_page() -> None:
    html = """
    <html><head>
      <title>My Product</title>
      <meta name="description" content="desc here">
      <meta property="og:title" content="OG Product">
      <script type="application/ld+json">
        {
          "@type": "Product",
          "name": "P1",
          "sku": "SKU-123",
          "mpn": "MPN-999",
          "gtin13": "7290012345678",
          "productID": "CAT-7788",
          "brand": {"name": "BrandX"},
          "model": "Model-7",
          "offers": {"price": "99.90", "priceCurrency": "USD", "availability": "https://schema.org/InStock"}
        }
      </script>
    </head>
    <body>
      <nav aria-label="breadcrumb"><a>Root</a><a>Cat</a></nav>
      <h1>Product H1</h1>
    </body></html>
    """
    row = parse_product_page("https://example.com/product/p1", html)
    assert row["title"] == "My Product"
    assert row["h1"] == "Product H1"
    assert row["meta_description"] == "desc here"
    assert row["breadcrumbs"] == ["Root", "Cat"]
    assert row["jsonld_products"][0]["name"] == "P1"
    assert row["product_name"] == "P1"
    assert row["catalog_number"] == "CAT-7788"
    assert row["sku"] == "SKU-123"
    assert row["mpn"] == "MPN-999"
    assert row["gtin"] == "7290012345678"
    assert row["brand"] == "BrandX"
    assert row["model"] == "Model-7"
    assert row["price"] == "99.90"
    assert row["price_currency"] == "USD"
    assert row["availability"] == "InStock"
    assert row["source_platform"] == "Web"
    assert row["content_type"] == "web_page"
    assert row["is_product_detail"] is True
    assert "Product H1" in row["product_description"] or "desc here" in row["product_description"]


def test_parse_dirxion_catalog_page() -> None:
    html = """
    <html><head>
      <title>Absorbents-and-Spill-Control-Catalog Brady Media</title>
      <meta name="description" content="Check out our interactive digital publication, powered by Dirxion.">
    </head>
    <body>
      <script>
        var SERVER_QUERY_STRING = 'BookTitle%3DAbsorbents-and-Spill-Control-Catalog%26guide_mode%3Ddefault.php';
        CommandLine.getInstance().set('BookTitle','Absorbents And Spill Control Catalog');
        CommandLine.getInstance().set('BookCode','abs18flx');
      </script>
      <div class="PageContent" style="visibility:hidden">This page intentionally left blank</div>
    </body></html>
    """
    row = parse_product_page("https://catalogs.bradyid.com/Absorbents-and-Spill-Control-Catalog/", html)
    assert row["book_code"] == "abs18flx"
    assert row["book_title"] == "Absorbents And Spill Control Catalog"
    assert row["catalog_number"] == ""
    assert row["product_name"] == "Absorbents And Spill Control Catalog"
    assert row["source_platform"] == "Dirxion"
    assert row["content_type"] == "interactive_catalog"
    assert row["is_product_detail"] is True
    assert "powered by Dirxion" in row["product_description"]


def test_parse_dirxion_prefers_book_code_over_url_slug() -> None:
    html = """
    <html><head>
      <title>M710 Label Printer Brochure Brady Media</title>
      <meta name="description" content="Check out our interactive digital publication, powered by Dirxion.">
    </head>
    <body>
      <script>
        CommandLine.getInstance().set('BookTitle','M710 Label Printer Brochure');
        CommandLine.getInstance().set('BookCode','71023flx');
      </script>
    </body></html>
    """
    row = parse_product_page("https://catalogs.bradyid.com/M710-Label-Printer-Brochure/", html)
    assert row["book_code"] == "71023flx"
    assert row["catalog_number"] == ""
    assert row["catalog_from_url"] is False


def test_parse_product_page_does_not_invent_catalog_from_url() -> None:
    html = """
    <html><head><title>Demo Product</title></head>
    <body><h1>Demo Product</h1></body></html>
    """
    row = parse_product_page("https://example.com/products/ab-12345", html)
    assert row["catalog_number"] == ""
    assert row["is_product_detail"] is True


def test_parse_real_catalog_number_from_jsonld_sku() -> None:
    html = """
    <html><head>
      <title>3 Laminated Padlock</title>
      <script type="application/ld+json">
        {
          "@type": "Product",
          "name": "Model No. 3",
          "sku": "3",
          "mpn": "3",
          "productID": "14691958980975"
        }
      </script>
    </head>
    <body>
      <h1>1-9/16in Wide Laminated Steel Pin Tumbler Padlock</h1>
      <table><tr><th>Product Number</th><td>3</td></tr></table>
    </body></html>
    """
    row = parse_product_page("https://www.masterlock.com/products/product/3", html)
    assert row["sku"] == "3"
    assert row["catalog_number"] == "3"


def test_parse_catalog_number_as_printed_in_title() -> None:
    html = """
    <html><head>
      <title>USB-210: USB-C Rechargeable High Lumen Penlight</title>
      <script type="application/ld+json">
        {
          "@type": "Product",
          "name": "USB-210: USB-C Rechargeable High Lumen Penlight",
          "sku": "USB-210",
          "productID": "8658712232105",
          "gtin13": "017398809948"
        }
      </script>
    </head>
    <body><h1>USB-C Rechargeable High Lumen Penlight</h1></body></html>
    """
    row = parse_product_page("https://www.nightstick.com/products/usb-210", html)
    assert row["catalog_number"] == "USB-210"
    assert row["sku"] == "USB-210"
    assert row["gtin"] == "017398809948"


def test_parse_rejects_false_and_custom_as_catalog_number() -> None:
    html = """
    <html><head><title>Catalogs</title></head>
    <body>
      <h1>Catalogs</h1>
      <script>var meta = {"sku": false, "gtin": "Custom"};</script>
    </body></html>
    """
    row = parse_product_page("https://www.nightstick.com/pages/catalogs", html)
    assert row["catalog_number"] == ""
    assert row["sku"] != "false"
    assert row["gtin"] != "Custom"


def test_parse_hebrew_catalog_label() -> None:
    html = """
    <html><head><title>קסדה</title></head>
    <body>
      <h1>קסדת מגן</h1>
      <p>מספר קטלוגי: BR-4401</p>
    </body></html>
    """
    row = parse_product_page("https://example.com/products/helmet", html)
    assert row["catalog_number"] == "BR-4401"


def test_parse_catalog_number_from_spec_table() -> None:
    html = """
    <html><head><title>Lockout Padlock</title></head>
    <body>
      <h1>Lockout Padlock</h1>
      <table>
        <tr><th>Cat. No.</th><td>102900</td></tr>
        <tr><th>Color</th><td>Red</td></tr>
      </table>
    </body></html>
    """
    row = parse_product_page("https://example.com/products/lockout", html)
    assert row["catalog_number"] == "102900"


def test_parse_product_page_listing_like_page() -> None:
    links = "".join(f'<a href="/products/item-{i}">Item {i}</a>' for i in range(1, 12))
    html = f"<html><head><title>All Products</title></head><body>{links}</body></html>"
    row = parse_product_page("https://example.com/collections/all-products", html)
    assert row["is_product_detail"] is False


def test_parse_product_page_collection_heading_is_listing() -> None:
    html = "<html><head><title>3D Printers</title></head><body><h1>3D Printers</h1><a href='/about'>About</a></body></html>"
    row = parse_product_page("https://example.com/collections/3d-printers", html)
    assert row["is_product_detail"] is False


def test_parse_product_page_deep_products_url_is_kept() -> None:
    links = "".join(f'<a href="/products/item-{i}">Item {i}</a>' for i in range(1, 20))
    html = f"<html><head><title>Arka</title></head><body><h1>Arka</h1>{links}</body></html>"
    row = parse_product_page("https://www.daken.it/en/products/truck-trailer-en/plastic-line/toolboxes/arka-en/", html)
    assert row["is_product_detail"] is True


def test_parse_product_page_shallow_products_url_is_kept() -> None:
    links = "".join(f'<a href="/products/item-{i}">Item {i}</a>' for i in range(1, 20))
    html = f"<html><head><title>Arka</title></head><body><h1>Arka</h1>{links}</body></html>"
    row = parse_product_page("https://example.com/products/arka", html)
    assert row["is_product_detail"] is True


def test_parse_product_page_hub_many_links() -> None:
    links = "".join(f'<a href="/catalog-{i}">Catalog {i}</a>' for i in range(1, 35))
    html = f"<html><head><title>Bookshelf</title></head><body>{links}</body></html>"
    row = parse_product_page("https://catalogs.example.com/BookshelfView/", html)
    assert row["is_product_detail"] is False


def test_fingerprint_and_chunking() -> None:
    assert fingerprint("a", "b") == fingerprint("a", "b")
    assert fingerprint("a", "b") != fingerprint("a", "c")
    chunks = chunk_text("x" * 25000, max_chars=12000)
    assert len(chunks) == 3
    assert sum(len(c) for c in chunks) == 25000


def test_pick_category_id() -> None:
    categories = [{"id": "1", "name": "Nightstick"}, {"id": "2", "name": "Brady Safety"}]
    assert pick_category_id(categories, "Nightstick") == "1"
    assert pick_category_id(categories, "Brady") == "2"


def test_build_snippet_structured_txt() -> None:
    item = {
        "url": "https://example.com/p/1",
        "product_name": "Fire Helmet",
        "catalog_number": "FH-1",
        "sku": "SKU-FH1",
        "mpn": "MPN-FH1",
        "brand": "SafeBrand",
        "meta_description": "Helmet for industrial safety",
        "product_description": "Helmet for industrial safety",
        "key_features": ["Flame resistant shell", "Lightweight"],
        "specifications_text": "Weight: 420g | Material: Composite",
        "breadcrumbs": ["PPE", "Head Protection"],
        "jsonld_products": [{"@type": "Product", "name": "Fire Helmet"}],
    }
    title, full_text = build_snippet("DemoVendor", item, "en-US")
    assert title == "DemoVendor | Fire Helmet"
    assert "Product Name: Fire Helmet" in full_text
    assert "Catalog Number: FH-1" in full_text
    assert "SKU: SKU-FH1" in full_text
    assert "MPN: MPN-FH1" in full_text
    assert "Category Path: DemoVendor" in full_text
    assert "Source Breadcrumbs: PPE > Head Protection" in full_text
    assert "Key Features: Flame resistant shell | Lightweight" in full_text
    assert "Specifications: Weight: 420g | Material: Composite" in full_text
    assert "JSON-LD Product Data" not in full_text
    assert "OpenGraph Data" not in full_text


def test_build_snippet_uses_real_catalog_number() -> None:
    item = {
        "url": "https://example.com/products/ab-7788",
        "product_name": "Demo Item",
        "catalog_number": "AB-7788",
        "sku": "AB-7788",
    }
    _title, full_text = build_snippet("DemoVendor", item, "en-US")
    assert "Catalog Number: AB-7788" in full_text


def test_export_vendor_products_txt(tmp_path) -> None:
    items = [
        {"url": "https://example.com/p/1", "product_name": "P1", "catalog_number": "C1"},
        {"url": "https://example.com/p/2", "product_name": "P2", "catalog_number": "C2"},
    ]
    path = tmp_path / "products_for_glassix.txt"
    export_vendor_products_txt("DemoVendor", items, "en-US", str(path))
    text = path.read_text(encoding="utf-8")
    assert "================ Product 1 ================" in text
    assert "Product Name: P1" in text
    assert "Catalog Number: C2" in text


def test_sync_state_roundtrip(tmp_path) -> None:
    path = tmp_path / "state.json"
    save_sync_state(str(path), {"fingerprint_to_id": {"a": "1"}, "fingerprint_to_checksum": {"a": "x"}})
    loaded = load_sync_state(str(path))
    assert loaded["fingerprint_to_id"]["a"] == "1"
    assert loaded["fingerprint_to_checksum"]["a"] == "x"


def test_jsonl_roundtrip(tmp_path) -> None:
    path = tmp_path / "rows.jsonl"
    write_jsonl(str(path), [{"url": "a"}, {"url": "b"}])
    rows = load_jsonl(str(path))
    assert [r["url"] for r in rows] == ["a", "b"]
