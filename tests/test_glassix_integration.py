import time

from pipeline.glassix import GlassixApiError, GlassixClient, _upsert_content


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


def test_request_retries_on_429(monkeypatch):
    client = GlassixClient("ws", "k", "s", "u")
    client._token = "token"
    client._token_expiry_epoch = time.time() + 3600

    calls = {"count": 0}

    def fake_request(method, url, headers, json=None, params=None, timeout=60):
        calls["count"] += 1
        if calls["count"] == 1:
            return FakeResponse(429, "rate limit")
        return FakeResponse(200, "ok", payload={"ok": True})

    monkeypatch.setattr(client._session, "request", fake_request)

    response = client._request("GET", "/test")
    assert response.status_code == 200
    assert calls["count"] == 2

