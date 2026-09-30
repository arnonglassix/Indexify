"""Failure injection at the real catalog publication boundaries."""

import copy
from contextlib import nullcontext
import json
from pathlib import Path

import pytest

from backend.core.config import settings
from backend.core.database import db_manager
from backend.services.catalog_storage import active_company_dir, active_manifest, prepare_run, publication_pending
from backend.services.embedding_service import embedding_service
from backend.services.search_service import SearchService
import backend.services.search_service as search_module


def write_product(root, cid, sku, name="Lock"):
    folder = Path(root) / "companies" / cid / "Vendor"
    folder.mkdir(parents=True, exist_ok=True)
    row = {"doc_id": sku, "company_id": cid, "sku": sku, "catalog_number": sku,
           "vendor": "Vendor", "product_name": name, "url": f"https://vendor.example/{sku}",
           "embedding": [1.0] + [0.0] * 383, "embedding_model": embedding_service.fingerprint}
    (folder / "products.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    return row


class TransactionDatabase:
    def __init__(self):
        self.products = [{"company_id": "acme", "sku": "OLD-100"}, {"company_id": "other", "sku": "OTHER-200"}]
        self.markers = {}
        self.fail_row = False
        self.lose_commit_ack = False

    def connection(self):
        database = self

        class Connection:
            def transaction(self):
                return nullcontext()

            def __enter__(self):
                self.products = copy.deepcopy(database.products)
                self.markers = copy.deepcopy(database.markers)
                self.wrote = False
                return self

            def __exit__(self, error_type, error, traceback):
                if not error_type:
                    database.products = self.products
                    database.markers = self.markers
                    if self.wrote and database.lose_commit_ack:
                        database.lose_commit_ack = False
                        raise ConnectionError("Commit acknowledgement lost")

            def cursor(self):
                connection = self

                class Cursor:
                    def __enter__(self):
                        return self

                    def __exit__(self, *args):
                        return False

                    def execute(self, sql, params=None):
                        self.result = None
                        if sql.startswith("DELETE FROM products"):
                            connection.products = [row for row in connection.products if row["company_id"] != params[0]]
                        elif "INSERT INTO products" in sql:
                            if database.fail_row:
                                raise ValueError("Injected bad product")
                            connection.products.append({"company_id": params[1], "sku": params[4]})
                            connection.wrote = True
                        elif "INSERT INTO catalog_publications" in sql:
                            connection.markers[params[0]] = {"version": params[1], "products": params[2]}
                        elif "SELECT version, products FROM catalog_publications" in sql:
                            self.result = connection.markers.get(params[0])

                    def fetchone(self):
                        return self.result

                    def fetchall(self):
                        # Stored rows carry no fingerprint here, so every row is written.
                        return []

                return Cursor()

        return Connection()


@pytest.fixture
def publication(tmp_path, monkeypatch):
    root = tmp_path / "out"
    monkeypatch.setattr(settings, "OUT_ROOT", root)
    monkeypatch.setattr(embedding_service, "embed_text", lambda text: [1.0] + [0.0] * 383)
    write_product(root, "acme", "OLD-100")
    write_product(root, "other", "OTHER-200")
    stage = prepare_run(root, "acme", ["Vendor"])
    write_product(stage, "acme", "NEW-300")
    database = TransactionDatabase()
    monkeypatch.setattr(db_manager, "get_connection", database.connection)
    monkeypatch.setattr(db_manager, "is_connected", lambda: True)
    service = SearchService()
    return root, stage, database, service


def test_successful_publication_keeps_other_company_in_fallback(publication):
    root, stage, database, service = publication
    result = service.publish_catalog("acme", str(stage))
    assert result["ok"] and result["ingested"] == 1
    assert active_manifest(root, "acme")["version"] == stage.name
    assert {row["sku"] for row in service.local_index.products} == {"NEW-300", "OTHER-200"}
    assert {row["sku"] for row in database.products} == {"NEW-300", "OTHER-200"}
    assert not publication_pending(root)


def test_bad_row_rolls_back_database_and_preserves_active_catalog(publication):
    root, stage, database, service = publication
    database.fail_row = True
    result = service.publish_catalog("acme", str(stage))
    assert not result["ok"] and result["ingested"] == 0
    assert {row["sku"] for row in database.products} == {"OLD-100", "OTHER-200"}
    assert {row["sku"] for row in service.local_index.products} == {"OLD-100", "OTHER-200"}
    assert active_company_dir(root, "acme") == root / "companies" / "acme"
    assert not publication_pending(root)


def test_malformed_json_never_publishes_partial_rows(publication):
    root, stage, database, service = publication
    with (stage / "companies/acme/Vendor/products.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("{invalid\n")
    result = service.publish_catalog("acme", str(stage))
    assert not result["ok"] and result["ingested"] == 0
    assert database.products[0]["sku"] == "OLD-100"
    assert not publication_pending(root)


def test_manifest_failure_hides_candidate_until_restart_recovery(publication, monkeypatch):
    root, stage, database, service = publication
    original_publish = search_module.publish_run
    monkeypatch.setattr(search_module, "publish_run", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("disk unavailable")))
    result = service.publish_catalog("acme", str(stage))
    assert not result["ok"] and result["publication_pending"]
    assert publication_pending(root, "acme")
    assert active_company_dir(root, "acme") == root / "companies" / "acme"
    restarted = SearchService()
    assert {row["sku"] for row in restarted.local_index.products} == {"OLD-100", "OTHER-200"}
    monkeypatch.setattr(search_module, "publish_run", original_publish)
    recovered = restarted.recover_publications()
    assert recovered[0]["ok"]
    assert {row["sku"] for row in restarted.local_index.products} == {"NEW-300", "OTHER-200"}
    assert not publication_pending(root)


def test_lost_commit_acknowledgement_is_resolved_by_transaction_marker(publication):
    root, stage, database, service = publication
    database.lose_commit_ack = True
    result = service.publish_catalog("acme", str(stage))
    assert result["ok"] and result["ingested"] == 1
    assert active_manifest(root, "acme")["version"] == stage.name


def test_uncommitted_journal_recovers_to_previous_catalog(publication):
    from backend.services.catalog_storage import begin_publication

    root, stage, database, service = publication
    begin_publication(root, "acme", stage)
    assert service.recover_publications()[0]["ok"] is False
    assert not publication_pending(root)
    assert database.products[0]["sku"] == "OLD-100"


def test_database_unavailable_keeps_journal_for_safe_recovery(publication, monkeypatch):
    root, stage, database, service = publication
    monkeypatch.setattr(db_manager, "is_connected", lambda: False)
    monkeypatch.setattr(db_manager, "connect", lambda: False)
    monkeypatch.setattr(db_manager, "get_connection", lambda: (_ for _ in ()).throw(ConnectionError("offline")))
    result = service.publish_catalog("acme", str(stage))
    assert not result["ok"] and result["publication_pending"]
    assert database.products[0]["sku"] == "OLD-100"
    assert active_company_dir(root, "acme") == root / "companies" / "acme"


def test_pending_publication_searches_previous_catalog(publication, monkeypatch):
    from backend.schemas.search import SearchRequest
    from backend.services.catalog_storage import begin_publication

    root, stage, database, service = publication
    begin_publication(root, "acme", stage)
    monkeypatch.setattr(db_manager, "get_connection", lambda: pytest.fail("Pending publication queried the new DB catalog"))
    response = service.search(SearchRequest(query="OLD-100", company_id="acme", include_related=False))
    assert response.results and response.results[0].sku == "OLD-100"


def test_catalog_activation_waits_for_existing_readers():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from backend.services.catalog_storage import catalog_reader, catalog_write

    entered = Event()
    release = Event()
    writer_entered = Event()

    @catalog_reader
    def read():
        entered.set()
        assert release.wait(3)

    def write():
        with catalog_write():
            writer_entered.set()

    with ThreadPoolExecutor(max_workers=2) as executor:
        reader = executor.submit(read)
        assert entered.wait(3)
        writer = executor.submit(write)
        assert not writer_entered.wait(0.05)
        release.set()
        reader.result(timeout=3)
        writer.result(timeout=3)
    assert writer_entered.is_set()


def test_the_fallback_index_is_built_on_first_use_not_at_start(publication, monkeypatch):
    root, stage, database, _ = publication
    builds = []
    original = search_module.InMemoryCatalogIndex.build_from_root
    monkeypatch.setattr(search_module.InMemoryCatalogIndex, "build_from_root",
                        lambda self, *a, **k: builds.append(1) or original(self, *a, **k))

    service = SearchService()
    assert builds == []
    # With the database up, a publish has no in-memory index to refresh.
    assert service.publish_catalog("acme", str(stage))["ok"]
    assert builds == []
    # The first reader builds it, from the catalog that is now published.
    assert {row["sku"] for row in service.local_index.products} == {"NEW-300", "OTHER-200"}
    assert len(builds) == 1
    assert service.local_index is not None
    assert len(builds) == 1
