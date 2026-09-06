import pytest

from pipeline.config import (
    build_vendor_configs,
    load_vendor_definitions,
    normalize_vendor_definitions,
    save_vendor_definitions,
)


def test_load_vendor_definitions_defaults_when_file_missing(tmp_path, monkeypatch):
    vendors_path = tmp_path / "vendors.json"
    monkeypatch.setenv("CATALOG_VENDORS_FILE", str(vendors_path))

    rows = load_vendor_definitions()

    assert any(item["name"] == "Nightstick" for item in rows)
    assert not vendors_path.exists()


def test_save_and_load_vendor_definitions_roundtrip(tmp_path, monkeypatch):
    vendors_path = tmp_path / "vendors.json"
    monkeypatch.setenv("CATALOG_VENDORS_FILE", str(vendors_path))

    saved = save_vendor_definitions(
        [
            {
                "name": "DemoBrand",
                "start_urls": ["https://example.com/catalog"],
                "allowed_hosts": ["example.com", "www.example.com"],
                "use_playwright": True,
            }
        ]
    )
    loaded = load_vendor_definitions()
    configs = build_vendor_configs()

    assert vendors_path.exists()
    assert saved == loaded
    assert loaded[0]["name"] == "DemoBrand"
    assert loaded[0]["max_pages"] == 1200
    assert loaded[0]["max_depth"] == 4
    assert len(configs) == 1
    assert configs[0].name == "DemoBrand"
    assert configs[0].start_urls == ["https://example.com/catalog"]
    assert configs[0].allowed_hosts == ["example.com", "www.example.com"]
    assert configs[0].use_playwright is True


def test_normalize_vendor_definitions_rejects_duplicate_names():
    with pytest.raises(RuntimeError, match="Duplicate vendor name"):
        normalize_vendor_definitions(
            [
                {"name": "Demo", "start_urls": ["https://a.com"]},
                {"name": "demo", "start_urls": ["https://b.com"]},
            ]
        )


def test_normalize_vendor_definitions_normalizes_allowed_hosts():
    rows = normalize_vendor_definitions(
        [
            {
                "name": "Demo",
                "start_urls": ["https://catalogs.bradyid.com/BookshelfView/"],
                "allowed_hosts": ["https://www.bradyid.com/"],
            }
        ]
    )
    assert "www.bradyid.com" in rows[0]["allowed_hosts"]
    assert "catalogs.bradyid.com" in rows[0]["allowed_hosts"]
