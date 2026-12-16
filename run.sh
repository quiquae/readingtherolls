#!/usr/bin/env bash
# Patent Rolls: Visualized — one-command dev runner.
# Creates/uses .venv, installs pinned deps, builds the fixture DB if no corpus
# exists, vendors static JS assets if missing, then serves on 127.0.0.1:8000.
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"

# 1) virtualenv + pinned deps
if [ ! -d .venv ]; then
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install --quiet --disable-pip-version-check -r requirements.txt

# 2) database: prefer data/rolls.db (full corpus); otherwise build the fixture
if [ -z "${ROLLS_DB:-}" ] && [ ! -f data/rolls.db ] && [ ! -f data/fixture.db ]; then
  echo "No corpus DB found — building development fixture (data/fixture.db)…"
  python web/scripts/make_fixture_db.py
fi

# 3) vendor Chart.js + MapLibre GL (no Node needed at runtime; npm preferred,
#    curl fallback). Versions pinned.
VENDOR=web/static/vendor
CHARTJS_V=4.4.9
MAPLIBRE_V=3.6.2
if [ ! -f "$VENDOR/chart.umd.js" ] || [ ! -f "$VENDOR/maplibre-gl.js" ] || [ ! -f "$VENDOR/maplibre-gl.css" ]; then
  echo "Vendoring static assets into $VENDOR…"
  mkdir -p "$VENDOR"
  if command -v npm >/dev/null 2>&1; then
    TMP=$(mktemp -d)
    (cd "$TMP" && npm install --no-audit --no-fund --silent \
        "chart.js@$CHARTJS_V" "maplibre-gl@$MAPLIBRE_V")
    cp "$TMP/node_modules/chart.js/dist/chart.umd.js" "$VENDOR/"
    cp "$TMP/node_modules/maplibre-gl/dist/maplibre-gl.js" "$VENDOR/"
    cp "$TMP/node_modules/maplibre-gl/dist/maplibre-gl.css" "$VENDOR/"
    rm -rf "$TMP"
  else
    curl -fsSL "https://cdn.jsdelivr.net/npm/chart.js@$CHARTJS_V/dist/chart.umd.js" -o "$VENDOR/chart.umd.js"
    curl -fsSL "https://cdn.jsdelivr.net/npm/maplibre-gl@$MAPLIBRE_V/dist/maplibre-gl.js" -o "$VENDOR/maplibre-gl.js"
    curl -fsSL "https://cdn.jsdelivr.net/npm/maplibre-gl@$MAPLIBRE_V/dist/maplibre-gl.css" -o "$VENDOR/maplibre-gl.css"
  fi
fi

# 4) serve (loopback only; put a TLS proxy/CDN in front for production)
exec uvicorn web.app:app --host 127.0.0.1 --port 8000
