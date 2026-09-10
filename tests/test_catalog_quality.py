"""Catalog quality gate: ingestible rows, real מק״ט coverage, and SKU dedupe."""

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
