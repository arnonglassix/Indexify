"""A company's Glassix knowledge base: settings, connection test and pushes, with Glassix faked."""

import json

import pytest

from backend.core.config import settings
from backend.services import configuration_history
from backend.services.glassix_kb import GlassixConfigError, GlassixKnowledgeBase, explain, plain_text
from pipeline.glassix import GlassixApiError, RateLimitedGlassixError

FULL = {"enabled": True, "workspace": "acme", "api_key": "fixture-key", "api_secret": "fixture-secret", "user_name": "api@fixture.invalid"}
NOT_IN_DEPARTMENT = '{"message":"The user api@api.com doesn\'t exist or is not in this department."}'


class FakeGlassix:
    def __init__(self, categories=("Shop", "Help"), reject=None):
        self.categories = [{"id": f"cat-{name}", "name": name} for name in categories]
        self.reject = reject
        self.created, self.updated = [], []

    def __call__(self, workspace, api_key, api_secret, user_name):
        self.credentials = (workspace, api_key, api_secret, user_name)
        return self

    def get_token(self):
        if self.reject:
            raise GlassixApiError(400, "/token/get", self.reject)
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
    kb.save_config("acme", {"api_key": "", "api_secret": "", "lang": "en"})
    assert kb.get_config("acme")["api_key"] == "fixture-key"
    assert kb.get_config("acme")["lang"] == "en"


def test_settings_are_checked(kb):
    with pytest.raises(GlassixConfigError):
        kb.save_config("acme", {"enabled": True, "workspace": "acme"})
    with pytest.raises(GlassixConfigError):
        kb.save_config("acme", {**FULL, "lang": "hebrew"})
    with pytest.raises(GlassixConfigError):
        kb.save_config("acme", {**FULL, "category_map": "{not json"})
    kb.save_config("acme", {**FULL, "category_map": '{"Shop": "Products"}'})
    assert kb.get_config("acme")["category_map"] == {"Shop": "Products"}


def test_dismiss_last_result_keeps_diagnostics_and_new_push_reopens_it(kb):
    old = {"state": "done_with_errors", "failed": 104, "missing_categories": ["garmin_manuals"]}
    kb._write_status("acme", old)
    dismissed = kb.dismiss_status("acme")
    assert dismissed["dismissed_at"] > 0
    assert dismissed["failed"] == 104
    assert dismissed["missing_categories"] == ["garmin_manuals"]
    assert kb.status("acme") == dismissed

    kb._write_status("acme", {"state": "running"})
    with pytest.raises(GlassixConfigError):
        kb.dismiss_status("acme")
    kb._write_status("acme", {"state": "done", "failed": 0})
    assert "dismissed_at" not in kb.status("acme")


def test_server_settings_are_copied_without_reaching_the_browser(kb, monkeypatch):
    for name, value in {"GLASSIX_WORKSPACE": "envspace", "GLASSIX_API_KEY": "env-key", "GLASSIX_API_SECRET": "env-secret",
                        "GLASSIX_USER_NAME": "env@fixture.invalid", "GLASSIX_CATEGORY_MAP": '{"Shop": "Store"}'}.items():
        monkeypatch.setenv(name, value)
    kb.save_config("acme", {"import_env": True, "enabled": True})
    config = kb.get_config("acme")
    assert (config["workspace"], config["api_key"], config["category_map"]) == ("envspace", "env-key", {"Shop": "Store"})


def test_connection_test_lists_categories_or_says_why_not(kb):
    kb.save_config("acme", FULL)
    result = kb.test_connection("acme")
    assert result["ok"] and result["categories"] == ["Help", "Shop"] and result["user_name"] == "api@fixture.invalid"
    kb.client_factory = FakeGlassix(reject=NOT_IN_DEPARTMENT)
    result = kb.test_connection("acme", {"api_key": "typed-but-unsaved"})
    assert not result["ok"] and "User name" in result["error"]
    assert kb.client_factory.credentials[1] == "typed-but-unsaved"


def test_page_markdown_becomes_plain_snippet_text():
    markdown = "\n".join([
        "[בית](https://www.consist.co.il/)",
        "",
        "## API Low Code/No Code Integration",
        "",
        "API Low Code/No Code Integration",
        "",
        "Built on **WSO2**, see [the product page](https://fixture.invalid/p) ![logo](https://fixture.invalid/l.png)",
        "[[email protected]](https://www.consist.co.il/cdn-cgi/l/email-protection#86e9)",
        "| Plan | Price |",
        "| --- | --- |",
    ])
    # The breadcrumb and the hidden e-mail link go, the repeated heading appears once,
    # links keep their words, the image goes, and a table is left as it is.
    assert plain_text(markdown) == (
        "API Low Code/No Code Integration\n"
        "\n"
        "Built on WSO2, see the product page \n"
        "| Plan | Price |\n"
        "| --- | --- |"
    )


def test_an_update_answered_without_a_body_is_a_success(monkeypatch):
    import time
    from pipeline.glassix import GlassixClient

    class EmptyResponse:
        status_code, content, text = 200, b"", ""

        def json(self):
            raise ValueError("Expecting value: line 1 column 1 (char 0)")

    client = GlassixClient("acme", "key", "secret", "user@fixture.invalid")
    client._token, client._token_expiry_epoch = "token", time.time() + 3600
    monkeypatch.setattr(client._session, "request", lambda **kwargs: EmptyResponse())
    assert client.update_content("content-1", {"title": "Lock", "fullText": "opens with the key"}) == {}


def test_glassix_errors_are_explained():
    import requests
    assert "לא ניתן להתחבר" not in explain(requests.exceptions.JSONDecodeError("Expecting value", "", 0))
    assert "User name" in explain(GlassixApiError(400, "/token/get", NOT_IN_DEPARTMENT))
    assert "API Secret" in explain(GlassixApiError(400, "/token/get", '{"message":"Invalid \'apiKey\' or \'apiSecret\'."}'))


def test_push_sends_products_and_pages_and_skips_what_did_not_change(kb):
    write_catalog([product("Lock", "https://fixture.invalid/lock"), product("Hinge", "https://fixture.invalid/hinge")],
                  [page("Opening the lock", "https://fixture.invalid/help/open")])
    kb.save_config("acme", {**FULL, "lang": "he-IL"})
    fake = kb.client_factory
    first = kb.push("acme")
    assert first["state"] == "done"
    assert (first["created"], first["products"], first["pages"]) == (3, 2, 1)
    assert (first["total"], first["done"]) == (3, 3) and "stage" not in first
    assert {payload["categoryId"] for payload in fake.created} == {"cat-Shop", "cat-Help"}
    # Glassix takes a two-letter language code, and no fields outside its reference.
    assert {payload["languageCode"] for payload in fake.created} == {"he"}
    assert set(fake.created[0]) == {"type", "title", "fullText", "languageCode", "categoryId", "isAvailableToAiBot", "isAvailableToAgentSuggestions"}
    assert any("Opening the lock" in payload["fullText"] for payload in fake.created)
    # Titled by what each snippet is, never all starting with the source name.
    assert {payload["title"] for payload in fake.created} == {"Lock", "Hinge", "Opening the lock"}
    assert kb.status("acme")["state"] == "done"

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


def test_a_failed_sign_in_is_recorded_for_the_screen(kb):
    kb.save_config("acme", FULL)
    kb.client_factory = FakeGlassix(reject=NOT_IN_DEPARTMENT)
    result = kb.push("acme")
    assert result["state"] == "failed" and "User name" in result["error"]
    assert kb.status("acme")["error"] == result["error"]


def fake_time(kb):
    """A clock that only moves when the push sleeps; returns the sleeps."""
    now, sleeps = [0.0], []

    def sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    kb.clock, kb.sleep = (lambda: now[0]), sleep
    return sleeps


def test_writes_are_paced_under_the_glassix_limit(kb):
    sleeps = fake_time(kb)
    write_catalog([product(f"Item {n}", f"https://fixture.invalid/{n}") for n in range(5)], [])
    kb.save_config("acme", {**FULL, "include_pages": False})
    assert kb.push("acme")["created"] == 5
    assert len(sleeps) == 4 and all(abs(seconds - 60 / 50) < 1e-9 for seconds in sleeps)
    sleeps.clear()
    # Unchanged items send nothing, so they are not slowed down.
    assert kb.push("acme")["skipped"] == 5 and sleeps == []


def test_a_rate_limited_write_waits_for_the_next_minute_and_is_sent(kb):
    class Limited(FakeGlassix):
        refusals = 1

        def create_content(self, payload):
            if self.refusals:
                self.refusals -= 1
                raise RateLimitedGlassixError(429, "/contents/create", '{"ErrorMessage":"Rate limit exceeded."}')
            return super().create_content(payload)

    kb.client_factory = Limited()
    sleeps = fake_time(kb)
    write_catalog([product("Lock", "https://fixture.invalid/lock")], [])
    kb.save_config("acme", {**FULL, "include_pages": False})
    result = kb.push("acme")
    assert (result["created"], result["failed"]) == (1, 0)
    assert 61 in sleeps and "wait_until" not in result


def test_push_refuses_when_switched_off(kb):
    with pytest.raises(GlassixConfigError):
        kb.push("acme")


def test_starting_a_push_shows_it_running_at_once(kb, monkeypatch):
    kb.save_config("acme", FULL)
    started = []
    monkeypatch.setattr("backend.services.glassix_kb.threading.Thread", lambda **kwargs: type("T", (), {"start": lambda self: started.append(kwargs)})())
    assert kb.start_push("acme")
    assert kb.status("acme")["state"] == "running" and started
    assert not kb.start_push("acme")


def test_history_keeps_the_connection_with_secrets_hidden(kb, monkeypatch):
    monkeypatch.setattr("backend.services.glassix_kb.glassix_kb", kb)
    kb.save_config("acme", FULL)
    kb.save_config("acme", {"workspace": "other"})
    row = next(item for item in configuration_history.history("acme") if item["domain"] == "glassix")
    detail = configuration_history.detail("acme", row["id"])
    assert "fixture-secret" not in json.dumps(detail)
    configuration_history.restore("acme", row["id"], "before", detail["current_hash"])
    assert kb.get_config("acme")["workspace"] == "acme" and kb.get_config("acme")["api_secret"] == "fixture-secret"
