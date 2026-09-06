#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-crawl-sync}"
VENDORS="${2:-Nightstick}"
OUT="${3:-./out_catalogs}"
SYNC_FLAG="${SYNC_FLAG:---no-sync-to-glassix}"
MAX_PAGES="${MAX_PAGES:-0}"
MAX_DEPTH="${MAX_DEPTH:-0}"

mkdir -p "$OUT" ./state

CATALOG_OUT_HOST="$(cd "$(dirname "$OUT")" && pwd)/$(basename "$OUT")"
STATE_ROOT_HOST="$(pwd)/state"

cmd=(docker compose run --rm pipeline --mode "$MODE" --vendors "$VENDORS" --out /app/out_catalogs "$SYNC_FLAG")

if [[ "$MAX_PAGES" -gt 0 ]]; then
  cmd+=(--max-pages "$MAX_PAGES")
fi

if [[ "$MAX_DEPTH" -gt 0 ]]; then
  cmd+=(--max-depth "$MAX_DEPTH")
fi

echo "Running: ${cmd[*]}"
CATALOG_OUT_HOST="$CATALOG_OUT_HOST" STATE_ROOT_HOST="$STATE_ROOT_HOST" "${cmd[@]}"
