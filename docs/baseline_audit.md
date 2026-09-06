# Baseline Audit Lock

Date: 2026-02-15

## Scope

Compared behavior and contracts between:
- `README.md`
- `catalog_crawler.py` (before modular refactor)
- `glassix_sync.py` (before wrapper migration)

## Matrix: Exists / Missing / Alias

| Capability | README (old) | Code (old) | New Contract |
|---|---|---|---|
| `--mode` | Missing | Exists | Primary flag |
| `--vendors` | Missing | Exists | Primary flag |
| `--out` | Missing (`--output`) | Exists | Primary flag |
| `--vendor` | Exists | Missing | Supported as deprecated alias to `--vendors` |
| `--output` | Exists | Missing | Supported as deprecated alias to `--out` |
| `--list-vendors` | Exists | Missing | Supported as deprecated flag |
| `--resume` | Exists | Missing | Supported as deprecated flag |
| `glassix_sync.py` standalone logic | Exists | Exists | Converted to wrapper over `pipeline` |
| crawler+sync one codebase | Partial | Yes | Kept, but modularized under `pipeline/` |
| `run_summary.json` | Missing | Missing | Added as runtime contract |

## Main Risks Identified

1. Drift between docs and CLI behavior caused onboarding failures.
2. Duplication of sync logic increased maintenance and regression risk.
3. No deterministic test gate before merge.
4. No standardized run summary for operations.

## Locked Direction

1. Modularize to `pipeline/` package.
2. Keep both entrypoints for backward compatibility.
3. Add compatibility aliases + deprecation warnings.
4. Add unit/integration tests and CI quality gate.
5. Add run-level observability output (`run_summary.json`).
