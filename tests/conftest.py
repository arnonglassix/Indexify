"""Isolate runtime storage before application modules are imported."""

import os
import tempfile
from pathlib import Path

import pytest


_test_root = Path(tempfile.mkdtemp(prefix="holycow-tests-"))
for _name, _path in {
    "GLASSIX_STATE_ROOT": _test_root / "state",
    "RETRIEVAL_OUT_ROOT": _test_root / "out",
    "CATALOG_OUT": _test_root / "out",
    "RETRIEVAL_COMPANIES_FILE": _test_root / "state" / "companies.json",
    "VENDORS_FILE": _test_root / "state" / "vendors.json",
    "COMPANY_INDEXES_DIR": _test_root / "state" / "company_indexes",
    "COMPANY_JOBS_DIR": _test_root / "state" / "company_jobs",
    "OPERATOR_KEYS_FILE": _test_root / "state" / "operator_keys.json",
}.items():
    os.environ[_name] = str(_path)
os.environ["DATABASE_URL"] = "postgresql://test:test@127.0.0.1:1/test"
os.environ["RETRIEVAL_REQUIRE_API_KEY"] = "false"
os.environ["RETRIEVAL_ALLOW_LOCAL_BOOTSTRAP"] = "false"
os.environ["GEMINI_API_KEY"] = ""
os.environ["AUTO_HEAL_ENABLED"] = "false"


@pytest.fixture(autouse=True)
def isolate_relative_writes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
