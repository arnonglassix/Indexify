#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-crawl-sync}"
VENDORS="${2:-Nightstick}"
# Empty: write into the Docker volume the backend uses. A folder: mount it instead.
OUT="${3:-}"
SYNC_FLAG="${SYNC_FLAG:---no-sync-to-glassix}"
MAX_PAGES="${MAX_PAGES:-0}"
MAX_DEPTH="${MAX_DEPTH:-0}"

if [[ -n "$OUT" ]]; then
  mkdir -p "$OUT"
  export CATALOG_OUT_HOST="$(cd "$(dirname "$OUT")" && pwd)/$(basename "$OUT")"
fi

cmd=(docker compose --profile crawl run --rm pipeline --mode "$MODE" --vendors "$VENDORS" --out /app/out_catalogs "$SYNC_FLAG")

if [[ "$MAX_PAGES" -gt 0 ]]; then
  cmd+=(--max-pages "$MAX_PAGES")
fi

if [[ "$MAX_DEPTH" -gt 0 ]]; then
  cmd+=(--max-depth "$MAX_DEPTH")
fi

echo "Running: ${cmd[*]}"
"${cmd[@]}"
