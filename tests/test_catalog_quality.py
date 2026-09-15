"""Catalog quality gate: ingestible rows, real מק״ט coverage, and SKU dedupe."""

import json

from backend.services.catalog_quality import (
    COVERAGE_THRESHOLD_PCT,
    catalog_number_of,
    dedupe_products,
    is_ingestible_product,
    is_listing_page,
    measure_company,
    measure_rows,
    read_catalog,
)


def test_listing_page_is_not_ingestible() -> None:
    listing = {
        "is_product_detail": False,
        "product_name": "All USB hubs",
        "url": "https://vendor.example/collections/usb",
        "sku": "USB-210",
    }
    assert is_listing_page(listing) is True
    assert is_ingestible_product(listing) is False


def test_gtin_and_custom_are_not_coverage() -> None:
    gtin_row = {
        "is_product_detail": True,
        "product_name": "Barcode-only item",
        "url": "https://vendor.example/p/gtin",
        "sku": "1234567890123",
    }
    custom_row = {
        "is_product_detail": True,
        "product_name": "Placeholder sku",
        "url": "https://vendor.example/p/custom",
        "sku": "Custom",
    }
    assert catalog_number_of(gtin_row) == ""
    assert catalog_number_of(custom_row) == ""

    stats = measure_rows([gtin_row, custom_row])
    assert stats["products_total"] == 2
    assert stats["catalog_covered"] == 0
    assert stats["catalog_coverage_pct"] == 0.0


def test_usb_210_counts_as_coverage() -> None:
    row = {
        "is_product_detail": True,
        "product_name": "USB Hub",
        "url": "https://vendor.example/p/usb-210",
        "sku": "USB-210",
    }
    assert catalog_number_of(row) == "USB-210"

    stats = measure_rows([row])
    assert stats["products_total"] == 1
    assert stats["catalog_covered"] == 1
    assert stats["catalog_coverage_pct"] == 100.0
    assert stats["needs_heal"] is False


def test_needs_heal_when_coverage_below_threshold_or_empty() -> None:
    assert COVERAGE_THRESHOLD_PCT == 60.0

    empty = measure_rows([])
    assert empty["products_total"] == 0
    assert empty["needs_heal"] is True

    only_listings = measure_rows(
        [
            {
                "is_product_detail": False,
                "product_name": "Category",
                "url": "https://vendor.example/c/usb",
                "sku": "USB-210",
            }
        ]
    )
    assert only_listings["products_total"] == 0
    assert only_listings["needs_heal"] is True

    covered = {
        "is_product_detail": True,
        "product_name": "USB Hub",
        "url": "https://vendor.example/p/usb-210",
        "sku": "USB-210",
    }
    missing = {
        "is_product_detail": True,
        "product_name": "No printed catalog number",
        "url": "https://vendor.example/p/other",
        "sku": "Custom",
    }
    half = measure_rows([covered, missing])
    assert half["products_total"] == 2
    assert half["catalog_covered"] == 1
    assert half["catalog_coverage_pct"] == 50.0
    assert half["catalog_coverage_pct"] < COVERAGE_THRESHOLD_PCT
    assert half["needs_heal"] is True

    full = measure_rows([covered, {**covered, "url": "https://vendor.example/p/usb-210-b", "sku": "USB-211"}])
    assert full["catalog_coverage_pct"] == 100.0
    assert full["needs_heal"] is False


def test_dedupe_products_keeps_one_row_per_catalog_number() -> None:
    first = {
        "is_product_detail": True,
        "product_name": "USB Hub thin",
        "url": "https://vendor.example/p/usb-210-a",
        "sku": "USB-210",
        "product_description": "short",
    }
    richer = {
        "is_product_detail": True,
        "product_name": "USB Hub full",
        "url": "https://vendor.example/p/usb-210-b",
        "sku": "USB-210",
        "image_url": "https://vendor.example/img/usb-210.jpg",
        "product_description": "longer description with specs",
    }
    other = {
        "is_product_detail": True,
        "product_name": "USB Hub 211",
        "url": "https://vendor.example/p/usb-211",
        "sku": "USB-211",
    }
    listing = {
        "is_product_detail": False,
        "product_name": "USB collection",
        "url": "https://vendor.example/collections/usb",
        "sku": "USB-210",
    }

    out = dedupe_products([listing, first, richer, other], company_id="acme")
    cats = [catalog_number_of(row) for row in out]
    assert cats.count("USB-210") == 1
    assert "USB-211" in cats
    assert len(out) == 2
    kept = next(row for row in out if catalog_number_of(row) == "USB-210")
    assert kept.get("product_name") == "USB Hub full"


def test_read_catalog_counts_malformed_lines_in_one_pass(tmp_path) -> None:
    """Blank lines are ignored; unparseable lines and non-objects are malformed."""
    path = tmp_path / "products.jsonl"
    path.write_text(
        '{"catalog_number":"ABC-123","title":"ok","is_product_detail":true,"url":"u1"}\n'
        "\n"
        "not json at all\n"
        "[1,2,3]\n"
        "   \n"
        '{"catalog_number":"XY-9","title":"two","is_product_detail":true,"url":"u2"}\n'
        '"just a string"\n',
        encoding="utf-8",
    )
    rows, malformed = read_catalog(path)
    assert [row["catalog_number"] for row in rows] == ["ABC-123", "XY-9"]
    assert malformed == 3


def test_read_catalog_missing_file_is_empty(tmp_path) -> None:
    assert read_catalog(tmp_path / "absent.jsonl") == ([], 0)


def test_read_catalog_reparses_after_the_file_changes(tmp_path) -> None:
    """Parsing is cached on the file's identity, so a crawl must invalidate it."""
    path = tmp_path / "products.jsonl"
    path.write_text('{"catalog_number":"A-1","is_product_detail":true,"url":"u1"}\n', encoding="utf-8")
    assert len(read_catalog(path)[0]) == 1
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"catalog_number":"A-2","is_product_detail":true,"url":"u2"}\n')
    assert len(read_catalog(path)[0]) == 2


def test_measure_company_reflects_a_rewritten_catalog(tmp_path) -> None:
    """The rolled-up measurement is cached too; an ingest must not serve stale numbers."""
    vendor = tmp_path / "companies" / "acme" / "V1"
    vendor.mkdir(parents=True)
    products = vendor / "products.jsonl"
    products.write_text('{"catalog_number":"A-1","is_product_detail":true,"url":"u1"}\n', encoding="utf-8")
    assert measure_company("acme", out_root=str(tmp_path))["products_total"] == 1

    with products.open("a", encoding="utf-8") as handle:
        handle.write('{"catalog_number":"A-2","is_product_detail":true,"url":"u2"}\n')
    assert measure_company("acme", out_root=str(tmp_path))["products_total"] == 2


def test_measure_company_result_is_not_shared_between_callers(tmp_path) -> None:
    """A caller mutating the returned report must not corrupt the cached copy."""
    vendor = tmp_path / "companies" / "acme" / "V1"
    vendor.mkdir(parents=True)
    (vendor / "products.jsonl").write_text(
        '{"catalog_number":"A-1","is_product_detail":true,"url":"u1"}\n', encoding="utf-8")

    first = measure_company("acme", out_root=str(tmp_path))
    first["products_total"] = 999
    first["indexes"][0]["vendor"] = "tampered"

    second = measure_company("acme", out_root=str(tmp_path))
    assert second["products_total"] == 1
    assert second["indexes"][0]["vendor"] == "V1"


def _write(path, *rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


PAGE = {"url": "https://x.test/a", "title": "Guide", "markdown": "# Guide\n\nText.",
        "word_count": 120, "tables": 2, "images": [{"url": "https://x.test/i.png", "alt": "d"}]}


def test_a_content_source_is_not_judged_by_catalog_coverage(tmp_path) -> None:
    """It has no part numbers. Measured as a catalog it would read 0% coverage and be
    flagged for healing, which also blocks the company's ingest."""
    _write(tmp_path / "companies" / "acme" / "docs" / "pages.jsonl", PAGE,
           {**PAGE, "url": "https://x.test/b", "word_count": 80, "tables": 0, "images": []})

    report = measure_company("acme", out_root=str(tmp_path))
    source = report["indexes"][0]

    assert source["kind"] == "content"
    assert source["pages_total"] == 2
    assert source["page_words"] == 200
    assert source["tables_total"] == 2
    assert source["images_total"] == 1
    assert source["needs_heal"] is False
    # The company-level gate must let a content-only tenant through.
    assert report["needs_heal"] is False
    assert report["pages_total"] == 2


def test_a_content_source_that_captured_nothing_needs_attention(tmp_path) -> None:
    (tmp_path / "companies" / "acme" / "docs").mkdir(parents=True)
    (tmp_path / "companies" / "acme" / "docs" / "pages.jsonl").write_text("", encoding="utf-8")

    report = measure_company("acme", out_root=str(tmp_path))

    assert report["indexes"][0]["needs_heal"] is True
    assert report["weak_vendors"] == ["docs"]
    assert report["needs_heal"] is True


def test_catalog_and_content_sources_coexist(tmp_path) -> None:
    """A weak catalog still fails the gate; the content source neither helps nor hides it."""
    _write(tmp_path / "companies" / "acme" / "docs" / "pages.jsonl", PAGE)
    _write(tmp_path / "companies" / "acme" / "parts" / "products.jsonl",
           {"is_product_detail": True, "product_name": "Lock", "url": "https://x.test/p1"})

    report = measure_company("acme", out_root=str(tmp_path))
    kinds = {item["vendor"]: item.get("kind", "catalog") for item in report["indexes"]}

    assert kinds == {"docs": "content", "parts": "catalog"}
    assert report["pages_total"] == 1
    # The catalog row carries no real part number, so coverage is 0 and the gate holds.
    assert report["needs_heal"] is True
    assert "parts" in report["weak_vendors"] and "docs" not in report["weak_vendors"]


def test_an_enabled_source_that_was_never_crawled_does_not_block_the_others(tmp_path, monkeypatch) -> None:
    """Crawling one new source (a single PDF) must publish even while another enabled
    source has never been crawled: that source has lost nothing."""
    from backend.core.config import settings

    run = tmp_path / "_runs" / "r1"
    _write(run / "companies" / "acme" / "pdf" / "pages.jsonl", PAGE)
    monkeypatch.setattr(settings, "OUT_ROOT", tmp_path)

    report = measure_company("acme", out_root=str(run), vendor_names=["pdf", "manuals"])
    by_name = {item["vendor"]: item for item in report["indexes"]}

    assert by_name["manuals"]["kind"] == "not_crawled" and by_name["manuals"]["needs_heal"] is False
    assert report["weak_vendors"] == []
    assert report["needs_heal"] is False
    assert report["pages_total"] == 1


def test_a_source_that_had_data_and_came_back_empty_still_blocks(tmp_path, monkeypatch) -> None:
    from backend.core.config import settings

    _write(tmp_path / "companies" / "acme" / "manuals" / "pages.jsonl", PAGE)  # published before
    run = tmp_path / "_runs" / "r2"
    _write(run / "companies" / "acme" / "pdf" / "pages.jsonl", PAGE)
    monkeypatch.setattr(settings, "OUT_ROOT", tmp_path)

    report = measure_company("acme", out_root=str(run), vendor_names=["pdf", "manuals"])

    assert "manuals" in report["weak_vendors"]
    assert report["needs_heal"] is True


def test_content_metrics_refresh_when_pages_are_rewritten(tmp_path) -> None:
    """measure_company is cached on file identity; pages.jsonl must be part of it."""
    pages = tmp_path / "companies" / "acme" / "docs" / "pages.jsonl"
    _write(pages, PAGE)
    assert measure_company("acme", out_root=str(tmp_path))["pages_total"] == 1

    _write(pages, PAGE, {**PAGE, "url": "https://x.test/b"})
    assert measure_company("acme", out_root=str(tmp_path))["pages_total"] == 2
