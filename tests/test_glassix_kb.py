"""A company's Glassix knowledge base: settings, connection test and pushes, with Glassix faked."""

import json

import pytest

from backend.core.config import settings
from backend.services import configuration_history
from backend.services.glassix_kb import GlassixConfigError, GlassixKnowledgeBase
from pipeline.glassix import GlassixApiError

FULL = {"enabled": True, "workspace": "acme", "api_key": "fixture-key", "api_secret": "fixture-secret", "user_name": "api@fixture.invalid"}


class FakeGlassix:
    def __init__(self, categories=("Shop", "Help"), reject=False):
        self.categories = [{"id": f"cat-{name}", "name": name} for name in categories]
        self.reject = reject
        self.created, self.updated = [], []

    def __call__(self, workspace, api_key, api_secret, user_name):
        self.credentials = (workspace, api_key, api_secret, user_name)
        return self

    def get_token(self):
        if self.reject:
            raise GlassixApiError(401, "/token/get", "denied")
        return "token"

    def list_categories(self, force_refresh=False):
        self.get_token()
        return self.categories

    def create_content(self, payload):
        self.created.append(payload)
        return {"id": f"content-{len(self.created)}"}

    def update_content(self, content_id, payload):
        self.updated.append((content_id, payload))
        return {}


@pytest.fixture
def kb(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path / "state")
    monkeypatch.setattr(settings, "OUT_ROOT", tmp_path / "out")
    service = GlassixKnowledgeBase()
    service.client_factory = FakeGlassix()
    return service


def write_catalog(products, pages):
    shop = settings.OUT_ROOT / "companies" / "acme" / "Shop"
    help_dir = settings.OUT_ROOT / "companies" / "acme" / "Help"
    shop.mkdir(parents=True, exist_ok=True)
    help_dir.mkdir(parents=True, exist_ok=True)
    (shop / "products.jsonl").write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in products), encoding="utf-8")
    (help_dir / "pages.jsonl").write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in pages), encoding="utf-8")


def product(name, url):
    return {"product_name": name, "url": url, "product_description": f"{name} description"}


def page(title, url):
    body = " ".join(["The lock opens with the key and closes by turning it back."] * 8)
    return {"url": url, "title": title, "markdown": f"# {title}\n\n{body}", "word_count": 90}


def test_secrets_never_come_back_and_a_blank_keeps_them(kb):
    kb.save_config("acme", {**FULL, "workspace": "https://Acme.glassix.com/"})
    public = kb.public_config("acme")
    assert public["workspace"] == "acme"
    assert "api_key" not in public and "api_secret" not in public
    assert public["has_api_key"] and public["has_api_secret"]
    kb.save_config("acme", {"api_key": "", "api_secret": "", "lang": "he-IL"})
    assert kb.get_config("acme")["api_key"] == "fixture-key"
    assert kb.get_config("acme")["lang"] == "he-IL"


def test_settings_are_checked(kb):
    with pytest.raises(GlassixConfigError):
        kb.save_config("acme", {"enabled": True, "workspace": "acme"})
    with pytest.raises(GlassixConfigError):
        kb.save_config("acme", {**FULL, "lang": "hebrew"})
    with pytest.raises(GlassixConfigError):
        kb.save_config("acme", {**FULL, "category_map": "{not json"})
    kb.save_config("acme", {**FULL, "category_map": '{"Shop": "Products"}'})
    assert kb.get_config("acme")["category_map"] == {"Shop": "Products"}


def test_server_settings_are_copied_without_reaching_the_browser(kb, monkeypatch):
    for name, value in {"GLASSIX_WORKSPACE": "envspace", "GLASSIX_API_KEY": "env-key", "GLASSIX_API_SECRET": "env-secret",
                        "GLASSIX_USER_NAME": "env@fixture.invalid", "GLASSIX_CATEGORY_MAP": '{"Shop": "Store"}'}.items():
        monkeypatch.setenv(name, value)
    kb.save_config("acme", {"import_env": True, "enabled": True})
    config = kb.get_config("acme")
    assert (config["workspace"], config["api_key"], config["category_map"]) == ("envspace", "env-key", {"Shop": "Store"})


def test_connection_test_lists_categories_or_says_why_not(kb):
    kb.save_config("acme", FULL)
    assert kb.test_connection("acme") == {"ok": True, "categories": ["Help", "Shop"]}
    kb.client_factory = FakeGlassix(reject=True)
    result = kb.test_connection("acme", {"api_key": "typed-but-unsaved"})
    assert not result["ok"] and "401" in result["error"]
    assert kb.client_factory.credentials[1] == "typed-but-unsaved"


def test_push_sends_products_and_pages_and_skips_what_did_not_change(kb):
    write_catalog([product("Lock", "https://fixture.invalid/lock"), product("Hinge", "https://fixture.invalid/hinge")],
                  [page("Opening the lock", "https://fixture.invalid/help/open")])
    kb.save_config("acme", FULL)
    fake = kb.client_factory
    first = kb.push("acme")
    assert first["state"] == "done"
    assert (first["created"], first["products"], first["pages"]) == (3, 2, 1)
    assert {payload["categoryId"] for payload in fake.created} == {"cat-Shop", "cat-Help"}
    assert any("Opening the lock" in payload["fullText"] for payload in fake.created)

    second = kb.push("acme")
    assert (second["created"], second["updated"], second["skipped"]) == (0, 0, 3)

    write_catalog([product("Lock", "https://fixture.invalid/lock"), {**product("Hinge", "https://fixture.invalid/hinge"), "product_description": "Now in black"}],
                  [page("Opening the lock", "https://fixture.invalid/help/open")])
    third = kb.push("acme")
    assert (third["updated"], third["skipped"]) == (1, 2)


def test_push_reports_categories_missing_in_glassix(kb):
    write_catalog([product("Lock", "https://fixture.invalid/lock")], [page("Opening the lock", "https://fixture.invalid/help/open")])
    kb.client_factory = FakeGlassix(categories=("Help",))
    kb.save_config("acme", {**FULL, "include_pages": False, "category_map": {"Shop": "Store"}})
    result = kb.push("acme")
    assert result["state"] == "done_with_errors"
    assert result["missing_categories"] == ["Store"] and result["pages"] == 0


def test_push_refuses_when_switched_off(kb):
    with pytest.raises(GlassixConfigError):
        kb.push("acme")


def test_history_keeps_the_connection_with_secrets_hidden(kb, monkeypatch):
    monkeypatch.setattr("backend.services.glassix_kb.glassix_kb", kb)
    kb.save_config("acme", FULL)
    kb.save_config("acme", {"workspace": "other"})
    row = next(item for item in configuration_history.history("acme") if item["domain"] == "glassix")
    detail = configuration_history.detail("acme", row["id"])
    assert "fixture-secret" not in json.dumps(detail)
    configuration_history.restore("acme", row["id"], "before", detail["current_hash"])
    assert kb.get_config("acme")["workspace"] == "acme" and kb.get_config("acme")["api_secret"] == "fixture-secret"
