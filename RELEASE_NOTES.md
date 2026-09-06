# Release Notes

## 2026-02-15 - Production Hardening Refactor

### Added
- Modular package `pipeline/` with separated concerns:
  - `config.py`, `crawler.py`, `glassix.py`, `storage.py`, `cli.py`
- Unified runtime summary contract:
  - `run_summary.json`
  - `run_summary_<run_id>.json`
- Front tracking page:
  - `dashboard.html`
  - Glassix transfer ON/OFF control button with command helper
- Backward-compatible CLI aliases with deprecation warnings.
- Checkpoint/resume support in crawler (`checkpoint.json`).
- Dedupe behavior for product rows across reruns.
- Playwright fallback to requests when Playwright is unavailable.
- Unit + integration tests (`pytest`) with coverage gate.
- CI workflow (`.github/workflows/ci.yml`).
- Baseline audit document (`docs/baseline_audit.md`).

### Changed
- `catalog_crawler.py` is now a thin wrapper to `pipeline.cli.main_catalog`.
- `glassix_sync.py` is now a thin compatibility wrapper to `pipeline.cli.main_glassix_legacy`.
- Glassix sync now tracks and reports `created/updated/skipped/failed`.
- Glassix sync now caches categories per run.

### Deprecated
- `--vendor` (use `--vendors`)
- `--output` (use `--out`)
- `--list-vendors`
- `--resume`

Planned removal date for deprecated aliases: **2026-12-31**.
