# Migration Guide: pre-modular -> pipeline package

## What changed

1. Business logic moved from entry scripts into `pipeline/` modules.
2. `catalog_crawler.py` and `glassix_sync.py` are now wrappers.
3. Unified CLI adds `--mode` and keeps old flags as deprecated aliases.
4. New runtime contract: `run_summary.json`.

## Command migration

| Old | New |
|---|---|
| `python catalog_crawler.py --vendor Nightstick` | `python catalog_crawler.py --vendors Nightstick --mode crawl` |
| `python catalog_crawler.py --output ./out_catalogs` | `python catalog_crawler.py --out ./out_catalogs` |
| `python glassix_sync.py ...` | still supported (wrapper), or use `python catalog_crawler.py --mode sync ...` |

## Deprecated alias removal schedule

Deprecated aliases are planned for removal after **2026-12-31**.

## Validation checklist

1. Run `pytest`.
2. Run `python catalog_crawler.py --help` and verify expected flags.
3. Run a single-vendor smoke command before full multi-vendor runs.
