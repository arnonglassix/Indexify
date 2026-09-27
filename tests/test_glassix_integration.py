import time

import pytest

from pipeline.glassix import GlassixApiError, GlassixClient, RateLimitedGlassixError, _upsert_content


class FakeResponse:
    def __init__(self, status_code: int, text: str, payload=None):
        self.status_code = status_code
        self.text = text
        self._payload = payload if payload is not None else {}

    def json(self):
        return self._payload


class FakeSyncClient:
    def __init__(self):
        self.created = []
        self.updated = []

    def update_content(self, content_id, payload):
        self.updated.append((content_id, payload))
        raise GlassixApiError(404, "/contents/update", "missing")

    def create_content(self, payload):
        self.created.append(payload)
        return {"id": "new-id"}


def test_upsert_recreates_when_missing_remote():
    client = FakeSyncClient()
    fp_to_id = {"fp": "old-id"}
    fp_to_checksum = {}

    outcome = _upsert_content(
        client=client,
        fp_to_id=fp_to_id,
        fp_to_checksum=fp_to_checksum,
        chunk_fp="fp",
        payload={"title": "t", "fullText": "x", "categoryId": "c"},
        payload_checksum="abc",
    )

    assert outcome == "created"
    assert fp_to_id["fp"] == "new-id"
    assert fp_to_checksum["fp"] == "abc"


def test_a_429_is_raised_for_the_caller_to_wait_out_not_retried_at_once(monkeypatch):
    # Glassix counts its limit per minute, so retrying within seconds only spends more
    # of the same minute; the push waits for the next window and resends (glassix_kb).
    client = GlassixClient("ws", "k", "s", "u")
    client._token = "token"
    client._token_expiry_epoch = time.time() + 3600

    calls = {"count": 0}

    def fake_request(method, url, headers, json=None, params=None, timeout=60):
        calls["count"] += 1
        return FakeResponse(429, "rate limit")

    monkeypatch.setattr(client._session, "request", fake_request)

    with pytest.raises(RateLimitedGlassixError):
        client._request("GET", "/test")
    assert calls["count"] == 1



def test_a_product_sent_to_glassix_carries_the_crawlers_catalog_number():
    """Glassix and search must name a product by the same catalog number."""
    from pipeline.crawler.parse import ensure_catalog_number
    from pipeline.glassix import _product_profile

    items = [
        {"url": "https://x.test/p/1", "catalog_number": " AB-1234. ", "sku": "SKU-9"},
        {"url": "https://x.test/p/2", "catalog_number": "N/A", "sku": "7290012345678", "mpn": "MPN-55"},
        {"url": "https://x.test/p/3", "catalog_number": "", "sku": "", "mpn": ""},
        {"url": "https://x.test/p/4", "jsonld_products": [{"sku": "JX-77", "offers": [{"availability": "https://schema.org/InStock"}]}]},
    ]
    for item in items:
        crawler_row = {key: item.get(key, "") for key in ("catalog_number", "sku", "mpn")}
        if item.get("jsonld_products"):
            crawler_row["sku"] = item["jsonld_products"][0]["sku"]
        expected = ensure_catalog_number(crawler_row)
        assert _product_profile(item, "Vendor")["catalog_number"] == expected
    assert _product_profile(items[3], "Vendor")["availability"] == "InStock"
