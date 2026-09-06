# Required Files Map

This project is fully set up. Core files and their purpose:

## Entry Points
- `catalog_crawler.py` - main unified pipeline entrypoint
- `glassix_sync.py` - legacy Glassix sync wrapper entrypoint

## Core Package (`pipeline/`)
- `pipeline/__init__.py` - package exports
- `pipeline/cli.py` - CLI, compatibility flags, run summary, dashboard generation
- `pipeline/config.py` - vendor definitions and config selection
- `pipeline/crawler/engine.py` - crawling engine, resume checkpoint, dedupe, downloads
- `pipeline/crawler/fetch.py` - HTTP fetch + Playwright + downloads
- `pipeline/crawler/parse.py` - link extraction + product parsing
- `pipeline/crawler/utils.py` - URL helpers, constants, filters
- `pipeline/glassix.py` - Glassix API client + sync logic + retries
- `pipeline/storage.py` - JSON/JSONL/state/checkpoint helpers
- `pipeline/dashboard.py` - HTML monitoring dashboard generator

## QA and CI
- `tests/test_unit_core.py`
- `tests/test_crawler_integration.py`
- `tests/test_glassix_integration.py`
- `tests/test_cli_compat.py`
- `tests/test_dashboard.py`
- `pytest.ini` - coverage gate and test config
- `.github/workflows/ci.yml` - CI job

## Documentation
- `README.md` - usage and architecture
- `MIGRATION.md` - migration instructions
- `RELEASE_NOTES.md` - release summary
- `docs/baseline_audit.md` - baseline audit matrix

## Dependency and Environment
- `requirements.txt` - runtime + testing dependencies
- `.env.example` - Glassix environment variable template

## Runtime outputs (generated when running)
- `<out>/run_summary.json`
- `<out>/run_summary_<run_id>.json`
- `<out>/dashboard.html`
- `<out>/<Vendor>/products.jsonl`
- `<out>/<Vendor>/report.json`
## Convenience scripts
- `run.ps1`
- `run.sh`
- `run_browser_qa.ps1`
- `scripts/browser_qa.py`
- `scripts/dashboard_control_server.py`
- `scripts/product_retrieval_service.py`
